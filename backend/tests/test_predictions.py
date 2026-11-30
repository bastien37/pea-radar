"""Probabilité calibrée de battre l'ETF CAC 40 et bilan de l'IA des actualités."""

from types import SimpleNamespace

import numpy as np
import pandas as pd

from app.analysis import calibration, news_eval
from app.analysis.scoring import HORIZONS
from app.daily_scan import daily_scan


def _pooled(informative: bool, seed: int = 0) -> tuple[pd.DataFrame, pd.DataFrame]:
    """40 titres × 8 ans ; si `informative`, un score élevé précède une surperformance."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2017-01-02", "2024-12-31")
    bench = pd.DataFrame({h: np.zeros(len(dates)) for h in HORIZONS}, index=dates)
    parts = []
    for _ in range(40):
        score = rng.uniform(0, 100, len(dates))
        edge = (score - 50) / 1000 if informative else 0.0
        parts.append(pd.DataFrame({h: edge + rng.normal(0, 0.05, len(dates)) for h in HORIZONS},
                                  index=dates).assign(score=score))
    return pd.concat(parts), bench


def test_calibration_detects_an_informative_score():
    models, reports = calibration.calibrate(*_pooled(informative=True))
    m = models[20]
    assert calibration.predict(m, 95) > 0.6 > 0.4 > calibration.predict(m, 5)
    r = reports[20]
    assert r["skill_pct"] > 3 and len(r["test_years"]) == calibration.TEST_YEARS
    # Hors échantillon, les probabilités annoncées se réalisent (à 5 points près)
    assert all(abs(row["predicted_pct"] - row["realized_pct"]) < 5 for row in r["table"])


def test_calibration_shows_no_skill_for_a_random_score():
    models, reports = calibration.calibrate(*_pooled(informative=False))
    assert abs(calibration.predict(models[20], 95) - 0.5) < 0.05
    assert reports[20]["skill_pct"] < 0.5  # pas mieux que le taux moyen


def test_benchmark_uses_etf_then_index_before_its_creation():
    dates = pd.bdate_range("2020-01-01", periods=200)
    index = pd.DataFrame({"Close": np.linspace(100, 200, 200)}, index=dates)
    etf = pd.DataFrame({"Close": np.full(100, 50.0)}, index=dates[100:])
    b = calibration.benchmark_forward(etf, index)
    assert b.loc[dates[0], 10] > 0  # avant l'ETF : l'indice
    assert b.loc[dates[120], 10] == 0  # ensuite : l'ETF, plat


def _news_case(n_tickers: int, informative: bool):
    rng = np.random.default_rng(1)
    dates = pd.bdate_range("2025-01-01", periods=400)
    bench = pd.DataFrame({"Close": np.full(len(dates), 100.0)}, index=dates)
    histories, opps = {}, []
    for k in range(n_tickers):
        t = f"T{k}"
        moves = np.ones(len(dates))
        for j in range(0, 360, 30):  # un avis tous les 30 jours de bourse
            signal = rng.choice([-0.8, 0.0, 0.8])
            drift = 1 + (0.003 * np.sign(signal) if informative else 0) + rng.normal(0, 0.001)
            moves[j + 1: j + 21] = drift
            opps.append(SimpleNamespace(ticker=t, price_date=dates[j].strftime("%Y-%m-%d"),
                                        news={"status": "ok", "sentiment": signal, "confidence": 1.0}))
        histories[t] = pd.DataFrame({"Close": 100 * np.cumprod(moves)}, index=dates)
    return opps, histories, bench


def test_news_verdict_needs_enough_data_then_detects_signal():
    opps, hist, bench = _news_case(2, informative=True)
    assert news_eval.evaluate(*news_eval.observations(opps, hist, bench))["verdict"] == "insuffisant"
    opps, hist, bench = _news_case(10, informative=True)
    res = news_eval.evaluate(*news_eval.observations(opps, hist, bench))
    assert res["verdict"] == "utile"
    assert res["groups"]["positif"]["mean_excess_pct"] > 0 > res["groups"]["négatif"]["mean_excess_pct"]
    opps, hist, bench = _news_case(10, informative=False)
    assert news_eval.evaluate(*news_eval.observations(opps, hist, bench))["verdict"] == "sans effet démontré"


def test_news_keeps_one_opinion_per_ticker_every_four_weeks():
    dates = pd.bdate_range("2025-01-01", periods=60)
    hist = {"A": pd.DataFrame({"Close": np.linspace(100, 110, 60)}, index=dates)}
    bench = pd.DataFrame({"Close": np.full(60, 100.0)}, index=dates)
    opps = [SimpleNamespace(ticker="A", price_date=d.strftime("%Y-%m-%d"),
                            news={"status": "ok", "sentiment": 0.5, "confidence": 1.0}) for d in dates[:10]]
    obs, pending = news_eval.observations(opps, hist, bench)
    assert len(obs) + pending == 1


def test_scan_exposes_probability_and_news_evaluation(auth_client):
    daily_scan()
    result = auth_client.get("/api/scans/latest").json()["result"]
    assert result["market"]["calibration"]
    beat = result["opportunities"][0]["details"]["beat_index"]
    assert 0 <= beat["probability_pct"] <= 100 and beat["horizon"] > 0
    ev = auth_client.get("/api/opportunities/news-evaluation").json()
    assert ev["verdict"] == "insuffisant" and ev["horizon"] == 20
