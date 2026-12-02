"""Probabilité calibrée de battre l'ETF de référence et bilan de l'IA des actualités."""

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
    cal = calibration.calibrate(*_pooled(informative=True))
    m, reports = cal.models[20], cal.reports
    assert calibration.predict(m, 95) > 0.6 > 0.4 > calibration.predict(m, 5)
    r = reports[20]
    assert r["skill_pct"] > 3 and len(r["test_years"]) == calibration.TEST_YEARS
    # Hors échantillon, les probabilités annoncées se réalisent (à 5 points près)
    assert all(abs(row["predicted_pct"] - row["realized_pct"]) < 5 for row in r["table"])


def test_calibration_shows_no_skill_for_a_random_score():
    cal = calibration.calibrate(*_pooled(informative=False))
    reports = cal.reports
    assert abs(calibration.predict(cal.models[20], 95) - 0.5) < 0.05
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


def test_news_bonus_is_cut_unless_useful_or_undecided():
    from app.services.scanner import apply_context

    assert news_eval.bonus_applies("insuffisant") and news_eval.bonus_applies("utile")
    assert not news_eval.bonus_applies("sans effet démontré") and not news_eval.bonus_applies("trompeur")
    news = {"status": "ok", "sentiment": 1.0, "confidence": 1.0, "risk_adjustment": 0}

    def opp():
        return {"score": 60, "risk_level": 2, "details": {"global_score": 60}}

    assert apply_context(opp(), news)["adjusted_score"] == 70
    cut = apply_context(opp(), news, news_bonus=False)
    assert cut["adjusted_score"] == 60 and cut["details"]["news_bonus_applied"] is False
    assert cut["news"] == news  # l'avis reste enregistré pour que le bilan continue


def test_ranking_by_probability_only_when_reliable():
    from app.services.scanner import beat_edge, ranking_policy, select_top

    model = {"kind": "logit", "base_rate": 0.5}
    probs = {"A": 0.3, "B": 0.7}
    off = ranking_policy(calibration.Calibration({40: model}, {40: {"skill_pct": -0.1}}, {40: probs}))
    on = ranking_policy(calibration.Calibration({40: model}, {40: {"skill_pct": 1.5}}, {40: probs}))
    assert not off["by_probability"] and on["by_probability"]
    assert beat_edge(on, "B") == 20.0 and beat_edge(on, "A") == -20.0 and beat_edge(off, "B") == 0.0
    rows = [{"ticker": t, "name": t, "sector": t, "score": sc} for t, sc in (("A", 95), ("B", 55))]
    assert [r["ticker"] for r in select_top(rows, {}, 2, 4, 0.2, off)] == ["A", "B"]  # par la note
    assert [r["ticker"] for r in select_top(rows, {}, 2, 4, 0.2, on)] == ["B", "A"]  # par probabilité


def test_multifactor_model_wins_when_momentum_predicts():
    """Le score technique est du bruit, le momentum prédit : le modèle multi-facteurs doit être
    retenu, et le momentum ressortir comme le facteur qui compte."""
    rng = np.random.default_rng(3)
    dates = pd.bdate_range("2017-01-02", "2024-12-31")
    parts = []
    for k in range(40):
        mom = rng.normal(0, 0.2, len(dates))
        parts.append(pd.DataFrame({h: mom / 10 + rng.normal(0, 0.05, len(dates)) for h in (20, 40)},
                                  index=dates).assign(
            score=rng.uniform(0, 100, len(dates)), mom_12_1=mom,
            volatility=rng.uniform(0.1, 0.4, len(dates)), ticker=f"T{k}", sector=f"S{k % 4}"))
    pooled = pd.concat(parts)
    bench = pd.DataFrame({h: np.zeros(len(dates)) for h in (20, 40)}, index=dates)
    cal = calibration.calibrate(pooled, bench)
    r = cal.reports[40]
    assert r["model"] == "logit" and r["skill_by_model_pct"]["logit"] > 3 > r["skill_by_model_pct"]["bins"]
    effects = {f["factor"]: f["effect_pct"] for f in r["factors"]}
    assert effects["mom_12_1"] > 20 and abs(effects["score"]) < 3
    assert set(cal.current[40]) == {f"T{k}" for k in range(40)}  # une probabilité du jour par titre


def test_scan_records_its_policy(auth_client):
    daily_scan()
    policy = auth_client.get("/api/scans/latest").json()["result"]["market"]["policy"]
    assert policy["news_verdict"] == "insuffisant" and policy["news_bonus"] is True
    assert isinstance(policy["ranking_by_probability"], bool) and policy["ranking_horizon"] == 40


def test_dated_universe_ignores_a_stock_before_it_became_big():
    """Biais du survivant : une petite valeur devenue grande n'est retenue qu'une fois grande."""
    from app.analysis.pit import liquid_mask

    dates = pd.bdate_range("2020-01-01", periods=300)
    big = pd.DataFrame({"Close": 100.0, "Volume": 1e6}, index=dates)
    riser = pd.DataFrame({"Close": 100.0, "Volume": np.where(np.arange(300) < 150, 1e3, 1e7)}, index=dates)
    mask = liquid_mask({"BIG1": big, "BIG2": big, "RISER": riser}, top_n=2)
    assert not mask.loc[dates[100], "RISER"] and mask.loc[dates[100], "BIG1"]
    assert mask.loc[dates[299], "RISER"]  # devenue la plus échangée : retenue
    assert not mask.loc[dates[150], "RISER"]  # décision prise avec les données de la veille


def test_backtest_and_walkforward_only_pick_from_the_dated_universe(monkeypatch):
    from app.analysis import backtest, walkforward
    from app.market.provider import SyntheticProvider

    hist = SyntheticProvider(days=900).history([f"T{k}.PA" for k in range(30)])
    allowed = {"T0.PA", "T1.PA", "T2.PA"}
    banned = set(hist) - allowed

    def mask(histories, top_n=200):
        m = pd.DataFrame(True, index=next(iter(histories.values())).index, columns=list(histories))
        m[[t for t in banned if t in m]] = False
        return m

    monkeypatch.setattr(backtest, "liquid_mask", mask)
    monkeypatch.setattr(walkforward, "liquid_mask", mask)
    res = backtest.run_backtest(hist, {t: "S" for t in hist}, None, None,
                                backtest.BacktestParams(years=3, min_score=0, max_per_sector=10))
    shown = res["trades"]["best"] + res["trades"]["worst"]
    assert res["trades"]["count"] > 0 and {t["ticker"] for t in shown} <= allowed
    _, signals = walkforward.build_signals(hist, with_score=False)
    assert all(signals[k][sorted(banned)].isna().all().all() for k in signals)
