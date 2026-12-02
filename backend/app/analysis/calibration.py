"""Probabilité calibrée qu'un titre fasse mieux que l'ETF de référence.

Pour chaque jour de l'historique de chaque titre, on connaît ses facteurs (score technique,
momentum 12 mois hors dernier mois, volatilité, distance à la moyenne 200 séances, repli sur un an,
secteur) et, pour chaque horizon, la réponse à « a-t-il fait mieux que l'ETF de référence
(dividendes réinvestis ; l'indice avant la création de l'ETF) ? ».

Deux modèles sont mis en concurrence pour chaque horizon :
- « tranches » : fréquence de réussite par tranche de 10 points de score technique, lissée ;
- « multi-facteurs » : régression logistique sur les facteurs, exprimés en rang du jour parmi
  tous les titres (robuste aux valeurs extrêmes, et indépendant du niveau général du marché).

Fiabilité mesurée hors échantillon : chaque année de test est prédite par un modèle appris
uniquement sur les cas dont l'issue était connue avant son début. Le score de Brier compare la
probabilité annoncée à ce qui s'est produit ; on le confronte à celui d'une prédiction naïve
(toujours le taux moyen). Le modèle retenu est celui qui fait le mieux hors échantillon.
"""

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from app.analysis.scoring import CALIBRATION_HORIZONS, forward_returns

BIN_WIDTH = 10
PRIOR_WEIGHT = 200  # cas fictifs au taux moyen : lisse les tranches peu peuplées
TEST_YEARS = 5
MIN_TRAIN = 2000
MAX_FIT_ROWS = 200_000  # sous-échantillon d'apprentissage (calcul rapide, résultat stable)
L2 = 1.0  # pénalité qui garde les coefficients modestes (moins de surapprentissage)
REPORT_EDGES = [0.0, 0.40, 0.45, 0.50, 0.55, 0.60, 1.01]
MIN_REPORT = 50
FACTORS = {  # colonne : libellé affiché
    "score": "Score technique",
    "mom_12_1": "Momentum 12 mois (hors dernier mois)",
    "volatility": "Volatilité 60 séances",
    "dist_sma200": "Écart à la moyenne 200 séances",
    "drawdown_1y": "Repli depuis le plus haut d'un an",
}
MODEL_LABELS = {"bins": "tranches de score", "logit": "multi-facteurs"}


@dataclass
class Calibration:
    models: dict[int, dict] = field(default_factory=dict)  # modèle retenu, appris sur tout l'historique
    reports: dict[int, dict] = field(default_factory=dict)  # mesure hors échantillon
    current: dict[int, dict[str, float]] = field(default_factory=dict)  # probabilité du jour par titre


def benchmark_forward(etf: pd.DataFrame | None, index: pd.DataFrame | None) -> pd.DataFrame:
    """Rendements futurs de la référence : l'ETF, et l'indice avant la création de l'ETF."""
    parts = [forward_returns(df["Close"], CALIBRATION_HORIZONS)
             for df in (etf, index) if df is not None and len(df)]
    if not parts:
        return pd.DataFrame(columns=CALIBRATION_HORIZONS)
    out = parts[0]
    for p in parts[1:]:
        out = out.combine_first(p)
    return out


def _horizons(pooled: pd.DataFrame) -> list[int]:
    return [h for h in CALIBRATION_HORIZONS if h in pooled.columns]


def outcomes(pooled: pd.DataFrame, bench: pd.DataFrame) -> pd.DataFrame:
    """Une ligne par titre et par jour : facteurs, puis 1 / 0 / NaN (inconnu) par horizon."""
    b = bench.reindex(pooled.index)
    keep = [c for c in ("ticker", "sector", "eligible", *FACTORS) if c in pooled.columns]
    out = pooled[keep].copy()
    for h in _horizons(pooled):
        diff = pooled[h].to_numpy(dtype=float) - b[h].to_numpy(dtype=float)
        out[h] = np.where(np.isnan(diff), np.nan, (diff > 0).astype(float))
    return out


