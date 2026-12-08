"""Backtest : rejoue la stratégie du score sur l'historique, frais inclus.

Règles simulées
- À la clôture d'un jour de revue, on classe les titres par score ; les meilleurs non
  détenus (score minimal, plafond par secteur) sont achetés à l'ouverture suivante.
- Chaque ligne reçoit une part égale du portefeuille ; stop à N × ATR sous le cours
  d'entrée ; sortie à la clôture une fois la durée de détention atteinte.
- Sorties optionnelles : objectif de gain (vente dès qu'il est touché en séance) ; stop suiveur
  (remonté chaque soir à N × ATR sous la clôture, il remplace alors l'échéance).
- Filtre de marché optionnel : aucun achat quand l'Euro Stoxx 50 est sous sa moyenne 200 séances.

Ce que le backtest ne voit pas : les fondamentaux et l'actualité (pas d'historique),
et les sociétés disparues depuis (biais du survivant, réduit par l'univers daté : voir pit.py).
"""

from dataclasses import asdict, dataclass, replace

import numpy as np
import pandas as pd

from app.analysis.indicators import TRADING_DAYS, compute_all, sma
from app.analysis.pit import liquid_mask
from app.analysis.scoring import score_series
from app.universe import BENCHMARK_LABEL, INDEX_LABEL

MIN_HISTORY = 260


@dataclass
class BacktestParams:
    years: int = 10
    positions: int = 5
    holding_days: int = 40
    stop_atr: float = 2.0
    min_score: float = 60.0
    rebalance_days: int = 5
    max_per_sector: int = 2
    market_filter: bool = True
    fee_rate: float = 0.005
    take_profit_pct: float = 0.0  # 0 = pas d'objectif de gain
    trailing_stop: bool = False
    compare_exits: bool = False  # rejoue aussi les autres règles de sortie, pour comparaison


EXIT_VARIANTS = [  # (libellé, objectif de gain en %, stop suiveur)
    ("Échéance seule", 0.0, False), ("Objectif +10 %", 10.0, False), ("Objectif +20 %", 20.0, False),
    ("Objectif +30 %", 30.0, False), ("Stop suiveur", 0.0, True),
]


def metrics(equity: pd.Series) -> dict:
    ret = equity.pct_change().dropna()
    years = max(len(equity) / TRADING_DAYS, 1e-9)
    total = equity.iloc[-1] / equity.iloc[0] - 1
    vol = float(ret.std() * np.sqrt(TRADING_DAYS)) if len(ret) > 1 else 0.0
    cagr = float((1 + total) ** (1 / years) - 1) if total > -1 else -1.0
    drawdown = float((1 - equity / equity.cummax()).max())
    return {
        "total_return_pct": round(float(total) * 100, 1), "cagr_pct": round(cagr * 100, 2),
        "max_drawdown_pct": round(drawdown * 100, 1), "volatility_pct": round(vol * 100, 1),
        "sharpe": round(float(ret.mean() / ret.std() * np.sqrt(TRADING_DAYS)), 2)
        if len(ret) > 1 and ret.std() > 0 else 0.0,
    }


def trade_stats(trades: list[dict], invested: list[float]) -> dict:
    pnl = [t["pnl_pct"] for t in trades]
    return {
        "count": len(trades),
        "exposure_pct": round(float(np.mean(invested)) * 100, 1),
        "win_rate": round(float(np.mean([p > 0 for p in pnl])), 3) if pnl else None,
        "avg_pnl_pct": round(float(np.mean(pnl)), 2) if pnl else None,
        "avg_days": round(float(np.mean([t["days"] for t in trades])), 1) if trades else None,
        "stopped_pct": round(float(np.mean([t["reason"] == "stop" for t in trades])) * 100, 1)
        if trades else None,
    }


