import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  type Alert, api, type Backtest, eur, type Latest, type News, type Opportunity, pct, type WalkForward, weeks,
  type ScanPolicy,
} from "../api";
import { scanPercent } from "../scanProgress";
import Tuto from "../Tuto";

const signed = (n: number) => `${n > 0 ? "+" : n < 0 ? "−" : ""}${Math.abs(n).toLocaleString("fr-FR", { maximumFractionDigits: 1 })}`;
const num = (n: number | null | undefined, suffix = "", scale = 1) =>
  n === null || n === undefined ? "—" : `${(n * scale).toLocaleString("fr-FR", { maximumFractionDigits: 1 })}${suffix}`;

const SUB_LABELS: Record<string, string> = {
  trend: "Tendance", momentum: "Momentum", timing: "Point d'entrée",
  volume: "Volumes", stability: "Stabilité",
};

export function Risk({ level, label }: { level: number; label?: string }) {
  return (
    <span className={`risk risk-${level}`} title={`Risque ${level}/5`}>
      {"●".repeat(level)}{"○".repeat(5 - level)} {label}
    </span>
  );
}

function NewsBlock({ news }: { news: News }) {
  if (news.status === "no_key")
    return <p className="muted small">Analyse IA désactivée : renseignez OPENROUTER_API_KEY côté serveur.</p>;
  if (news.status === "no_news") return <p className="muted small">Aucune actualité récente trouvée.</p>;
  if (news.status === "quota")
    return <p className="muted small">Analyse IA non faite : quota gratuit d'OpenRouter épuisé pour aujourd'hui (50 requêtes par jour, remis à zéro à 1 h du matin). Elle reprendra au prochain scan.</p>;
  if (news.status === "error")
    return <p className="muted small">Analyse IA indisponible pour ce titre{news.error ? ` (${news.error})` : ""}.</p>;
  const s = news.sentiment ?? 0;
  return (
    <div className="news">
      <p>
        <strong className={s > 0.15 ? "pos" : s < -0.15 ? "neg" : ""}>
          Actualité {s > 0.15 ? "favorable" : s < -0.15 ? "défavorable" : "neutre"}
        </strong>{" "}
        <span className="muted small">
          (sentiment {s.toFixed(2)}, confiance {Math.round((news.confidence ?? 0) * 100)} %)
        </span>
      </p>
      <p>{news.summary}</p>
      {!!news.catalysts?.length && <p className="small pos">+ {news.catalysts.join(" · ")}</p>}
      {!!news.risks?.length && <p className="small neg">− {news.risks.join(" · ")}</p>}
      <details>
        <summary className="small muted">
          {news.headlines.length} titres analysés par {news.model}
          {news.cached && " · avis repris d'un scan précédent (titres inchangés, sans appel à l'IA)"}
        </summary>
        <ul className="small">
          {news.headlines.map((h) => (
            <li key={h.link}>
              <a href={h.link} target="_blank" rel="noopener noreferrer">{h.title}</a>{" "}
              <span className="muted">{h.published}</span>
            </li>
          ))}
        </ul>
      </details>
    </div>
  );
}

