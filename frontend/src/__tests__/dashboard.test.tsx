import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import Dashboard from "../pages/Dashboard";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

describe("Dashboard", () => {
  it("affiche la progression du scan en cours, sans bouton pour en lancer un", async () => {
    const current = { id: 3, status: "running", progress: "Analyse des actualités (11/20) : Total", error: null };
    vi.stubGlobal("fetch", vi.fn(async (url: string) => new Response(JSON.stringify(
      url.endsWith("/scans/latest") ? { current, result: null } : url.endsWith("/alerts") ? [] : null,
    ), { status: 200 })));
    render(<MemoryRouter><Dashboard /></MemoryRouter>);
    expect(await screen.findByText("Analyse du jour en cours")).toBeTruthy();
    expect(screen.getByText("75 %")).toBeTruthy();
    expect(screen.getByRole("progressbar")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /scan|analyse/i })).toBeNull();
  });
});
