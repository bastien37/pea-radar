import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  Bar, BarChart, CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer,
  Tooltip, XAxis, YAxis,
} from "recharts";
import { api, type SeriesPoint } from "../api";

const AXIS = { stroke: "#9897aa", fontSize: 11 };
const TIP = { contentStyle: { background: "#1e1e2a", border: "1px solid #2e2d3d" } };

function Panel({ title, children }: { title: string; children: React.ReactElement }) {
  return (
    <div className="card">
      <h3>{title}</h3>
      <ResponsiveContainer width="100%" height={220}>{children}</ResponsiveContainer>
    </div>
  );
}

interface Profile {
  summary: string | null; translated: boolean; translated_by: string | null; industry: string | null;
  hq_country: string | null; employees: number | null; website: string | null;
}

export function About({ ticker }: { ticker: string }) {
  const [p, setP] = useState<Profile | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    setP(null); setFailed(false); setError("");
    api.get<Profile>(`/stocks/${encodeURIComponent(ticker)}/profile`).then(setP).catch(() => setFailed(true));
  }, [ticker]);
  const translate = () => {
    setBusy(true); setError("");
    api.post<Profile>(`/stocks/${encodeURIComponent(ticker)}/profile/translate`)
      .then(setP).catch((e: Error) => setError(e.message)).finally(() => setBusy(false));
  };
  if (failed) return null;
  if (!p) return <p className="card muted small">Chargement de la présentation de la société…</p>;
  const facts = [p.industry, p.hq_country,
    p.employees ? `${p.employees.toLocaleString("fr-FR")} salariés` : null].filter(Boolean).join(" · ");
  return (
    <div className="card">
      <h3>Ce que fait la société</h3>
      <p>{p.summary ?? "Présentation non disponible chez Yahoo Finance."}</p>
      {p.summary && !p.translated && (
        <p>
          <button onClick={translate} disabled={busy}>{busy ? "Traduction…" : "Traduire en français"}</button>
          {error && <span className="error small"> {error}</span>}
        </p>
      )}
      {(facts || p.website) && (
        <p className="muted small">
          {facts}{facts && p.website && " · "}
          {p.website && <a href={p.website} target="_blank" rel="noopener noreferrer">site officiel</a>}
        </p>
      )}
      <p className="muted small">Source : Yahoo Finance{p.translated && `, traduit par ${p.translated_by ?? "l'IA"}`}.</p>
    </div>
  );
}

export default function Stock() {
  const { ticker = "" } = useParams();
  const [data, setData] = useState<{ name: string; series: SeriesPoint[] } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.get<{ name: string; series: SeriesPoint[] }>(`/stocks/${encodeURIComponent(ticker)}?days=250`)
      .then(setData).catch((e: Error) => setError(e.message));
  }, [ticker]);

  if (error) return <p className="error">{error}</p>;
  if (!data) return <p className="muted">Chargement…</p>;
  const s = data.series;
  const x = <XAxis dataKey="date" {...AXIS} minTickGap={50} />;
  const grid = <CartesianGrid stroke="#28273a" vertical={false} />;

  return (
    <>
      <p><Link to="/">← Actions</Link> · <Link to="/etf">ETF</Link></p>
      <h1>{data.name} <span className="muted small">{ticker}</span></h1>
      <About ticker={ticker} />
      <Panel title="Cours et moyennes mobiles (20, 50, 200 séances)">
        <LineChart data={s}>
          {grid}{x}<YAxis {...AXIS} domain={["auto", "auto"]} width={50} /><Tooltip {...TIP} />
          <Line dataKey="close" name="Cours" stroke="#ededf3" dot={false} strokeWidth={2} />
          <Line dataKey="sma20" name="MM20" stroke="#9cb4e8" dot={false} />
          <Line dataKey="sma50" name="MM50" stroke="#f5a524" dot={false} />
          <Line dataKey="sma200" name="MM200" stroke="#c3a6f5" dot={false} />
        </LineChart>
      </Panel>
      <Panel title="Score composite (0–100)">
        <LineChart data={s}>
          {grid}{x}<YAxis {...AXIS} domain={[0, 100]} width={50} /><Tooltip {...TIP} />
          <Line dataKey="score" name="Score" stroke="#3ecf8e" dot={false} strokeWidth={2} />
        </LineChart>
      </Panel>
      <Panel title="Stochastique lent (14, 3, 3)">
        <LineChart data={s}>
          {grid}{x}<YAxis {...AXIS} domain={[0, 100]} width={50} /><Tooltip {...TIP} />
          <ReferenceLine y={80} stroke="#f0616d" strokeDasharray="4 4" />
          <ReferenceLine y={20} stroke="#3ecf8e" strokeDasharray="4 4" />
          <Line dataKey="stoch_k" name="%K" stroke="#9cb4e8" dot={false} />
          <Line dataKey="stoch_d" name="%D" stroke="#f5a524" dot={false} />
        </LineChart>
      </Panel>
      <Panel title="RSI (14)">
        <LineChart data={s}>
          {grid}{x}<YAxis {...AXIS} domain={[0, 100]} width={50} /><Tooltip {...TIP} />
          <ReferenceLine y={70} stroke="#f0616d" strokeDasharray="4 4" />
          <ReferenceLine y={30} stroke="#3ecf8e" strokeDasharray="4 4" />
          <Line dataKey="rsi" name="RSI" stroke="#c3a6f5" dot={false} />
        </LineChart>
      </Panel>
      <Panel title="Histogramme MACD (12, 26, 9)">
        <BarChart data={s}>
          {grid}{x}<YAxis {...AXIS} width={50} /><Tooltip {...TIP} />
          <ReferenceLine y={0} stroke="#9897aa" />
          <Bar dataKey="macd_hist" name="MACD − signal" fill="#9cb4e8" />
        </BarChart>
      </Panel>
    </>
  );
}
