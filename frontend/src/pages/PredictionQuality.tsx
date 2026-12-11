import { useEffect, useState } from "react";
import {
  api, type CalibrationReport, type Latest, type NewsEvaluation, pct, type Track,
} from "../api";

const fr = (n: number | null | undefined, digits = 1) =>
  n == null ? "—" : n.toLocaleString("fr-FR", { maximumFractionDigits: digits });

const NEWS_VERDICT: Record<NewsEvaluation["verdict"], [string, string]> = {
  insuffisant: ["", "Pas encore assez d'avis arrivés à terme pour conclure : il en faut au moins 60, dont 15 positifs et 15 négatifs."],
  utile: ["ok", "Les avis de l'IA ont annoncé la performance face à l'ETF mieux que le hasard. Le bonus d'actualité est justifié."],
  trompeur: ["warn", "Les avis de l'IA ont annoncé l'inverse de ce qui s'est produit. Mieux vaut couper le bonus d'actualité."],
  "sans effet démontré": ["warn", "Aucun lien démontré entre l'avis de l'IA et la performance qui a suivi : le bonus d'actualité ajoute du bruit au score."],
};

/** Les trois verdicts en un coup d'œil : le détail est dans les cartes qui suivent. */
function Verdicts({ reports, news, track, benchmark }: {
  reports: Record<string, CalibrationReport> | null;
  news: NewsEvaluation | null;
  track: Track | null;
  benchmark: string;
}) {
  const r = reports?.["40"] ?? (reports ? Object.values(reports)[0] : undefined);
  const s = track?.summary;
  const line = (ok: boolean | null, label: string, text: string) => (
    <li key={label}>
      <span className={`tag ${ok === null ? "" : ok ? "pos" : "neg"}`}>
        {ok === null ? "à mesurer" : ok ? "utile" : "sans valeur"}
      </span>{" "}
      <strong>{label}</strong> — {text}
    </li>
  );
  return (
    <ul className="card verdicts">
      {line(r ? r.skill_pct > 1 : null, "Probabilité de battre l'" + benchmark,
        r ? (r.skill_pct > 1
          ? `mieux que « toujours le taux moyen » de ${r.skill_pct.toLocaleString("fr-FR", { maximumFractionDigits: 2 })} % à ${r.horizon ?? 40} séances.`
          : "aucun modèle ne fait mieux que « toujours le taux moyen » : les probabilités des cartes n'informent pas.")
        : "sera mesurée au prochain scan.")}
      {line(news ? (news.verdict === "utile" ? true : news.verdict === "insuffisant" ? null : false) : null,
        "Avis de l'IA sur l'actualité",
        news ? (news.verdict === "insuffisant"
          ? `${news.samples} avis arrivés à terme sur les 60 nécessaires.`
          : `verdict « ${news.verdict} » sur ${news.samples} avis arrivés à terme.`)
        : "pas encore d'avis enregistré.")}
      {line(s && s.closed > 0 ? (s.avg_outcome_pct ?? 0) > 0 : null, "Recommandations passées",
        s && s.closed > 0
          ? `${s.closed} arrivées à terme sur ${s.total} : ${pct(s.avg_outcome_pct ?? 0, 2)} en moyenne, contre ${pct(s.avg_expected_pct ?? 0, 2)} annoncés.`
          : "aucune arrivée à terme : lance un scan et laisse passer l'horizon.")}
    </ul>
  );
}