class Design:
    """Facteurs de chaque ligne : rang du jour parmi les titres (−0,5 à +0,5) et secteur.

    La matrice complète (une colonne par secteur) n'est construite que pour les lignes
    demandées : sur ~400 titres × 15 ans, elle pèserait plusieurs centaines de Mo."""

    def __init__(self, df: pd.DataFrame):
        by_day = df.groupby(level=0, observed=True)
        self.factors = [f for f in FACTORS if f in df.columns]
        self.ranks = np.column_stack([
            np.nan_to_num(by_day[f].rank(pct=True).to_numpy(dtype=float) - 0.5)  # inconnu : rang médian
            for f in self.factors]).astype(np.float32) if self.factors else np.zeros((len(df), 0), np.float32)
        if "sector" in df.columns:
            codes = pd.Categorical(df["sector"])
            self.sectors = list(codes.categories)[1:]  # le premier sert de référence
            self.codes = codes.codes.astype(np.int16)
        else:
            self.sectors, self.codes = [], np.zeros(len(df), np.int16)
        self.names = ["const", *self.factors, *(f"sector:{s}" for s in self.sectors)]

    @property
    def width(self) -> int:
        return len(self.names)

    def rows(self, idx: np.ndarray) -> np.ndarray:
        onehot = (self.codes[idx, None] == np.arange(1, len(self.sectors) + 1)[None, :])
        return np.column_stack([np.ones(len(idx)), self.ranks[idx], onehot]).astype(float)


# --- Modèle « tranches de score »