def run_backtest(histories: dict[str, pd.DataFrame], sectors: dict[str, str],
                 index: pd.DataFrame | None, etf: pd.DataFrame | None,
                 params: BacktestParams) -> dict:
    cols: dict[str, dict[str, pd.Series]] = {k: {} for k in ("close", "open", "low", "high", "atr", "score")}
    for ticker, df in histories.items():
        if ticker not in sectors or len(df) < MIN_HISTORY:
            continue
        ind = compute_all(df)
        cols["close"][ticker], cols["open"][ticker] = ind["Close"], ind["Open"]
        cols["low"][ticker], cols["high"][ticker], cols["atr"][ticker] = ind["Low"], ind["High"], ind["atr"]
        cols["score"][ticker] = score_series(ind)
    if not cols["close"]:
        raise ValueError("Historique insuffisant pour le backtest")

    close = pd.DataFrame(cols["close"]).sort_index()
    start = close.index[-1] - pd.DateOffset(years=params.years)
    close = close[close.index >= start]
    dates = close.index
    frames = {k: pd.DataFrame(v).reindex(dates) for k, v in cols.items() if k != "close"}
    score = frames["score"]
    scored = score.notna().sum(axis=1)
    first = int(np.argmax(scored.to_numpy() >= min(20, close.shape[1])))
    dates, close = dates[first:], close.iloc[first:]
    opn, low, high, atr, score = (frames[k].iloc[first:] for k in ("open", "low", "high", "atr", "score"))
    mark = close.ffill()
    # Univers daté : seuls les titres déjà parmi les plus échangés ce jour-là peuvent être achetés.
    eligible = liquid_mask({t: histories[t] for t in close.columns}).reindex(
        index=dates, columns=close.columns, fill_value=False)

    market_ok = pd.Series(True, index=dates)
    notes = []
    if params.market_filter:
        if index is not None and len(index) > 200:
            trend = (index["Close"] > sma(index["Close"], 200)).reindex(dates).ffill()
            market_ok = trend.fillna(True).astype(bool)
        else:
            notes.append(f"Indice {INDEX_LABEL} indisponible : filtre de marché non appliqué.")

    def simulate(params: BacktestParams) -> tuple[pd.Series, list[dict], list[float]]:
        cash, held, pending, trades, equity, invested = 1.0, {}, [], [], [], []
        for i, day in enumerate(dates):
            # 1) achats décidés la veille, exécutés à l'ouverture
            for ticker, stop_dist in pending:
                price = opn.at[day, ticker]
                if not np.isfinite(price) or ticker in held or len(held) >= params.positions:
                    continue
                total = cash + sum(p["qty"] * mark.at[day, t] for t, p in held.items())
                budget = min(total / params.positions, cash)
                if budget <= 0:
                    continue
                qty = budget / (price * (1 + params.fee_rate))
                cash -= budget
                held[ticker] = {"qty": qty, "entry": price, "cost": budget, "stop": price - stop_dist,
                                "day": i, "date": day}
            pending = []

            # 2) sorties : stop touché en séance, sinon échéance à la clôture
            for ticker in list(held):
                p = held[ticker]
                lo, op = low.at[day, ticker], opn.at[day, ticker]
                exit_price = reason = None
                target = p["entry"] * (1 + params.take_profit_pct / 100) if params.take_profit_pct else None
                if np.isfinite(lo) and lo <= p["stop"]:
                    gap = np.isfinite(op) and op < p["stop"] and i > p["day"]
                    exit_price, reason = (op if gap else p["stop"]), "stop"
                elif target and np.isfinite(high.at[day, ticker]) and high.at[day, ticker] >= target:
                    gap = np.isfinite(op) and op > target and i > p["day"]
                    exit_price, reason = (op if gap else target), "objectif"
                elif not params.trailing_stop and i - p["day"] >= params.holding_days \
                        and np.isfinite(close.at[day, ticker]):
                    exit_price, reason = close.at[day, ticker], "échéance"
                if exit_price is None:
                    continue
                proceeds = p["qty"] * exit_price * (1 - params.fee_rate)
                cash += proceeds
                trades.append({"ticker": ticker, "entry": p["date"].strftime("%Y-%m-%d"),
                               "exit": day.strftime("%Y-%m-%d"), "days": i - p["day"], "reason": reason,
                               "pnl_pct": round((proceeds / p["cost"] - 1) * 100, 2)})
                del held[ticker]

            if params.trailing_stop:  # le stop ne fait que monter, à N × ATR sous la clôture du jour
                for ticker, p in held.items():
                    trail = close.at[day, ticker] - params.stop_atr * atr.at[day, ticker]
                    if np.isfinite(trail) and trail > p["stop"]:
                        p["stop"] = trail

            equity.append(cash + sum(p["qty"] * mark.at[day, t] for t, p in held.items()))
            invested.append(1 - cash / equity[-1] if equity[-1] > 0 else 0.0)

            # 3) décision d'achat à la clôture, pour l'ouverture suivante
            if i % params.rebalance_days == 0 and market_ok.at[day] and len(held) < params.positions:
                per_sector: dict[str, int] = {}
                for t in held:
                    per_sector[sectors[t]] = per_sector.get(sectors[t], 0) + 1
                free = params.positions - len(held)
                ranked = score.loc[day][eligible.loc[day]].dropna().sort_values(ascending=False)
                for ticker, value in ranked.items():
                    if free == 0 or value < params.min_score:
                        break
                    sec = sectors[ticker]
                    dist = params.stop_atr * atr.at[day, ticker]
                    if ticker in held or per_sector.get(sec, 0) >= params.max_per_sector \
                            or not np.isfinite(dist):
                        continue
                    pending.append((ticker, dist))
                    per_sector[sec] = per_sector.get(sec, 0) + 1
                    free -= 1

        return pd.Series(equity, index=dates), trades, invested

    equity, trades, invested = simulate(params)
    universe_returns = close.pct_change(fill_method=None).where(
        eligible.shift(1, fill_value=False)).mean(axis=1).fillna(0)
    curves = {"Stratégie": equity, "Univers équipondéré": (1 + universe_returns).cumprod()}
    if etf is not None and etf.index[0] <= dates[0] + pd.Timedelta(days=10):
        curves[f"{BENCHMARK_LABEL} (dividendes réinvestis)"] = etf["Close"].reindex(dates).ffill().bfill()
    elif index is not None and not index.empty:
        curves[f"{INDEX_LABEL} (hors dividendes)"] = index["Close"].reindex(dates).ffill().bfill()
        notes.append(f"L'{BENCHMARK_LABEL} ne couvre pas toute la période : l'indice affiché ignore "
                     "les dividendes, ce qui le désavantage d'environ 3 points par an.")
    curves = {k: v / v.iloc[0] for k, v in curves.items()}

    exits = []
    if params.compare_exits:  # mêmes règles d'achat, seules les règles de sortie changent
        for label, take_profit, trailing in EXIT_VARIANTS:
            v = replace(params, take_profit_pct=take_profit, trailing_stop=trailing)
            same = (take_profit, trailing) == (params.take_profit_pct, params.trailing_stop)
            eq, tr, inv = (equity, trades, invested) if same else simulate(v)
            exits.append({"label": label, "current": same, **metrics(eq), **trade_stats(tr, inv)})
    yearly = pd.DataFrame({k: v.groupby(v.index.year).last() / v.groupby(v.index.year).first() - 1
                           for k, v in curves.items()})
    weekly = pd.DataFrame(curves).iloc[::5]
    return {
        "params": asdict(params),
        "period": {"start": dates[0].strftime("%Y-%m-%d"), "end": dates[-1].strftime("%Y-%m-%d"),
                   "tickers": int(close.shape[1])},
        "metrics": {k: metrics(v) for k, v in curves.items()},
        "trades": {**trade_stats(trades, invested),
                   "best": sorted(trades, key=lambda t: t["pnl_pct"], reverse=True)[:5],
                   "worst": sorted(trades, key=lambda t: t["pnl_pct"])[:5]},
        "exits": exits,
        "yearly": [{"year": int(y), **{k: round(float(v) * 100, 1) for k, v in row.items()}}
                   for y, row in yearly.iterrows()],
        "curve": [{"date": d.strftime("%Y-%m-%d"), **{k: round(float(v) * 100, 1) for k, v in row.items()}}
                  for d, row in weekly.iterrows()],
        "notes": notes + [
            "Biais du survivant réduit : à chaque date, seuls les titres déjà parmi les 200 plus "
            "échangés ce jour-là sont pris en compte. Les sociétés disparues depuis (rachetées, en "
            "faillite) restent absentes, faute de cours gratuits : le résultat reste un peu embelli.",
            "Fondamentaux et actualités ne sont pas rejoués : seul le score technique est testé.",
            "Objectif et stop touchés le même jour : le stop est retenu (hypothèse prudente).",
            "Exécution à l'ouverture sans décalage de cours ; frais de "
            + f"{params.fee_rate * 100:g}".replace(".", ",") + " % par ordre.",
        ],
    }
