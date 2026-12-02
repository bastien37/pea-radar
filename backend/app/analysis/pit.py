"""Univers « daté » : limiter le biais du survivant sans données payantes.

L'univers est la liste d'aujourd'hui : des sociétés qui ont réussi. Pour tester le passé, on ne
garde à chaque date que celles qui étaient déjà parmi les plus échangées à ce moment-là
(capitaux échangés moyens sur 3 mois, connus la veille). Une petite valeur devenue grande depuis
n'est donc retenue qu'à partir du moment où sa taille le justifiait.

shortcut: les sociétés disparues (rachetées, en faillite) restent absentes, faute de cours gratuits ;
passer à une base avec titres radiés si un jour le budget le permet.
"""

import pandas as pd

TOP_N = 200  # environ la moitié de l'univers actuel (~390 titres)
WINDOW = 63  # 3 mois de séances


def liquid_mask(histories: dict[str, pd.DataFrame], top_n: int = TOP_N) -> pd.DataFrame:
    """Tableau date × titre : vrai si le titre était parmi les `top_n` plus échangés ce jour-là."""
    value = pd.DataFrame({t: df["Close"] * df["Volume"] for t, df in histories.items()
                          if "Volume" in df}).sort_index()
    if value.empty:
        return value.astype(bool)
    avg = value.rolling(WINDOW, min_periods=20).mean().shift(1)  # connu la veille
    return avg.rank(axis=1, ascending=False, method="first") <= top_n
