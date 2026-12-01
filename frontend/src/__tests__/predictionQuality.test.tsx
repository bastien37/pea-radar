import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import PredictionQuality from "../pages/PredictionQuality";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const report = { horizon: 40, test_years: [2024, 2025], samples: 5000, base_rate_pct: 48, brier: 0.25,
  brier_naive: 0.249, skill_pct: -0.4, table: [{ from_pct: 45, to_pct: 50, predicted_pct: 47.5, realized_pct: 48.1, samples: 900 }] };
const news = { horizon: 20, samples: 12, pending: 30, correlation: 0.1, t_stat: 0.3, verdict: "insuffisant",
  groups: { positif: { samples: 6, mean_excess_pct: 0.5, beat_rate_pct: 50 }, neutre: { samples: 3, mean_excess_pct: 0, beat_rate_pct: 33 },
            "négatif": { samples: 3, mean_excess_pct: -1, beat_rate_pct: 33 } } };

describe("PredictionQuality", () => {
  it("dit franchement quand la probabilité n'apporte rien et quand l'IA manque de recul", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => new Response(JSON.stringify(
      url.endsWith("/scans/latest") ? { current: null, result: { market: { calibration: { "40": report } } } } : news,
    ), { status: 200 })));
    render(<PredictionQuality />);
    expect(await screen.findByText(/Aucun modèle ne fait mieux que « toujours le taux moyen »/)).toBeTruthy();
    expect(await screen.findByText(/Pas encore assez d'avis/)).toBeTruthy();
    expect(screen.getByText(/12 avis arrivés à terme, 30 en attente/)).toBeTruthy();
  });
});
