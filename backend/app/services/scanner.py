"""Scan de l'univers.

cours → indicateurs → score technique → présélection → fondamentaux → score global
→ plafond par secteur → top N → actualités analysées par IA → alertes.
"""

import logging
import time
from dataclasses import asdict

import numpy as np
import pandas as pd
from sqlalchemy import select

from app.analysis import news_eval
from app.analysis.calibration import MODEL_LABELS, Calibration, benchmark_forward, calibrate
from app.analysis.indicators import TRADING_DAYS, compute_all, sma
from app.analysis.pit import liquid_mask
from app.analysis.scoring import (
    CALIBRATION_HORIZONS,
    RISK_LABELS,
    WEIGHTS,
    estimate,
    forward_returns,
    risk_level,
    score_series,
    subscores,
)
from app.config import get_settings
from app.db import SessionLocal
from app.market.fundamentals import days_to_earnings, fundamental_score, get_fundamentals
from app.market.provider import get_provider
from app.models import Opportunity, Scan, utcnow
from app.news.fetch import fetch_headlines
from app.news.llm import NewsQuota, analyse_news, headlines_key
from app.universe import (
    BENCHMARK_ETF,
    BENCHMARK_LABEL,
    INDEX_LABEL,
    INDEX_TICKER,
    load_etfs,
    load_universe,
)

log = logging.getLogger(__name__)
MIN_HISTORY = 260
INDICATOR_KEYS = ["rsi", "stoch_k", "stoch_d", "macd_hist", "adx", "pct_b", "atr_pct",
                  "roc63", "roc126", "vol_ratio", "volatility", "drawdown_1y",
                  "sma20", "sma50", "sma200"]


def _r(x: float, n: int = 2) -> float | None:
    return None if x is None or not np.isfinite(x) else round(float(x), n)


def analyse_universe(histories: dict[str, pd.DataFrame]) -> tuple[list[dict], dict, pd.DataFrame]:
    """Retourne (classement technique, contexte par ticker, échantillon score/rendements)."""
    universe = load_universe()
    ranking, ctx, pooled = [], {}, []
    # Univers daté (biais du survivant) : sert à la calibration sur le passé.
    eligible = liquid_mask({t: df for t, df in histories.items() if t in universe})
    for ticker, df in histories.items():
        if ticker not in universe or len(df) < MIN_HISTORY:
            continue
        ind = compute_all(df)
        scores = score_series(ind)
        if not np.isfinite(scores.iloc[-1]):
            continue
        close = ind["Close"]
        study = forward_returns(close, CALIBRATION_HORIZONS).assign(
            score=scores,
            mom_12_1=close.shift(21) / close.shift(TRADING_DAYS) - 1,  # 12 mois hors dernier mois
            volatility=ind["volatility"], dist_sma200=close / ind["sma200"] - 1,
            drawdown_1y=ind["drawdown_1y"], ticker=ticker, sector=universe[ticker].sector,
            eligible=eligible[ticker].reindex(close.index, fill_value=False)
            if ticker in eligible else False,
        ).dropna(subset=["score"])
        pooled.append(study)
        last, sub = ind.iloc[-1], subscores(ind).iloc[-1]
        ctx[ticker] = {"last": last, "sub": sub, "study": study}
        ranking.append({
            "ticker": ticker, "name": universe[ticker].name, "sector": universe[ticker].sector,
            "market": universe[ticker].market,
            "price": _r(last["Close"]), "score": _r(scores.iloc[-1], 1),
            "risk_level": risk_level(last["volatility"], last["drawdown_1y"]),
            "rsi": _r(last["rsi"], 1), "stoch_k": _r(last["stoch_k"], 1),
            "perf_3m_pct": _r(last["roc63"] * 100, 1),
            "volatility_pct": _r(last["volatility"] * 100, 1),
        })
    ranking.sort(key=lambda x: x["score"], reverse=True)
    for i, row in enumerate(ranking, 1):
        row["rank"] = i
    if not pooled:
        return ranking, ctx, pd.DataFrame()
    pooled = pd.concat(pooled)
    pooled["ticker"] = pooled["ticker"].astype("category")
    pooled["sector"] = pooled["sector"].astype("category")
    return ranking, ctx, pooled


