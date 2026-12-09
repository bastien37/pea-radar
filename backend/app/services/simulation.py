"""Portefeuille fictif : ordres au dernier cours de clôture, frais, plus-values, fiscalité PEA."""

from datetime import UTC, date, datetime, time

import pandas as pd
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.fees import default_fees
from app.market.provider import get_provider, live_quotes
from app.models import Opportunity, Portfolio, Position, Scan, Trade, User
from app.universe import load_tradable

PEA_CEILING = 150_000.0  # plafond de versements d'un PEA classique


def get_portfolio(db: Session, user: User) -> Portfolio:
    pf = db.scalar(select(Portfolio).where(Portfolio.user_id == user.id))
    if pf is None:
        cash = get_settings().default_initial_cash
        pf = Portfolio(user_id=user.id, initial_cash=cash, cash=cash)
        db.add(pf)
        db.commit()
    return pf


def reset_portfolio(db: Session, user: User, initial_cash: float) -> Portfolio:
    pf = get_portfolio(db, user)
    pf.positions.clear()
    pf.trades.clear()
    pf.initial_cash = pf.cash = round(initial_cash, 2)
    db.commit()
    return pf


def _plan_from_latest_scan(db: Session, user: User, ticker: str, price: float) -> dict:
    """Stop, objectif et échéance repris de la dernière recommandation sur ce titre."""
    opp = db.scalar(
        select(Opportunity).join(Scan)
        .where(Scan.status == "done", Opportunity.ticker == ticker)
        .order_by(Opportunity.id.desc())
    )
    if opp is None:
        return {}
    return plan_from_opportunity(opp, price)


def plan_from_opportunity(opp: Opportunity, price: float) -> dict:
    return {
        "holding_days": opp.holding_days, "stop_loss": opp.stop_loss,
        "target_price": round(price * (1 + opp.expected_gain_pct / 100), 4)
        if opp.expected_gain_pct > 0 else None,
    }


def price_on(ticker: str, day: date) -> tuple[float, str]:
    """Clôture de la séance du jour donné, ou de la suivante si la Bourse était fermée."""
    df = get_provider().history([ticker]).get(ticker)
    if df is None or df.empty:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Cours indisponible")
    rows = df[df.index >= pd.Timestamp(day)]
    if pd.Timestamp(day) < df.index[0] or rows.empty:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            f"Pas de cours à cette date (historique du {df.index[0]:%d/%m/%Y} "
                            f"au {df.index[-1]:%d/%m/%Y})")
    return float(rows["Close"].iloc[0]), rows.index[0].strftime("%Y-%m-%d")


def place_order(db: Session, user: User, ticker: str, side: str, quantity: int,
                plan: dict | None = None, on: date | None = None, paid: float | None = None) -> Trade:
    """Ordre au dernier cours, ou achat antérieur (on) au prix payé, sinon à la clôture de ce jour-là."""
    if ticker not in load_tradable():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Titre hors de l'univers éligible PEA")
    if on is not None:
        price, price_date = price_on(ticker, on)
        price = paid or price
    else:
        quote = get_provider().last_price(ticker)
        if quote is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Cours indisponible")
        price, price_date = quote
    pf = get_portfolio(db, user)
    gross = price * quantity
    fee = round(default_fees().fee(gross), 2)
    pos = next((p for p in pf.positions if p.ticker == ticker), None)
    realized = None

    if side == "buy":
        if gross + fee > pf.cash + 1e-9:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Liquidités insuffisantes")
        pf.cash = round(pf.cash - gross - fee, 2)
        if pos is None:
            plan = plan if plan is not None else _plan_from_latest_scan(db, user, ticker, price)
            pf.positions.append(Position(ticker=ticker, quantity=quantity, opened_on=price_date,
                                         avg_cost=(gross + fee) / quantity, **plan))
        else:
            total = pos.avg_cost * pos.quantity + gross + fee
            pos.quantity += quantity
            pos.avg_cost = total / pos.quantity
            if pos.opened_on and price_date < pos.opened_on:  # achat antérieur : la position date de là
                pos.opened_on = price_date
    else:
        if pos is None or pos.quantity < quantity:  # pas de vente à découvert sur un PEA
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Quantité détenue insuffisante")
        realized = round(gross - fee - pos.avg_cost * quantity, 2)
        pf.cash = round(pf.cash + gross - fee, 2)
        pos.quantity -= quantity
        if pos.quantity == 0:
            pf.positions.remove(pos)

    trade = Trade(ticker=ticker, side=side, quantity=quantity, price=round(price, 4),
                  fee=fee, realized_pnl=realized)
    if on is not None:  # heure de clôture d'Euronext (17 h 30 à Paris)
        trade.executed_at = datetime.combine(date.fromisoformat(price_date), time(16, 30), UTC)
    pf.trades.append(trade)
    db.commit()
    return trade


