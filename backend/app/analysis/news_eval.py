"""L'avis de l'IA sur l'actualité apporte-t-il quelque chose ?

Chaque avis enregistré par un scan (sentiment × confiance) est confronté à ce que le titre a fait
face à l'ETF de référence pendant les 20 séances suivantes. Les avis ne peuvent pas être rejoués sur le
passé : ce bilan se construit au fil des scans.

Le scan tourne chaque jour et un titre reste souvent plusieurs jours dans le top : des fenêtres de
20 séances qui se chevauchent ne sont pas des observations indépendantes et gonfleraient la
significativité. On ne garde donc qu'un avis par titre toutes les 4 semaines.
"""

import math
from datetime import date, timedelta

import numpy as np
import pandas as pd

HORIZON = 20  # séances
SPACING = timedelta(days=28)
THRESHOLD = 0.2  # |sentiment × confiance| au-delà duquel l'avis compte comme positif / négatif
MIN_TOTAL = 60
MIN_GROUP = 15


def _close_on_or_before(df: pd.DataFrame, day: pd.Timestamp) -> float | None:
    s = df["Close"].loc[:day]
    return float(s.iloc[-1]) if len(s) else None


def observations(opps: list, histories: dict[str, pd.DataFrame],
                 bench: pd.DataFrame | None) -> tuple[list, int]:
    """Retourne (observations arrivées à terme, nombre d'avis encore en attente).

    `opps` : objets avec ticker, price_date (AAAA-MM-JJ), news (dict)."""
    kept: dict[str, date] = {}
    obs, pending = [], 0
    for o in sorted(opps, key=lambda o: o.price_date):
        news = o.news or {}
        if news.get("status") != "ok":
            continue
        day = date.fromisoformat(o.price_date)
        if o.ticker in kept and day - kept[o.ticker] < SPACING:
            continue
        kept[o.ticker] = day
        df = histories.get(o.ticker)
        if df is None or bench is None:
            continue
        ts = pd.Timestamp(day)
        after = df[df.index > ts]
        if len(after) < HORIZON:
            pending += 1
            continue
        start, end_day = _close_on_or_before(df, ts), after.index[HORIZON - 1]
        b0, b1 = _close_on_or_before(bench, ts), _close_on_or_before(bench, end_day)
        if not (start and b0 and b1):
            continue
        stock = float(after["Close"].iloc[HORIZON - 1]) / start - 1
        obs.append({"ticker": o.ticker, "date": o.price_date,
                    "signal": float(news["sentiment"]) * float(news["confidence"]),
                    "excess_pct": (stock - (b1 / b0 - 1)) * 100})
    return obs, pending


def _group(rows: list[dict]) -> dict:
    x = np.array([r["excess_pct"] for r in rows])
    return {"samples": len(rows),
            "mean_excess_pct": round(float(x.mean()), 2) if len(x) else None,
            "beat_rate_pct": round(float((x > 0).mean()) * 100, 1) if len(x) else None}


def evaluate(obs: list[dict], pending: int) -> dict:
    groups = {
        "positif": [r for r in obs if r["signal"] >= THRESHOLD],
        "neutre": [r for r in obs if -THRESHOLD < r["signal"] < THRESHOLD],
        "négatif": [r for r in obs if r["signal"] <= -THRESHOLD],
    }
    out = {"horizon": HORIZON, "samples": len(obs), "pending": pending,
           "groups": {k: _group(v) for k, v in groups.items()},
           "correlation": None, "t_stat": None}
    if len(obs) >= 3:
        s = pd.Series([r["signal"] for r in obs]).rank()
        e = pd.Series([r["excess_pct"] for r in obs]).rank()
        rho = float(s.corr(e)) if s.std() and e.std() else 0.0
        t = rho * math.sqrt((len(obs) - 2) / max(1 - rho * rho, 1e-9))
        out["correlation"], out["t_stat"] = round(rho, 3), round(t, 2)
    enough = len(obs) >= MIN_TOTAL and min(len(groups["positif"]), len(groups["négatif"])) >= MIN_GROUP
    if not enough:
        out["verdict"] = "insuffisant"
    elif out["t_stat"] >= 2:
        out["verdict"] = "utile"
    elif out["t_stat"] <= -2:
        out["verdict"] = "trompeur"
    else:
        out["verdict"] = "sans effet démontré"
    return out


def bonus_applies(verdict: str) -> bool:
    """Le bonus d'actualité reste appliqué tant que rien ne montre qu'il est inutile ou trompeur."""
    return verdict in ("insuffisant", "utile")


def evaluate_recorded(db, histories: dict[str, pd.DataFrame]) -> dict:
    """Bilan des avis enregistrés en base, `histories` devant contenir leurs titres et la référence."""
    from sqlalchemy import select

    from app.models import Opportunity
    from app.universe import BENCHMARK_ETF, INDEX_TICKER

    opps = db.scalars(select(Opportunity).order_by(Opportunity.id.desc()).limit(5000)).all()
    opps = [o for o in opps if (o.news or {}).get("status") == "ok"]
    bench = histories.get(BENCHMARK_ETF)
    if bench is None or bench.empty:
        bench = histories.get(INDEX_TICKER)
    return evaluate(*observations(opps, histories, bench))
