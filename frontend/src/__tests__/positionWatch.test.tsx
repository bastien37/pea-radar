import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import PositionWatch from "../PositionWatch";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

it("prévient d'un stop franchi en séance, sans rien vendre, et peut être masqué", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({
    market_open: true, checked_at: "11:05", positions: [
      { ticker: "AIR.PA", price: 150, stop_loss: 155, target_price: 190, below_stop: true, above_target: false },
      { ticker: "BNP.PA", price: 60, stop_loss: 50, target_price: 70, below_stop: false, above_target: false },
    ],
  }), { status: 200 })));
  render(<MemoryRouter><PositionWatch /></MemoryRouter>);
  expect(await screen.findByText(/est passé sous son stop/)).toBeTruthy();
  expect(screen.queryByText("BNP.PA")).toBeNull();
  expect(document.title).toBe("(1) PEA Radar");
  fireEvent.click(screen.getByRole("button", { name: "Masquer" }));
  expect(screen.queryByRole("alert")).toBeNull();
});