def position_status(pos: Position) -> dict:
    """Séances écoulées et éventuel déclencheur (stop, objectif, échéance) d'une position."""
    df = get_provider().history([pos.ticker]).get(pos.ticker)
    if df is None or df.empty:
        return {"price": pos.avg_cost, "elapsed_days": None, "trigger": None}
    price = float(df["Close"].iloc[-1])
    since = df[df.index > pos.opened_on] if pos.opened_on else df.iloc[:0]
    elapsed = len(since) if pos.opened_on else None
    trigger = None
    if pos.stop_loss is not None and len(since) and float(since["Low"].min()) <= pos.stop_loss:
        trigger = "stop"
    elif pos.target_price is not None and price >= pos.target_price:
        trigger = "objectif"
    elif pos.holding_days and elapsed is not None and elapsed >= pos.holding_days:
        trigger = "échéance"
    return {"price": price, "elapsed_days": elapsed, "trigger": trigger}


MARKET_HOURS = (time(9, 0), time(17, 45))  # heure de Paris, clôture à 17 h 35 et délai de Yahoo


def watch(db: Session, user: User, now: datetime | None = None) -> dict:
    """Surveillance en séance : cours du moment des positions, stop franchi ou objectif atteint.

    Aucune analyse ni aucun ordre : l'utilisateur est seulement prévenu.
    """
    from app.daily_scan import PARIS, is_trading_day  # import tardif : daily_scan → alerts → simulation

    now = (now or datetime.now(UTC)).astimezone(PARIS)
    market_open = is_trading_day(now.date()) and MARKET_HOURS[0] <= now.time() <= MARKET_HOURS[1]
    positions = get_portfolio(db, user).positions
    if not market_open or not positions:
        return {"market_open": market_open, "positions": []}
    quotes = live_quotes([p.ticker for p in positions])
    rows = []
    for p in positions:
        if p.ticker not in quotes:
            continue
        price, low, day = quotes[p.ticker]
        rows.append({
            "ticker": p.ticker, "price": round(price, 4), "date": day,
            "stop_loss": p.stop_loss, "target_price": p.target_price,
            "below_stop": p.stop_loss is not None and min(low, price) <= p.stop_loss,
            "above_target": p.target_price is not None and price >= p.target_price,
        })
    return {"market_open": True, "checked_at": now.strftime("%H:%M"), "positions": rows}


def tax_view(pf: Portfolio, total_value: float) -> dict:
    """Ce qu'il resterait après impôts si tout le plan était retiré aujourd'hui."""
    s = get_settings()
    opened = date.fromisoformat(pf.pea_opened_on) if pf.pea_opened_on else pf.created_at.date()
    years = (date.today() - opened).days / 365.25
    rate = s.pea_social_rate + (s.pea_income_tax_rate if years < 5 else 0.0)
    gain = total_value - pf.initial_cash
    tax = max(gain, 0.0) * rate
    return {
        "pea_opened_on": opened.isoformat(), "years": round(years, 1), "after_5_years": years >= 5,
        "rate_pct": round(rate * 100, 1), "social_rate_pct": round(s.pea_social_rate * 100, 1),
        "income_tax_rate_pct": round(s.pea_income_tax_rate * 100, 1),
        "gross_gain": round(gain, 2), "tax": round(tax, 2), "net_gain": round(gain - tax, 2),
        "net_value": round(total_value - tax, 2),
    }


def portfolio_view(db: Session, user: User) -> dict:
    pf = get_portfolio(db, user)
    tradable = load_tradable()
    positions, invested = [], 0.0
    for p in sorted(pf.positions, key=lambda x: x.ticker):
        st = position_status(p)
        price = st["price"]
        value = price * p.quantity
        invested += value
        positions.append({
            "ticker": p.ticker, "name": tradable[p.ticker].name if p.ticker in tradable else p.ticker,
            "is_etf": p.ticker in tradable and tradable[p.ticker].is_etf,
            "quantity": p.quantity, "avg_cost": round(p.avg_cost, 4), "price": round(price, 4),
            "value": round(value, 2),
            "pnl": round(value - p.avg_cost * p.quantity, 2),
            "pnl_pct": round((price / p.avg_cost - 1) * 100, 2),
            "opened_on": p.opened_on, "holding_days": p.holding_days,
            "elapsed_days": st["elapsed_days"], "stop_loss": p.stop_loss,
            "target_price": p.target_price, "trigger": st["trigger"],
        })
    total = pf.cash + invested
    sectors: dict[str, float] = {}
    for pos in positions:
        stock = tradable.get(pos["ticker"])
        name = "ETF" if pos["is_etf"] else stock.sector if stock else "Autre"
        sectors[name] = sectors.get(name, 0.0) + pos["value"]
    return {
        "initial_cash": pf.initial_cash, "cash": round(pf.cash, 2),
        "invested": round(invested, 2), "total_value": round(total, 2),
        "performance_pct": round((total / pf.initial_cash - 1) * 100, 2),
        "realized_pnl": round(sum(t.realized_pnl or 0 for t in pf.trades), 2),
        "fees_paid": round(sum(t.fee for t in pf.trades), 2),
        "fee_rate": get_settings().order_fee_rate, "fee_label": default_fees().label(),
        "tax": tax_view(pf, total),
        "sectors": [{"sector": k, "value": round(v, 2), "pct": round(v / invested * 100, 1)}  # hors cash
                    for k, v in sorted(sectors.items(), key=lambda kv: -kv[1]) if invested],
        "max_sector_pct": get_settings().max_sector_pct,
        "positions": positions,
    }