function Calibration({ reports, benchmark }: {
  reports: Record<string, CalibrationReport>; benchmark: string;
}) {
  const horizons = Object.keys(reports).sort((a, b) => Number(a) - Number(b));
  const [h, setH] = useState(horizons.includes("40") ? "40" : horizons[0]);
  const r = reports[h];
  if (!r) return null;
  const useful = r.skill_pct > 1;
  return (
    <div className={`card ${useful ? "ok" : "warn"}`}>
      <header className="row">
        <h3>Fiabilité de la probabilité « faire mieux que l'{benchmark} »</h3>
        <label className="small">Horizon{" "}
          <select value={h} onChange={(e) => setH(e.target.value)}>
            {horizons.map((x) => <option key={x} value={x}>{x} séances</option>)}
          </select>
        </label>
      </header>
      <p className="small">
        Testée hors échantillon sur {r.test_years.join(", ")} ({r.samples.toLocaleString("fr-FR")} cas) : chaque année
        est prédite avec ce que l'on savait avant elle. Les titres ont battu l'ETF dans {fr(r.base_rate_pct)} % des cas.{" "}
        <strong>
          {useful
            ? `Le modèle améliore la prédiction de ${fr(r.skill_pct, 2)} % par rapport à « toujours le taux moyen ».`
            : `Aucun modèle ne fait mieux que « toujours le taux moyen » (${fr(r.skill_pct, 2)} %) : les probabilités affichées sur les cartes n'apportent pas d'information.`}
        </strong>
      </p>
      {r.skill_by_model_pct && (
        <p className="small">
          Modèle retenu : <strong>{r.model_label ?? "tranches de score"}</strong>
          {" "}({Object.entries(r.skill_by_model_pct).map(([k, v]) =>
            `${k === "logit" ? "multi-facteurs" : "tranches de score"} ${fr(v, 2)} %`).join(" · ")}).
        </p>
      )}
      {r.factors && r.factors.length > 0 && (
        <table>
          <thead><tr><th>Facteur (modèle multi-facteurs)</th><th title="Écart de probabilité entre le titre le mieux et le moins bien classé du jour sur ce facteur, à autres facteurs égaux">Effet</th></tr></thead>
          <tbody>
            {r.factors.map((f) => (
              <tr key={f.factor}><td>{f.label}</td>
                <td className={f.effect_pct >= 0 ? "pos" : "neg"}>{f.effect_pct > 0 ? "+" : ""}{fr(f.effect_pct)} pts</td></tr>
            ))}
          </tbody>
        </table>
      )}
      {r.table.length > 0 && (
        <table>
          <thead><tr><th>Probabilité annoncée</th><th>Moyenne annoncée</th><th>Réalisé</th><th>Cas</th></tr></thead>
          <tbody>
            {r.table.map((row) => (
              <tr key={row.from_pct}>
                <td>{row.from_pct} à {Math.min(row.to_pct, 100)} %</td>
                <td>{fr(row.predicted_pct)} %</td>
                <td className={Math.abs(row.realized_pct - row.predicted_pct) <= 3 ? "pos" : "neg"}>{fr(row.realized_pct)} %</td>
                <td>{row.samples.toLocaleString("fr-FR")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <p className="muted small">
        Une probabilité bien calibrée se réalise aussi souvent qu'annoncé : 60 % annoncés, environ 6 fois sur 10.
        Biais du survivant réduit : à chaque date, seuls les titres déjà parmi les 200 plus échangés ce jour-là sont étudiés. Les sociétés disparues depuis restent absentes (pas de cours gratuits).
      </p>
    </div>
  );
}

function News({ ev, benchmark }: { ev: NewsEvaluation; benchmark: string }) {
  const [cls, text] = NEWS_VERDICT[ev.verdict];
  return (
    <div className={`card ${cls}`}>
      <h3>L'avis de l'IA sur l'actualité est-il utile ?</h3>
      <p className="small">
        Chaque avis est confronté à ce que le titre a fait face à l'{benchmark} pendant les {ev.horizon} séances
        suivantes (un avis par titre toutes les 4 semaines). {ev.samples} avis arrivés à terme, {ev.pending} en attente.
      </p>
      <p className="small"><strong>{text}</strong></p>
      <table>
        <thead><tr><th>Avis de l'IA</th><th>Avis</th><th>Écart moyen</th><th>A battu la référence</th></tr></thead>
        <tbody>
          {(["positif", "neutre", "négatif"] as const).map((k) => {
            const g = ev.groups[k];
            return (
              <tr key={k}>
                <td>{k}</td><td>{g.samples}</td>
                <td className={(g.mean_excess_pct ?? 0) >= 0 ? "pos" : "neg"}>{g.mean_excess_pct == null ? "—" : pct(g.mean_excess_pct, 2)}</td>
                <td>{g.beat_rate_pct == null ? "—" : `${fr(g.beat_rate_pct)} %`}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {ev.correlation != null && (
        <p className="muted small">Corrélation de rang entre avis et écart : {fr(ev.correlation, 3)} (t = {fr(ev.t_stat, 2)} ; significatif au-delà de 2).</p>
      )}
    </div>
  );
}

export default function PredictionQuality() {
  const [reports, setReports] = useState<Record<string, CalibrationReport> | null>(null);
  const [news, setNews] = useState<NewsEvaluation | null>(null);
  const [track, setTrack] = useState<Track | null>(null);
  const [benchmark, setBenchmark] = useState("ETF de référence");
  useEffect(() => {
    api.get<Latest>("/scans/latest").then((l) => {
      setReports(l.result?.market?.calibration ?? null);
      if (l.result?.market?.benchmark) setBenchmark(l.result.market.benchmark);
    }).catch(() => undefined);
    api.get<NewsEvaluation>("/opportunities/news-evaluation").then(setNews).catch(() => undefined);
    api.get<Track>("/opportunities/track").then(setTrack).catch(() => undefined);
  }, []);
  return (
    <>
      <h2>Fiabilité des prédictions</h2>
      <Verdicts reports={reports} news={news} track={track} benchmark={benchmark} />
      {reports && Object.keys(reports).length > 0
        ? <Calibration reports={reports} benchmark={benchmark} />
        : <p className="card muted">La fiabilité des probabilités sera mesurée au prochain scan.</p>}
      {news && <News ev={news} benchmark={benchmark} />}
    </>
  );
}
