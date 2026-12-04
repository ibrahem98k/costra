from collections import Counter
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal

from apps.finance.amounts import margin_percent
from apps.finance.models import Expense, ExpenseReversal
from apps.inventory.models import Material
from apps.production.models import Batch, BatchLoss
from apps.sales.models import Allocation, Order, Payment, ReturnLine


@dataclass
class Totals:
    gross_sales: int = 0
    discounts: int = 0
    credits: int = 0
    cogs: int = 0
    sold_units: int = 0
    returned_units: int = 0
    order_count: int = 0
    expenses: int = 0
    production_loss: int = 0
    return_loss: int = 0
    cash_received: int = 0
    cash_refunded: int = 0
    components: Counter = field(default_factory=Counter)

    @property
    def revenue(self):
        return self.gross_sales - self.discounts - self.credits

    @property
    def gross_profit(self):
        return self.revenue - self.cogs

    @property
    def operating_profit(self):
        return self.gross_profit - self.expenses - self.production_loss - self.return_loss

    @property
    def units(self):
        return self.sold_units - self.returned_units

    @property
    def gross_margin(self):
        return margin_percent(Decimal(self.gross_profit), Decimal(self.revenue))

    @property
    def operating_margin(self):
        return margin_percent(Decimal(self.operating_profit), Decimal(self.revenue))


def _sales(period):
    return Allocation.objects.filter(
        retired=False, line__retired=False, line__order__status=Order.Status.COMPLETED,
        line__order__completed_date__range=(period.start, period.end),
    ).select_related("line__order", "line__variant__product")


def _returns(period):
    return ReturnLine.objects.filter(
        return_record__business_date__range=(period.start, period.end),
    ).select_related("allocation__line__variant__product", "return_record")


def _add_sale(totals, allocation):
    gross = allocation.quantity * allocation.line.price_minor
    totals.gross_sales += gross
    totals.discounts += gross - allocation.net_minor
    totals.cogs += allocation.cost_minor
    totals.sold_units += allocation.quantity
    totals.components.update(allocation.cost_components)


def _add_return(totals, line):
    totals.credits += line.credit_minor
    totals.cogs -= line.cost_minor
    totals.returned_units += line.quantity
    totals.components.subtract(line.cost_components)
    if line.condition == ReturnLine.Condition.DAMAGED:
        totals.return_loss += line.cost_minor


def _apply_overhead(totals, days):
    totals.expenses = sum(Expense.objects.filter(
        business_date__range=days, posted_at__isnull=False,
    ).values_list("amount_minor", flat=True)) - sum(
        ExpenseReversal.objects.filter(business_date__range=days).values_list("expense__amount_minor", flat=True)
    )
    totals.production_loss = sum(
        BatchLoss.objects.filter(business_date__range=days).values_list("amount_minor", flat=True)
    ) - sum(BatchLoss.objects.filter(reversal_date__range=days).values_list("amount_minor", flat=True))
    for direction, amount in Payment.objects.filter(business_date__range=days).values_list("direction", "amount_minor"):
        if direction == Payment.Direction.PAYMENT:
            totals.cash_received += amount
        else:
            totals.cash_refunded += amount


def period_totals(period):
    totals = Totals()
    days = period.start, period.end
    for allocation in _sales(period):
        _add_sale(totals, allocation)
    for returned in _returns(period):
        _add_return(totals, returned)
    totals.order_count = Order.objects.filter(status=Order.Status.COMPLETED, completed_date__range=days).count()
    _apply_overhead(totals, days)
    return totals


def product_totals(period, *, products=None, category=None, variant=None, compound=False):
    grouped = {}
    sales, returns = _sales(period), _returns(period)
    if products is not None:
        ids = [product.pk for product in products]
        sales = sales.filter(line__variant__product_id__in=ids)
        returns = returns.filter(allocation__line__variant__product_id__in=ids)
        if not (compound or category or variant):
            grouped = {product: Totals() for product in products}
    if category:
        sales = sales.filter(line__variant__product__category=category)
        returns = returns.filter(allocation__line__variant__product__category=category)
    if variant:
        sales = sales.filter(line__variant=variant)
        returns = returns.filter(allocation__line__variant=variant)
    for sale in sales:
        variant = sale.line.variant
        _add_sale(grouped.setdefault(variant if compound else variant.product, Totals()), sale)
    for returned in returns:
        variant = returned.allocation.line.variant
        _add_return(grouped.setdefault(variant if compound else variant.product, Totals()), returned)
    return grouped


def trend(period):
    from apps.reports.periods import Period

    span = (period.end - period.start).days + 1
    step = 1 if span <= 7 else 7 if span <= 56 else (span + 11) // 12
    cursor = period.start
    while cursor <= period.end:
        end = min(period.end, cursor + timedelta(days=step - 1))
        label = cursor.strftime("%d %b") if step == 1 else f"{cursor:%d %b}–{end:%d %b}"
        yield label, period_totals(Period(cursor, end))
        if end == period.end:
            break
        cursor = end + timedelta(days=1)


def inventory_value():
    raw = sum(Material.objects.values_list("value_minor", flat=True))
    finished = sum(Batch.objects.filter(status=Batch.Status.COMPLETED).values_list("stock_value_minor", flat=True))
    return raw, finished


def outstanding_for_sales(period):
    orders = Order.objects.filter(
        status=Order.Status.COMPLETED, completed_date__range=(period.start, period.end),
    )
    balances = dict(orders.values_list("pk", "invoice__total_minor"))
    for order_id, credit in ReturnLine.objects.filter(return_record__order__in=orders).values_list(
        "return_record__order_id", "credit_minor",
    ):
        balances[order_id] -= credit
    for order_id, direction, value in Payment.objects.filter(order__in=orders).values_list(
        "order_id", "direction", "amount_minor",
    ):
        balances[order_id] += value if direction == Payment.Direction.REFUND else -value
    return sum(max(value, 0) for value in balances.values()), sum(max(-value, 0) for value in balances.values())
