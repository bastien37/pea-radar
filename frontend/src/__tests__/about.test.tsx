import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { About } from "../pages/Stock";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const base = { industry: "Aerospace", hq_country: "France", employees: 150000, website: null };

describe("Présentation de la société", () => {
  it("reste en anglais et ne traduit qu'au clic", async () => {
    const fetch = vi.fn(async (_url: string, init?: RequestInit) => new Response(JSON.stringify(
      init?.method === "POST"
        ? { ...base, summary: "Airbus conçoit des avions.", translated: true, translated_by: "MyMemory" }
        : { ...base, summary: "Airbus designs aircraft.", translated: false, translated_by: null },
    ), { status: 200 }));
    vi.stubGlobal("fetch", fetch);
    render(<About ticker="AIR.PA" />);
    expect(await screen.findByText("Airbus designs aircraft.")).toBeTruthy();
    expect(fetch).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "Traduire en français" }));
    expect(await screen.findByText("Airbus conçoit des avions.")).toBeTruthy();
    expect(screen.getByText(/traduit par MyMemory/)).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });
});
