import { describe, expect, it } from "vitest";
import { scanPercent } from "../scanProgress";

describe("scanPercent", () => {
  it("suit les étapes annoncées par le serveur", () => {
    expect(scanPercent(undefined)).toBe(0);
    expect(scanPercent("Chargement des cours (120 titres)")).toBe(5);
    expect(scanPercent("Calcul des indicateurs et des scores")).toBe(25);
    expect(scanPercent("Calibration des probabilités")).toBe(38);
    expect(scanPercent("Données fondamentales de la présélection")).toBe(45);
    expect(scanPercent("Analyse des actualités (1/20) : Airbus")).toBe(50);
    expect(scanPercent("Analyse des actualités (11/20) : Total")).toBe(75);
    expect(scanPercent("Analyse des actualités (20/20) : Vinci")).toBe(98);
  });
});