function OpportunityCard({ o, benchmark }: { o: Opportunity; benchmark: string }) {
  const d = o.details;
  const est = d.estimate;
  const f = d.fundamentals ?? {};
  const fundBonus = (d.global_score ?? o.score) - o.score;
  const newsBonus = o.adjusted_score - (d.global_score ?? o.score);
  return (
    <article className="card opp">
      <header>
        <span className="rank">{o.rank}</span>
        <div>
          <h3><Link to={`/titre/${o.ticker}`}>{o.name}</Link></h3>
          <span className="muted small">{o.ticker} · {eur(o.price)} au {o.price_date}</span>
          <div className="tags">
            {o.market && o.market !== "France" && <span className="tag">{o.market}</span>}
            {o.sector && <span className="tag">{o.sector}</span>}
            {d.earnings_warning && <span className="tag neg">Résultats dans {d.earnings_in_days} j</span>}
            {d.market_unfavorable && <span className="tag neg">Marché baissier</span>}
          </div>
        </div>
        <div className="score" title="Score technique ajusté de l'actualité">
          {o.adjusted_score.toFixed(0)}<span>/100</span>
        </div>
      </header>
      <p className="small muted breakdown">
        Technique <strong>{o.score.toFixed(0)}</strong> · Fondamentaux <strong>{d.fundamental_score == null ? "—" : signed(fundBonus)}</strong> ·
        Actualité <strong title={d.news_bonus_applied === false ? "Bonus coupé : le bilan de l'IA n'a pas montré d'utilité" : undefined}>
          {o.news.status !== "ok" ? "—" : d.news_bonus_applied === false ? "coupé" : signed(newsBonus)}</strong>
      </p>
      <div className="kpis">
        <div><span className="muted small">Risque</span><Risk level={o.risk_level} label={o.risk_label} /></div>
        <div>
          <span className="muted small">Évolution passée (médiane)</span>
          <strong className={o.expected_gain_pct >= 0 ? "pos" : "neg"}>{pct(o.expected_gain_pct)}</strong>
          <span className="muted small">de {pct(o.gain_low_pct)} à {pct(o.gain_high_pct)}</span>
        </div>
        <div>
          <span className="muted small">Horizon observé</span>
          <strong>{o.holding_days} séances</strong>
          <span className="muted small">{weeks(o.holding_days)}</span>
        </div>
        <div>
          <span className="muted small">Hausses passées</span>
          <strong>{Math.round(o.win_rate * 100)} %</strong>
          <span className="muted small">stop suggéré {eur(o.stop_loss)}</span>
        </div>
      </div>
      {d.beat_index && (
        <p className="small beat" title="Probabilité calibrée sur l'historique du score technique (voir Simulation › Fiabilité des prédictions)">
          Faire mieux que l'{benchmark} en {d.beat_index.horizon} séances :{" "}
          <strong className={d.beat_index.probability_pct > d.beat_index.base_rate_pct ? "pos" : "neg"}>
            {d.beat_index.probability_pct.toLocaleString("fr-FR")} %</strong>
          <span className="muted"> (en moyenne {d.beat_index.base_rate_pct.toLocaleString("fr-FR")} %
            {d.beat_index.skill_pct != null && d.beat_index.skill_pct <= 0 && " · probabilité peu fiable"})</span>
        </p>
      )}
      <div className="bars">
        {Object.entries(o.details.subscores).map(([k, v]) => (
          <div key={k} title={`${SUB_LABELS[k]} : ${v}/100`}>
            <span className="small muted">{SUB_LABELS[k]}</span>
            <div className="bar"><i style={{ width: `${v}%` }} /></div>
          </div>
        ))}
      </div>
      <div className="funda small">
        <span><span className="muted">PER</span> {num(f.forward_pe ?? f.pe)}</span>
        <span><span className="muted">Croissance</span> {num(f.earnings_growth, " %", 100)}</span>
        <span><span className="muted">Dette</span> {num(f.debt_to_equity, " %")}</span>
        <span><span className="muted">ROE</span> {num(f.roe, " %", 100)}</span>
        <span><span className="muted">Dividende</span> {num(f.dividend_yield_pct, " %")}</span>
      </div>
      <p className="muted small">
        {est.basis === "volatilité"
          ? "Historique insuffisant : estimation fondée sur la seule volatilité du titre."
          : `Mesuré sur ${est.samples} configurations passées comparables (${
              est.basis === "titre" ? "sur ce titre" : "sur l'ensemble de l'univers"}).`}
      </p>
      <NewsBlock news={o.news} />
    </article>
  );
}