def market_regime(index: pd.DataFrame | None) -> dict | None:
    """Tendance de fond de l'indice de référence : au-dessus ou sous sa moyenne 200 séances."""
    if index is None or len(index) < 200:
        return None
    close, avg = float(index["Close"].iloc[-1]), float(sma(index["Close"], 200).iloc[-1])
    return {"index": INDEX_LABEL, "close": _r(close), "sma200": _r(avg), "favorable": close > avg,
            "distance_pct": _r((close / avg - 1) * 100, 1),
            "date": index.index[-1].strftime("%Y-%m-%d")}


def etf_table(histories: dict[str, pd.DataFrame]) -> list[dict]:
    rows = []
    for ticker, etf in load_etfs().items():
        df = histories.get(ticker)
        if df is None or len(df) < 70:
            continue
        c = df["Close"]
        rows.append({
            "ticker": ticker, "name": etf.name, "index": etf.sector.removeprefix("ETF "),
            "price": _r(c.iloc[-1]), "perf_3m_pct": _r((c.iloc[-1] / c.iloc[-64] - 1) * 100, 1),
            "perf_1y_pct": _r((c.iloc[-1] / c.iloc[-253] - 1) * 100, 1) if len(c) > 253 else None,
            "volatility_pct": _r(np.log(c).diff().tail(60).std() * np.sqrt(252) * 100, 1),
        })
    return rows


RANK_HORIZON = 40  # horizon de référence pour classer par probabilité


def ranking_policy(cal: Calibration) -> dict:
    """Classer par probabilité de battre la référence seulement si elle s'est montrée fiable hors
    échantillon (gain positif face à « toujours le taux moyen ») ; sinon, par la note."""
    report, model = cal.reports.get(RANK_HORIZON), cal.models.get(RANK_HORIZON)
    active = bool(report and model and report["skill_pct"] > 0)
    return {"by_probability": active, "horizon": RANK_HORIZON,
            "skill_pct": report["skill_pct"] if report else None,
            "base_rate": model["base_rate"] if active else None,
            "probs": cal.current.get(RANK_HORIZON, {}) if active else {}}


def beat_edge(policy: dict, ticker: str) -> float:
    """Écart (points de %) entre la probabilité du titre et le taux moyen ; 0 si inactif."""
    p = policy.get("probs", {}).get(ticker)
    return round((p - policy["base_rate"]) * 100, 1) if p is not None else 0.0


def select_top(ranking: list[dict], fundamentals: dict[str, dict], top_n: int,
               max_per_sector: int, weight: float, policy: dict | None = None) -> list[dict]:
    """Score global = technique ± bonus fondamental, puis top N plafonné par secteur.

    Le bonus est centré sur 50 : des fondamentaux moyens ou inconnus ne changent rien,
    ce qui évite d'avantager les titres dont les données manquent. Quand la probabilité de
    battre l'ETF est fiable, elle passe en premier critère et le score global départage.
    """
    policy = policy or {}
    candidates = []
    for row in ranking:
        f = fundamentals.get(row["ticker"])
        f_score, parts = fundamental_score(f)
        global_score = row["score"] if f_score is None \
            else round(row["score"] + weight * (f_score - 50), 1)
        candidates.append({**row, "global_score": global_score, "fundamentals": f or {},
                           "fundamental_score": f_score, "fundamental_parts": parts,
                           "beat_edge": beat_edge(policy, row["ticker"])})
    candidates.sort(key=lambda x: (x["beat_edge"], x["global_score"]), reverse=True)
    picks, per_sector = [], {}
    for c in candidates:
        if per_sector.get(c["sector"], 0) >= max_per_sector:
            continue
        per_sector[c["sector"]] = per_sector.get(c["sector"], 0) + 1
        picks.append(c)
        if len(picks) == top_n:
            break
    return picks


