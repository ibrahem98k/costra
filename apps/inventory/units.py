from decimal import Decimal

UNITS = {
    "piece": ("piece", Decimal("1")),
    "g": ("mass", Decimal("1")),
    "kg": ("mass", Decimal("1000")),
    "cm": ("length", Decimal("0.01")),
    "m": ("length", Decimal("1")),
    "ml": ("volume", Decimal("1")),
    "L": ("volume", Decimal("1000")),
}
BASE_UNITS = ("piece", "g", "m", "ml")


def to_base(quantity: Decimal, unit: str, base_unit: str) -> Decimal:
    if unit not in UNITS or base_unit not in BASE_UNITS:
        raise ValueError("Select a supported input and base unit.")
    dimension, factor = UNITS[unit]
    base_dimension, _ = UNITS[base_unit]
    if dimension != base_dimension:
        raise ValueError("Input unit is incompatible with the base unit.")
    if not quantity.is_finite() or quantity <= 0:
        raise ValueError("Quantity must be finite and positive.")
    if base_unit == "piece" and quantity != quantity.to_integral_value():
        raise ValueError("Piece quantities must be whole.")
    return quantity * factor