/** Rappelle ce que le backtest a démontré, pour que les cartes ne promettent pas davantage. */
function Validation({ bt, wf }: { bt: Backtest | null | undefined; wf: WalkForward | null }) {
  if (bt === undefined) return null;
  const m = bt?.status === "done" ? bt.result?.metrics : undefined;
  const link = <Link to="/backtest">Voir le backtest</Link>;
  if (!m) {
    return (
      <p className="card warn">
        <strong>Score non validé.</strong> Aucun backtest n'a encore vérifié que ce classement fait mieux qu'un
        simple ETF. Tant que ce n'est pas fait, ces cartes décrivent le passé et ne sont pas des recommandations
        d'achat. {link}
      </p>
    );
  }
  const strat = m["Stratégie"].cagr_pct;
  const refs = Object.entries(m).filter(([k]) => k !== "Stratégie");
  const best = Math.max(...refs.map(([, v]) => v.cagr_pct));
  const winners = wf?.status === "done" ? wf.result?.winners ?? [] : null;
  if (strat > best) {
    return (
      <p className="card ok">
        <strong>Score validé par le dernier backtest</strong> ({pct(strat, 2)} par an, contre {pct(best, 2)} pour
        la meilleure référence). Ce résultat reste un peu embelli par le biais du survivant (sociétés disparues absentes). {link}
      </p>
    );
  }
  return (
    <p className="card warn">
      <strong>Ces cartes ne sont pas des recommandations d'achat.</strong> Au dernier backtest, suivre ce
      classement a rapporté {pct(strat, 2)} par an, contre{" "}
      {refs.map(([k, v]) => `${pct(v.cagr_pct, 2)} pour ${k.replace(" (dividendes réinvestis)", "").replace("Univers", "l'univers").replace("ETF", "l'ETF")}`).join(" et ")}.
      {winners && (winners.length
        ? ` La validation walk-forward retient en revanche : ${winners.join(", ")}.`
        : " La validation walk-forward ne retient aucune stratégie non plus.")}{" "}
      {link}
    </p>
  );
}

function PolicyLine({ p, benchmark }: { p: ScanPolicy; benchmark: string }) {
  const skill = p.ranking_skill_pct?.toLocaleString("fr-FR", { maximumFractionDigits: 2 });
  return (
    <p className="muted small">
      Classement :{" "}
      {p.ranking_by_probability
        ? <>par probabilité de faire mieux que l'{benchmark} en {p.ranking_horizon} séances (fiable hors échantillon, gain {skill} %), puis par note</>
        : <>par note (la probabilité de battre l'ETF n'est pas fiable hors échantillon{skill != null && ` : gain ${skill} %`})</>}
      {" · "}Bonus d'actualité :{" "}
      {p.news_bonus
        ? p.news_verdict === "utile" ? "appliqué (IA jugée utile)" : "appliqué en attendant le bilan de l'IA"
        : `coupé (IA ${p.news_verdict})`}
      {" · "}<Link to="/simulation">voir la fiabilité</Link>
    </p>
  );
}

