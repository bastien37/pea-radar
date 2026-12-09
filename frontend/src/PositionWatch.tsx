import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "./api";

interface Watched {
  ticker: string; price: number; stop_loss: number | null; target_price: number | null;
  below_stop: boolean; above_target: boolean;
}
interface Watch { market_open: boolean; checked_at?: string; positions: Watched[] }

const EVERY_MS = 5 * 60_000;

/** Pendant la séance, et seulement fenêtre ouverte : prévient si une position passe sous son stop
 *  ou atteint son objectif. Aucune analyse, aucun ordre. */
export default function PositionWatch() {
  const [w, setW] = useState<Watch | null>(null);
  const [hidden, setHidden] = useState("");
  useEffect(() => {
    const check = () => api.get<Watch>("/portfolio/watch").then(setW).catch(() => undefined);
    check();
    const id = window.setInterval(check, EVERY_MS);
    return () => window.clearInterval(id);
  }, []);
  const hits = (w?.positions ?? []).filter((p) => p.below_stop || p.above_target);
  const key = hits.map((p) => `${p.ticker}:${p.below_stop}`).join(",");
  useEffect(() => {
    document.title = hits.length ? `(${hits.length}) PEA Radar` : "PEA Radar";
  }, [hits.length]);
  if (!hits.length || key === hidden) return null;
  const fmt = (v: number) => v.toLocaleString("fr-FR", { maximumFractionDigits: 2 });
  return (
    <div className="watch-banner" role="alert">
      <div>
        <strong>Surveillance en séance ({w?.checked_at}, cours différés d'environ 15 min)</strong>
        <ul>
          {hits.map((p) => (
            <li key={p.ticker}>
              <Link to={`/titre/${p.ticker}`}>{p.ticker}</Link>{" "}
              {p.below_stop
                ? `est passé sous son stop (${fmt(p.price)} € pour un stop à ${fmt(p.stop_loss ?? 0)} €)`
                : `a atteint son objectif (${fmt(p.price)} € pour ${fmt(p.target_price ?? 0)} €)`}
            </li>
          ))}
        </ul>
        <span className="muted small">À vous de décider : rien n'est vendu automatiquement. <Link to="/simulation">Voir le portefeuille</Link></span>
      </div>
      <button className="ghost" onClick={() => setHidden(key)} aria-label="Masquer">×</button>
    </div>
  );
}
