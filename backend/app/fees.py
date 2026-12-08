"""Frais de courtage : pourcentage (unique ou par paliers), minimum par ordre et forfait fixe."""

from dataclasses import dataclass

from app.config import get_settings


@dataclass(frozen=True)
class FeeModel:
    rate: float = 0.005  # part du montant de l'ordre
    minimum: float = 0.0  # plancher par ordre, en euros
    fixed: float = 0.0  # forfait par ordre, en euros
    # Paliers (montant maximal de l'ordre, taux) : le taux du palier s'applique à tout l'ordre,
    # au-delà du dernier palier c'est `rate` (ex. Invest Store Intégral).
    tiers: tuple[tuple[float, float], ...] = ()

    def rate_for(self, amount: float) -> float:
        return next((r for limit, r in self.tiers if amount <= limit), self.rate)

    def fee(self, amount: float) -> float:
        if amount <= 0:
            return 0.0
        return min(amount, max(self.minimum, self.fixed + self.rate_for(amount) * amount))

    def label(self) -> str:
        parts = []
        if self.tiers:
            steps = [f"{r * 100:g} % jusqu'à {limit:g} €" for limit, r in self.tiers]
            parts.append((", ".join(steps) + f", {self.rate * 100:g} % au-delà").replace(".", ","))
        elif self.rate:
            parts.append(f"{self.rate * 100:g} %".replace(".", ","))
        if self.fixed:
            parts.append(f"{self.fixed:g} € fixes".replace(".", ","))
        text = " + ".join(parts) or "aucuns frais"
        return f"{text} (minimum {self.minimum:g} €)".replace(".", ",") if self.minimum else text


def parse_tiers(text: str) -> tuple[tuple[float, float], ...]:
    """« 500:0.0048,1000:0.0018 » → ((500, 0.0048), (1000, 0.0018)), triés par montant."""
    pairs = [part.split(":") for part in text.replace(" ", "").split(",") if part]
    return tuple(sorted((float(limit), float(rate)) for limit, rate in pairs))


def default_fees() -> FeeModel:
    s = get_settings()
    return FeeModel(s.order_fee_rate, s.order_fee_min, s.order_fee_fixed, parse_tiers(s.order_fee_tiers))
