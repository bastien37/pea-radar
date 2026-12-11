"""Univers d'investissement : actions de la zone euro éligibles au PEA, et ETF de référence.

sbf120.csv : SBF 120 (France). eurozone.csv : DAX, MDAX, AEX, AMX, BEL 20, FTSE MIB, IBEX 35,
PSI, ATX, ISEQ 20 et OMX Helsinki 25, limités aux sociétés immatriculées dans la zone euro.

Les fichiers de data/ sont modifiables : la composition de l'indice évolue, et
l'éligibilité PEA (colonne `pea`) doit être vérifiée auprès de son courtier.
Les foncières exonérées d'impôt sur les sociétés (SIIC, SIR belges, SOCIMI, FBI, REIT
irlandaises) sont marquées non éligibles.
"""

import csv
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.config import get_settings

_DATA = Path(__file__).parent / "data"
# Symboles acceptés par l'API (ex. AIR.PA, NDA-FI.HE) ; tout symbole est aussi vérifié dans l'univers.
TICKER_PATTERN = r"^[A-Z0-9][A-Z0-9-]{0,8}\.[A-Z]{2}$"
# Référence : le marché qu'on achèterait à la place des titres notés. Elle suit l'univers, sinon
# on comparerait des actions parisiennes à un indice européen. Indice pour le filtre de tendance,
# ETF capitalisant éligible PEA pour mesurer si un titre fait mieux que le marché. Lue à l'import :
# changer UNIVERSE_PARIS_ONLY demande un redémarrage, comme pour l'univers.
_PARIS = ("^FCHI", "CAC 40", "CAC.PA", "ETF CAC 40")
_ZONE_EURO = ("^STOXX50E", "Euro Stoxx 50", "MSE.PA", "ETF Euro Stoxx 50")
INDEX_TICKER, INDEX_LABEL, BENCHMARK_ETF, BENCHMARK_LABEL = (
    _PARIS if get_settings().universe_paris_only else _ZONE_EURO)


@dataclass(frozen=True)
class Stock:
    ticker: str
    name: str
    sector: str
    pea: bool = True
    is_etf: bool = False
    market: str = "France"


def _read(name: str) -> list[dict]:
    with (_DATA / name).open(encoding="utf-8", newline="") as f:
        return [{k: v.strip() for k, v in row.items()} for row in csv.DictReader(f)]


@lru_cache
def load_universe() -> dict[str, Stock]:
    """Actions notées par le scan."""
    # Tests uniquement : un échantillon des valeurs hors France garde la suite rapide.
    limit = int(os.environ.get("PEA_UNIVERSE_LIMIT", "0"))
    rows = []
    for name in ("sbf120.csv", "eurozone.csv"):
        part = [Stock(r["ticker"], r["name"], r["sector"], r["pea"] == "1",
                      market=r.get("market") or "France") for r in _read(name)]
        if limit and name == "eurozone.csv":
            part = part[:: max(len(part) // limit, 1)][:limit]
        rows += part
    stocks = {s.ticker: s for s in rows if s.pea}
    if get_settings().universe_paris_only:
        stocks = {t: s for t, s in stocks.items() if t.endswith(".PA")}
    return stocks


@lru_cache
def load_etfs() -> dict[str, Stock]:
    """ETF éligibles PEA : points de comparaison, achetables en simulation, non notés."""
    return {r["ticker"]: Stock(r["ticker"], r["name"], f"ETF {r['index']}", is_etf=True)
            for r in _read("etfs.csv")}


@lru_cache
def load_indices() -> dict[str, Stock]:
    """Indices : historique long pour éprouver un plan sur des crises, non achetables."""
    return {r["ticker"]: Stock(r["ticker"], r["name"], f"Indice {r['note']}", pea=False)
            for r in _read("indices.csv")}


@lru_cache
def load_tradable() -> dict[str, Stock]:
    return {**load_universe(), **load_etfs()}
