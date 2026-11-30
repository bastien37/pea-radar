"""Probabilité calibrée qu'un titre fasse mieux que l'ETF CAC 40, d'après son score technique.

Pour chaque jour de l'historique de chaque titre, on connaît le score technique et, pour chaque
horizon, la réponse à « le titre a-t-il fait mieux que l'ETF CAC 40 (dividendes réinvestis) ? ».
La probabilité d'un score est la fréquence de réussite observée dans sa tranche de 10 points,
ramenée vers le taux moyen quand la tranche compte peu de cas.

Fiabilité mesurée hors échantillon : chaque année de test est prédite par un modèle appris
uniquement sur les cas dont l'issue était connue avant son début. Le score de Brier compare la
probabilité annoncée à ce qui s'est produit ; on le confronte à celui d'une prédiction naïve
(toujours le taux moyen). Un gain nul signifie que le score n'apporte aucune information.
"""

import numpy as np
import pandas as pd

from app.analysis.scoring import HORIZONS, forward_returns

BIN_WIDTH = 10
PRIOR_WEIGHT = 200  # cas fictifs au taux moyen : lisse les tranches peu peuplées
TEST_YEARS = 5
MIN_TRAIN = 2000
# Tranches de probabilité annoncée pour le tableau de calibration
REPORT_EDGES = [0.0, 0.40, 0.45, 0.50, 0.55, 0.60, 1.01]
MIN_REPORT = 50


def benchmark_forward(etf: pd.DataFrame | None, index: pd.DataFrame | None) -> pd.DataFrame:
    """Rendements futurs de la référence : l'ETF CAC 40, et l'indice avant la création de l'ETF."""
    parts = [forward_returns(df["Close"]) for df in (etf, index) if df is not None and len(df)]
    if not parts:
        return pd.DataFrame(columns=HORIZONS)
    out = parts[0]
    for p in parts[1:]:
        out = out.combine_first(p)
    return out


def outcomes(pooled: pd.DataFrame, bench: pd.DataFrame) -> pd.DataFrame:
    """Une ligne par titre et par jour : score, puis 1 / 0 / NaN (inconnu) par horizon."""
    b = bench.reindex(pooled.index)
    out = pd.DataFrame({"score": pooled["score"].to_numpy(dtype=float)}, index=pooled.index)
    for h in HORIZONS:
        diff = pooled[h].to_numpy(dtype=float) - b[h].to_numpy(dtype=float)
        out[h] = np.where(np.isnan(diff), np.nan, (diff > 0).astype(float))
    return out


def _bins(scores: np.ndarray) -> np.ndarray:
    return np.clip((scores // BIN_WIDTH).astype(int), 0, 100 // BIN_WIDTH - 1)


def fit(scores: np.ndarray, beats: np.ndarray) -> dict:
    ok = ~np.isnan(scores) & ~np.isnan(beats)
    s, y = scores[ok], beats[ok]
    base = float(y.mean()) if len(y) else 0.5
    b = _bins(s)
    n = np.bincount(b, minlength=100 // BIN_WIDTH)
    wins = np.bincount(b, weights=y, minlength=100 // BIN_WIDTH)
    probs = (wins + PRIOR_WEIGHT * base) / (n + PRIOR_WEIGHT)
    return {"base_rate": base, "probs": probs.tolist(), "counts": n.tolist(), "samples": int(len(y))}


def predict(model: dict, score: float) -> float:
    return float(np.asarray(model["probs"])[_bins(np.array([score]))[0]])


def evaluate(df: pd.DataFrame, h: int) -> dict | None:
    """Calibration hors échantillon sur les dernières années, pour un horizon."""
    data = df[["score", h]].dropna()
    if data.empty:
        return None
    years = sorted(set(data.index.year))
    preds, naive, ys, tested = [], [], [], []
    for year in years[-TEST_YEARS:]:
        start, end = pd.Timestamp(year, 1, 1), pd.Timestamp(year + 1, 1, 1)
        # Issue connue avant le début de l'année testée (h séances ≈ 1,5 h jours calendaires)
        train = data[data.index < start - pd.Timedelta(days=int(h * 1.5) + 1)]
        test = data[(data.index >= start) & (data.index < end)]
        if len(train) < MIN_TRAIN or test.empty:
            continue
        model = fit(train["score"].to_numpy(), train[h].to_numpy())
        preds.append(np.asarray(model["probs"])[_bins(test["score"].to_numpy())])
        naive.append(np.full(len(test), model["base_rate"]))
        ys.append(test[h].to_numpy())
        tested.append(year)
    if not preds:
        return None
    p, q, y = np.concatenate(preds), np.concatenate(naive), np.concatenate(ys)
    brier, brier_naive = float(np.mean((p - y) ** 2)), float(np.mean((q - y) ** 2))
    table = []
    for lo, hi in zip(REPORT_EDGES[:-1], REPORT_EDGES[1:], strict=True):
        sel = (p >= lo) & (p < hi)
        if sel.sum() >= MIN_REPORT:
            table.append({"from_pct": round(lo * 100), "to_pct": round(min(hi, 1) * 100),
                          "predicted_pct": round(float(p[sel].mean()) * 100, 1),
                          "realized_pct": round(float(y[sel].mean()) * 100, 1),
                          "samples": int(sel.sum())})
    return {
        "horizon": h, "test_years": tested, "samples": int(len(y)),
        "base_rate_pct": round(float(y.mean()) * 100, 1),
        "brier": round(brier, 4), "brier_naive": round(brier_naive, 4),
        "skill_pct": round((1 - brier / brier_naive) * 100, 2) if brier_naive else 0.0,
        "table": table,
    }


def calibrate(pooled: pd.DataFrame, bench: pd.DataFrame) -> tuple[dict[int, dict], dict[int, dict]]:
    """Retourne (modèle appris sur tout l'historique connu, rapport hors échantillon) par horizon."""
    if pooled.empty or bench.empty:
        return {}, {}
    df = outcomes(pooled, bench)
    models, reports = {}, {}
    for h in HORIZONS:
        known = df[["score", h]].dropna()
        if len(known) >= MIN_TRAIN:
            models[h] = fit(known["score"].to_numpy(), known[h].to_numpy())
            if (report := evaluate(df, h)) is not None:
                reports[h] = report
    return models, reports