export default function Dashboard() {
  const [data, setData] = useState<Latest | null>(null);
  const [error, setError] = useState("");
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [bt, setBt] = useState<Backtest | null | undefined>(undefined);
  const [wf, setWf] = useState<WalkForward | null>(null);
  const timer = useRef<number | undefined>(undefined);

  const load = useCallback(async () => {
    try {
      const latest = await api.get<Latest>("/scans/latest");
      setData(latest);
      api.get<Alert[]>("/alerts").then((a) => setAlerts(a.filter((x) => !x.read))).catch(() => undefined);
      // Le scan est lancé automatiquement par le serveur : on surveille aussi quand rien ne tourne,
      // pour afficher sa progression dès qu'il démarre.
      const st = latest.current?.status;
      timer.current = window.setTimeout(load, st === "pending" || st === "running" ? 2000 : 30000);
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    load();
    api.get<Backtest | null>("/backtests/latest").then(setBt).catch(() => setBt(null));
    api.get<WalkForward | null>("/backtests/walkforward/latest").then(setWf).catch(() => undefined);
    return () => window.clearTimeout(timer.current);
  }, [load]);

  const cur = data?.current;
  const running = cur?.status === "pending" || cur?.status === "running";
  const result = data?.result;
  const regime = result?.market?.regime;
  const benchmark = result?.market?.benchmark || "ETF de référence";
  const markRead = () => api.post("/alerts/read").then(() => setAlerts([])).catch(() => undefined);

  return (
    <>
      <section className="toolbar">
        <div>
          <h1>Actions</h1>
          <p className="muted">
            {result?.market?.universe || "Actions éligibles au PEA"} · les ETF ont <Link to="/etf">leur propre écran</Link>
            {result?.finished_at && ` · analyse mise à jour chaque jour de bourse, dernière le ${new Date(result.finished_at).toLocaleString("fr-FR")}`}
          </p>
          {result?.market.policy && <PolicyLine p={result.market.policy} benchmark={benchmark} />}
        </div>
        <div className="actions">
          <Tuto topic="opportunite" />
        </div>
      </section>
      {running && (
        <div className="card scan-progress" role="status">
          <header>
            <strong>Analyse du jour en cours</strong>
            <span className="muted small">{scanPercent(cur?.progress)} %</span>
          </header>
          <progress max={100} value={scanPercent(cur?.progress)} />
          <p className="muted small">
            {cur?.progress || "Démarrage…"}
            {result && " · en attendant, les résultats affichés sont ceux de l'analyse précédente."}
          </p>
        </div>
      )}
      <Validation bt={bt} wf={wf} />
      {regime && (
        <p className={`card ${regime.favorable ? "ok" : "warn"}`}>
          <strong>Marché {regime.favorable ? "favorable" : "défavorable"}</strong> : le {regime.index} est{" "}
          {Math.abs(regime.distance_pct).toLocaleString("fr-FR")} % {regime.favorable ? "au-dessus" : "en dessous"} de
          sa moyenne 200 séances.{" "}
          {regime.favorable ? "La tendance de fond soutient les signaux d'achat."
            : "Les signaux d'achat échouent plus souvent dans ce contexte : le risque de chaque titre est relevé d'un cran."}
        </p>
      )}
      {alerts.length > 0 && (
        <div className="card alerts">
          <header><h3>{alerts.length} alerte{alerts.length > 1 ? "s" : ""}</h3>
            <button className="ghost" onClick={markRead}>Marquer comme lues</button></header>
          <ul>{alerts.map((a) => <li key={a.id}><span className="tag">{a.kind}</span> {a.message}</li>)}</ul>
        </div>
      )}
      {error && <p className="error">{error}</p>}
      {cur?.status === "failed" && <p className="error">La dernière analyse a échoué : {cur.error}</p>}
      {!result && !running && <p className="card muted">Aucune analyse pour l'instant : elle est lancée automatiquement chaque jour de bourse à partir de 9 h, tant que l'appli est ouverte.</p>}
      {result && (
        <>
          <div className="grid">
            {result.opportunities.map((o) => <OpportunityCard key={o.id} o={o} benchmark={benchmark} />)}
          </div>
          {result.market?.issues?.length > 0 && (
            <p className="card warn small">
              <strong>{result.market.issues.length} titre{result.market.issues.length > 1 ? "s" : ""} non noté
                {result.market.issues.length > 1 ? "s" : ""}</strong>, à vérifier dans{" "}
              <code>backend/app/data/sbf120.csv</code> ou <code>eurozone.csv</code> (ticker périmé, changement de nom ou retrait de la cote) :{" "}
              {result.market.issues.map((i) => `${i.name} (${i.ticker}) — ${i.reason}`).join(" ; ")}.
            </p>
          )}
          <h2>Classement technique complet</h2>
          <div className="card scroll">
            <table>
              <thead>
                <tr><th>#</th><th>Titre</th><th>Pays</th><th>Secteur</th><th>Cours</th><th>Score</th><th>Risque</th>
                  <th>RSI</th><th>Stoch. %K</th><th>Perf. 3 mois</th><th>Volatilité</th></tr>
              </thead>
              <tbody>
                {result.ranking.map((r) => (
                  <tr key={r.ticker}>
                    <td>{r.rank}</td>
                    <td><Link to={`/titre/${r.ticker}`}>{r.name}</Link> <span className="muted small">{r.ticker}</span></td>
                    <td className="muted small">{r.market ?? "France"}</td>
                    <td className="muted small">{r.sector}</td>
                    <td>{eur(r.price)}</td>
                    <td><strong>{r.score.toFixed(1)}</strong></td>
                    <td><Risk level={r.risk_level} /></td>
                    <td>{r.rsi}</td>
                    <td>{r.stoch_k}</td>
                    <td className={r.perf_3m_pct >= 0 ? "pos" : "neg"}>{pct(r.perf_3m_pct)}</td>
                    <td>{r.volatility_pct} %</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </>
  );
}