def build_opportunity(row: dict, ctx: dict, pooled: pd.DataFrame, cal: Calibration | None = None) -> dict:
    last, sub, study = ctx["last"], ctx["sub"], ctx["study"]
    est = estimate(row["score"], study, pooled, float(last["atr_pct"]))
    cal = cal or Calibration()
    model, report = cal.models.get(est.holding_days), cal.reports.get(est.holding_days)
    prob = cal.current.get(est.holding_days, {}).get(row["ticker"])
    beat = None if model is None or prob is None else {  # probabilité calibrée de battre la référence
        "probability_pct": round(prob * 100, 1),
        "base_rate_pct": round(model["base_rate"] * 100, 1), "horizon": est.holding_days,
        "skill_pct": report["skill_pct"] if report else None,
        "model": MODEL_LABELS[model["kind"]],
    }
    return {
        "ticker": row["ticker"], "name": row["name"], "price": row["price"],
        "price_date": last.name.strftime("%Y-%m-%d"), "score": row["score"],
        "risk_level": row["risk_level"],
        "expected_gain_pct": est.expected_gain_pct, "gain_low_pct": est.gain_low_pct,
        "gain_high_pct": est.gain_high_pct, "win_rate": est.win_rate,
        "holding_days": est.holding_days,
        "stop_loss": _r(last["Close"] - 2 * last["atr"]),
        "details": {
            "sector": row.get("sector"), "market": row.get("market"),
            "indicators": {k: _r(last[k], 4) for k in INDICATOR_KEYS},
            "subscores": {k: _r(sub[k] * 100, 1) for k in WEIGHTS},
            "weights": WEIGHTS,
            "estimate": asdict(est),
            "global_score": row.get("global_score", row["score"]),
            "fundamentals": row.get("fundamentals", {}),
            "fundamental_score": row.get("fundamental_score"),
            "fundamental_parts": row.get("fundamental_parts", {}),
            "earnings_in_days": days_to_earnings(row.get("fundamentals")),
            "beat_index": beat,
        },
    }


def recent_news_analyses(tickers: list[str], limit: int = 2000) -> dict[str, dict[str, dict]]:
    """Derniers avis valides de l'IA par titre et par lot de titres de presse : un lot inchangé
    reprend son analyse au lieu de consommer le quota gratuit (50 requêtes par jour)."""
    out: dict[str, dict[str, dict]] = {}
    with SessionLocal() as db:
        rows = db.scalars(select(Opportunity).where(Opportunity.ticker.in_(tickers))
                          .order_by(Opportunity.id.desc()).limit(limit))
        for o in rows:
            news = o.news or {}
            if news.get("status") == "ok" and news.get("headlines"):
                out.setdefault(o.ticker, {}).setdefault(headlines_key(news["headlines"]), news)
    return out


def apply_context(opp: dict, news: dict, market: dict | None = None, news_bonus: bool = True) -> dict:
    """Ajuste le score (±10 points max) et le risque selon l'actualité, le marché et le calendrier.

    `news_bonus=False` : le bilan de l'IA n'a pas montré d'utilité, l'avis est enregistré (pour
    que le bilan continue) mais ne change plus la note."""
    s = get_settings()
    d = opp["details"]
    opp["news"] = news
    opp["adjusted_score"] = d.get("global_score", opp["score"])
    d["news_bonus_applied"] = news_bonus
    risk = opp["risk_level"]
    if news.get("status") == "ok":
        if news_bonus:
            bonus = 10 * news["sentiment"] * news["confidence"]
            opp["adjusted_score"] = round(opp["adjusted_score"] + bonus, 1)
        risk += news["risk_adjustment"]
    d["market_unfavorable"] = bool(market and not market["favorable"])
    if d["market_unfavorable"]:
        risk += 1
    days = d.get("earnings_in_days")
    d["earnings_warning"] = days is not None and 0 <= days <= s.earnings_warning_days
    opp["risk_level"] = int(np.clip(risk, 1, 5))
    d["risk_label"] = RISK_LABELS[opp["risk_level"]]
    return opp


def universe_issues(histories: dict[str, pd.DataFrame], ranking: list[dict]) -> list[dict]:
    """Titres de l'univers que le scan n'a pas pu noter, avec la raison : sert à repérer les
    tickers périmés (changement de nom, retrait de la cote) à corriger dans sbf120.csv ou eurozone.csv."""
    ranked = {r["ticker"] for r in ranking}
    newest = max((df.index[-1] for df in histories.values() if len(df)), default=None)
    issues = []
    for ticker, stock in load_universe().items():
        df = histories.get(ticker)
        if df is None or df.empty:
            reason = "aucun cours trouvé"
        elif newest is not None and (newest - df.index[-1]).days > 10:
            reason = f"cours arrêtés au {df.index[-1].date()}"
        elif ticker not in ranked:
            reason = "historique trop court pour être noté"
        else:
            continue
        issues.append({"ticker": ticker, "name": stock.name, "reason": reason})
    return issues