def _bins(scores: np.ndarray) -> np.ndarray:
    return np.clip((np.nan_to_num(scores, nan=50) // BIN_WIDTH).astype(int), 0, 100 // BIN_WIDTH - 1)


def fit(scores: np.ndarray, beats: np.ndarray) -> dict:
    ok = ~np.isnan(scores) & ~np.isnan(beats)
    s, y = scores[ok], beats[ok]
    base = float(y.mean()) if len(y) else 0.5
    b = _bins(s)
    n = np.bincount(b, minlength=100 // BIN_WIDTH)
    wins = np.bincount(b, weights=y, minlength=100 // BIN_WIDTH)
    probs = (wins + PRIOR_WEIGHT * base) / (n + PRIOR_WEIGHT)
    return {"kind": "bins", "base_rate": base, "probs": probs.tolist(), "counts": n.tolist(),
            "samples": int(len(y))}


def predict(model: dict, score: float) -> float:
    """Probabilité du modèle « tranches » pour un score technique."""
    return float(np.asarray(model["probs"])[_bins(np.array([score]))[0]])


# --- Modèle « multi-facteurs » (régression logistique pénalisée, méthode de Newton)

def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-np.clip(z, -30, 30)))


def fit_logit(x: np.ndarray, y: np.ndarray, names: list[str]) -> dict:
    w = np.zeros(x.shape[1])
    penalty = np.full(x.shape[1], L2)
    penalty[0] = 0  # pas de pénalité sur la constante
    for _ in range(25):
        p = _sigmoid(x @ w)
        grad = x.T @ (p - y) + penalty * w
        hess = (x * (p * (1 - p))[:, None]).T @ x + np.diag(penalty)
        step = np.linalg.solve(hess, grad)
        w -= step
        if np.max(np.abs(step)) < 1e-6:
            break
    return {"kind": "logit", "base_rate": float(y.mean()), "names": names, "weights": w.tolist(),
            "samples": int(len(y))}


def predict_logit(model: dict, x: np.ndarray) -> np.ndarray:
    return _sigmoid(x @ np.asarray(model["weights"]))


def _sample(idx: np.ndarray, seed: int) -> np.ndarray:
    if len(idx) <= MAX_FIT_ROWS:
        return idx
    return np.sort(np.random.default_rng(seed).choice(idx, MAX_FIT_ROWS, replace=False))


def _fit_kind(kind: str, df: pd.DataFrame, x: Design, h: int, rows: np.ndarray) -> dict:
    y = df[h].to_numpy()[rows]
    if kind == "bins":
        return fit(df["score"].to_numpy()[rows], y)
    return fit_logit(x.rows(rows), y, x.names)


def _predict_kind(model: dict, df: pd.DataFrame, x: Design, rows: np.ndarray) -> np.ndarray:
    if model["kind"] == "bins":
        return np.asarray(model["probs"])[_bins(df["score"].to_numpy()[rows])]
    return predict_logit(model, x.rows(rows))


def _brier_table(p: np.ndarray, y: np.ndarray) -> list[dict]:
    table = []
    for lo, hi in zip(REPORT_EDGES[:-1], REPORT_EDGES[1:], strict=True):
        sel = (p >= lo) & (p < hi)
        if sel.sum() >= MIN_REPORT:
            table.append({"from_pct": round(lo * 100), "to_pct": round(min(hi, 1) * 100),
                          "predicted_pct": round(float(p[sel].mean()) * 100, 1),
                          "realized_pct": round(float(y[sel].mean()) * 100, 1),
                          "samples": int(sel.sum())})
    return table


def _known(df: pd.DataFrame, h: int) -> np.ndarray:
    """Lignes à l'issue connue, limitées à l'univers daté quand il est fourni (biais du survivant)."""
    ok = ~np.isnan(df[h].to_numpy()) & ~np.isnan(df["score"].to_numpy())
    if "eligible" in df.columns:
        ok &= df["eligible"].to_numpy(dtype=bool)
    return np.flatnonzero(ok)


def evaluate(df: pd.DataFrame, x: Design, h: int) -> dict | None:
    """Calibration hors échantillon des deux modèles sur les dernières années, pour un horizon."""
    known = _known(df, h)
    if not len(known):
        return None
    dates = df.index[known]
    kinds = ["bins", "logit"] if x.width > 1 else ["bins"]
    preds = {k: [] for k in kinds}
    naive, ys, tested = [], [], []
    for year in sorted(set(dates.year))[-TEST_YEARS:]:
        start, end = pd.Timestamp(year, 1, 1), pd.Timestamp(year + 1, 1, 1)
        # Issue connue avant le début de l'année testée (h séances ≈ 1,5 h jours calendaires)
        train = known[dates < start - pd.Timedelta(days=int(h * 1.5) + 1)]
        test = known[(dates >= start) & (dates < end)]
        if len(train) < MIN_TRAIN or not len(test):
            continue
        train = _sample(train, year)
        for k in kinds:
            preds[k].append(_predict_kind(_fit_kind(k, df, x, h, train), df, x, test))
        naive.append(np.full(len(test), df[h].to_numpy()[train].mean()))
        ys.append(df[h].to_numpy()[test])
        tested.append(year)
    if not tested:
        return None
    y, q = np.concatenate(ys), np.concatenate(naive)
    brier_naive = float(np.mean((q - y) ** 2))
    skills = {}
    for k in kinds:
        brier = float(np.mean((np.concatenate(preds[k]) - y) ** 2))
        skills[k] = (1 - brier / brier_naive) * 100 if brier_naive else 0.0
    best = max(kinds, key=lambda k: skills[k])
    p = np.concatenate(preds[best])
    return {
        "horizon": h, "test_years": tested, "samples": int(len(y)),
        "base_rate_pct": round(float(y.mean()) * 100, 1),
        "model": best, "model_label": MODEL_LABELS[best],
        "brier": round(float(np.mean((p - y) ** 2)), 4), "brier_naive": round(brier_naive, 4),
        "skill_pct": round(skills[best], 2),
        "skill_by_model_pct": {k: round(v, 2) for k, v in skills.items()},
        "table": _brier_table(p, y),
    }


def _factor_weights(model: dict) -> list[dict]:
    """Effet de chaque facteur numérique : écart de probabilité entre le titre le mieux et le
    moins bien classé du jour sur ce facteur, toutes choses égales par ailleurs (points de %)."""
    w = dict(zip(model["names"], model["weights"], strict=True))
    base = np.log(model["base_rate"] / (1 - model["base_rate"]))
    return [{"factor": f, "label": FACTORS[f],
             "effect_pct": round(float(_sigmoid(np.array(base + w[f] / 2)) -
                                       _sigmoid(np.array(base - w[f] / 2))) * 100, 1)}
            for f in FACTORS if f in w]


def calibrate(pooled: pd.DataFrame, bench: pd.DataFrame) -> Calibration:
    """Met les deux modèles en concurrence pour chaque horizon et calcule la probabilité du jour."""
    result = Calibration()
    if pooled.empty or bench.empty or "score" not in pooled.columns:
        return result
    df = outcomes(pooled, bench)
    x = Design(df)
    last = (df.reset_index().groupby("ticker").tail(1).index.to_numpy()
            if "ticker" in df.columns else np.array([], dtype=int))
    for h in _horizons(pooled):
        known = _known(df, h)
        if len(known) < MIN_TRAIN:
            continue
        report = evaluate(df, x, h)
        kind = report["model"] if report else "bins"
        model = _fit_kind(kind, df, x, h, _sample(known, h))
        if kind == "logit":
            model["factors"] = _factor_weights(model)
            if report:
                report["factors"] = model["factors"]
        result.models[h] = model
        if report:
            result.reports[h] = report
        if len(last):
            probs = _predict_kind(model, df, x, last)
            result.current[h] = dict(zip(df["ticker"].to_numpy()[last], probs.tolist(), strict=True))
    return result
