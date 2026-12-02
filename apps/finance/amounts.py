from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP

CENT = Decimal("0.01")
HUNDRED = Decimal("100")


def money(amount: Decimal) -> Decimal:
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def margin_percent(profit: Decimal, revenue: Decimal) -> Decimal | None:
    return money(HUNDRED * profit / revenue) if revenue > 0 else None


def suggested_price(unit_cost: Decimal, margin: Decimal) -> Decimal:
    if unit_cost <= 0 or not 0 <= margin < HUNDRED:
        raise ValueError("Enter a positive cost and a margin from 0 to under 100%.")
    price = unit_cost / (1 - margin / HUNDRED)
    return price.to_integral_value(rounding=ROUND_CEILING)


def issue_value(
    available_value: Decimal, available_quantity: Decimal, quantity: Decimal
) -> Decimal:
    if available_value < 0 or not 0 < quantity <= available_quantity:
        raise ValueError("Issue quantity must be positive and within available stock.")
    if quantity == available_quantity:
        return available_value
    return money(available_value * quantity / available_quantity)