def _set(scan_id: int, **fields) -> None:
    with SessionLocal() as db:
        scan = db.get(Scan, scan_id)
        for k, v in fields.items():
            setattr(scan, k, v)
        db.commit()


def run_scan(scan_id: int) -> None:
    s = get_settings()
    try:
        universe, etfs = load_universe(), load_etfs()
        _set(scan_id, status="running", progress=f"Chargement des cours ({len(universe)} titres)")
        histories = get_provider().history([*universe, *etfs, INDEX_TICKER])
        if not any(t in histories for t in universe):
            raise RuntimeError("Aucun cours récupéré auprès du fournisseur de données")

        _set(scan_id, progress="Calcul des indicateurs et des scores")
        ranking, ctx, pooled = analyse_universe(histories)
        if not ranking:
            raise RuntimeError("Historique insuffisant pour calculer les scores")
        market = market_regime(histories.get(INDEX_TICKER))
        _set(scan_id, progress="Calibration des probabilités")
        cal = calibrate(
            pooled, benchmark_forward(histories.get(BENCHMARK_ETF), histories.get(INDEX_TICKER)))

        policy = ranking_policy(cal)
        with SessionLocal() as db:
            news_review = news_eval.evaluate_recorded(db, histories)
        news_bonus = news_eval.bonus_applies(news_review["verdict"])

        _set(scan_id, progress="Données fondamentales de la présélection")
        presorted = sorted(ranking, key=lambda r: (beat_edge(policy, r["ticker"]), r["score"]), reverse=True)
        shortlist = presorted[: 2 * s.top_n]
        fundamentals = get_fundamentals([r["ticker"] for r in shortlist])
        picks = select_top(shortlist, fundamentals, s.top_n, s.max_per_sector, s.fundamental_weight, policy)

        opps, quota = [], NewsQuota()
        previous = recent_news_analyses([r["ticker"] for r in picks])
        for i, row in enumerate(picks, 1):
            _set(scan_id, progress=f"Analyse des actualités ({i}/{len(picks)}) : {row['name']}")
            opp = build_opportunity(row, ctx[row["ticker"]], pooled, cal)
            headlines = fetch_headlines(row["name"], s.news_max_headlines)
            calls = quota.calls
            news = analyse_news(row["name"], row["ticker"], headlines, quota,
                                previous.get(row["ticker"], {}).get(headlines_key(headlines)))
            opp["details"]["beat_edge"] = row["beat_edge"]
            opps.append(apply_context(opp, news, market, news_bonus))
            if quota.calls > calls:  # un appel IA a réellement eu lieu
                time.sleep(s.news_pause_seconds)
        log.info("Scan %s : %s appel(s) à l'IA%s", scan_id, quota.calls,
                 " (quota gratuit du jour épuisé)" if quota.exhausted else "")
        opps.sort(key=lambda o: (o["details"]["beat_edge"], o["adjusted_score"]), reverse=True)

        with SessionLocal() as db:
            scan = db.get(Scan, scan_id)
            scan.ranking = ranking
            markets = sorted({s.market for s in universe.values()})
            scan.market = {"regime": market, "benchmark": BENCHMARK_LABEL,
                           "universe": f"{len(universe)} actions éligibles au PEA " + (
                               "cotées à Paris" if markets == ["France"]
                               else "de la zone euro (" + ", ".join(markets) + ")"),
                           "etfs": etf_table(histories),
                           "issues": universe_issues(histories, ranking),
                           "calibration": {str(h): r for h, r in cal.reports.items()},
                           "policy": {
                               "ranking_by_probability": policy["by_probability"],
                               "ranking_horizon": policy["horizon"],
                               "ranking_skill_pct": policy["skill_pct"],
                               "news_bonus": news_bonus, "news_verdict": news_review["verdict"]}}
            scan.opportunities = [Opportunity(rank=i, **o) for i, o in enumerate(opps, 1)]
            scan.status, scan.progress, scan.finished_at = "done", "Terminé", utcnow()
            db.commit()
    except Exception as exc:
        log.exception("Scan %s en échec", scan_id)
        _set(scan_id, status="failed", error=str(exc)[:500], finished_at=utcnow())
        return

    try:  # alertes : un échec ici n'invalide pas le scan
        from app.services.alerts import after_scan

        after_scan(scan_id)
    except Exception:
        log.exception("Traitements d'après-scan en échec (scan %s)", scan_id)
