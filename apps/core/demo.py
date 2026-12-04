from datetime import date
from decimal import Decimal
from pathlib import Path
from random import Random
from uuid import NAMESPACE_URL, uuid5

from django.core.exceptions import ValidationError
from django.conf import settings
from django.core.files import File
from django.db import connection, transaction

from apps.catalog.models import Category, Product, Variant
from apps.core.models import Activity, BusinessProfile, Notice
from apps.finance.models import Expense, ExpenseCategory, ExpenseReversal, ProfitTarget
from apps.finance.services import post_expense
from apps.inventory.models import LowStockAlert, Material, Purchase, PurchaseLine, RawMovement, Supplier
from apps.inventory.services import MICRO, post_purchase, sync_material_alert, sync_variant_alert
from apps.production.models import Batch, BatchLoss, BatchMaterial, FinishedMovement, RecipeLine
from apps.production.services import complete_batch
from apps.reports.periods import business_today
from apps.sales.models import Allocation, CreditNote, Customer, Invoice, Order, OrderLine, Payment, Return, ReturnLine
from apps.sales.services import cancel_order, complete_order, confirm_order
from apps.sales.settlement import order_balance, post_payment, post_return

DEMO_KEY = "demo-dataset-v1"
CATEGORIES = ("Hoodies", "T-shirts", "Sweatshirts", "Zip hoodies", "Workwear")
PRODUCTS = (
    ("Oversized Hoodie", 25_000), ("Campus Hoodie", 27_000), ("Studio Hoodie", 26_000),
    ("Classic Cotton T-shirt", 15_000), ("Heavyweight Tee", 18_000), ("Contrast Tee", 16_000),
    ("Crewneck", 22_000), ("Everyday Sweatshirt", 23_000), ("Drop Shoulder Crew", 24_000),
    ("Full-Zip Hoodie", 30_000), ("Track Zip", 32_000), ("Cropped Zip", 28_000),
    ("Work Polo", 19_000), ("Shop Apron", 17_000), ("Team Jersey", 20_000),
)
IMAGES = (
    "oversized-hoodie", "campus-hoodie", "studio-hoodie",
    "classic-tee", "heavyweight-tee", "contrast-tee",
    "crewneck", "everyday-sweatshirt", "drop-shoulder-crew",
    "full-zip", "track-zip", "cropped-zip",
    "work-polo", "shop-apron", "team-jersey",
)
RESET_MODELS = (
    FinishedMovement, RawMovement, LowStockAlert, CreditNote, Invoice, ReturnLine, Return, Payment,
    Allocation, OrderLine, Order, Customer, BatchLoss, BatchMaterial, Batch, RecipeLine, PurchaseLine,
    Purchase, Material, Supplier, Variant, Product, Category, ExpenseReversal, Expense, ExpenseCategory,
    ProfitTarget, Activity, Notice,
)


def _key(label):
    return uuid5(NAMESPACE_URL, f"https://costra.invalid/demo/{label}")


def _months(reference):
    last = reference.year * 12 + reference.month - 1
    return [date(year, month + 1, 1) for year, month in (divmod(last - delta, 12) for delta in range(11, -1, -1))]


def assign_demo_picture(product, image):
    filename = f"{image}.png"
    asset = Path(settings.BASE_DIR) / "demo_assets" / filename
    name = f"products/demo/photos/{filename}"
    if not product.image.storage.exists(name):
        with asset.open("rb") as source:
            name = product.image.storage.save(name, File(source))
    product.image = name
    product.save(update_fields=["image", "updated_at"])


def _catalog():
    categories = [Category.objects.create(name=name) for name in CATEGORIES]
    variants = []
    for index, ((name, price), image) in enumerate(zip(PRODUCTS, IMAGES, strict=True), 1):
        category = categories[(index - 1) // 3]
        sku = f"DEMO-{index:02d}"
        product = Product.objects.create(
            category=category, name=name, sku=sku, garment_type=category.name, default_price_minor=price * 100,
            description="Fictional showroom catalog item for the COSTRA demonstration.",
        )
        assign_demo_picture(product, image)
        for color, code in (("Black", "BK"), ("Natural", "NT")):
            for size in ("M", "L"):
                variants.append(Variant.objects.create(
                    product=product, sku=f"{sku}-{code}-{size}", color=color, size=size, stock_threshold=8,
                ))
    return variants


def _materials(variants):
    garments = {
        variant: Material.objects.create(
            name=f"Blank {variant.product.name} {variant.color} {variant.size}",
            sku=f"RAW-{variant.sku}", category="Raw garments", base_unit="piece", garment_variant=variant,
            reorder_microunits=20 * int(MICRO),
        )
        for variant in variants
    }
    names = (
        "Transfer film", "White transfer ink", "Black transfer ink", "Cyan transfer ink",
        "Yellow transfer ink", "Magenta transfer ink", "Adhesive powder", "Screen emulsion",
        "Hoodie polybag", "T-shirt polybag", "Size label", "Parcel mailer", "Packing insert",
        "Care card", "Hang tag",
    )
    supplies = []
    for index, name in enumerate(names):
        supplies.append(Material.objects.create(
            name=name, sku=f"SUP-{index + 1:02d}", base_unit="g" if index < 8 else "piece",
            category="Print supplies" if index < 8 else "Packaging",
            cost_component="printing" if index < 8 else "packaging",
            reorder_microunits=(200 if index == 14 else 20) * int(MICRO),
        ))
    return garments, supplies


def _receipts(month, index, all_materials, suppliers):
    groups = 4 if index % 3 == 0 else 3
    for group in range(groups):
        purchase = Purchase.objects.create(
            reference=f"DEMO-PO-{index + 1:02d}-{group + 1}", supplier=suppliers[(index + group) % len(suppliers)],
            business_date=month, notes="Fictional demonstration receipt.",
        )
        for material in all_materials[group::groups]:
            if material.sku == "SUP-15":
                quantity, price = 2, 120
            elif material.garment_variant_id:
                quantity, price = 135, 6500 + 85 * index
            elif material.base_unit == "g":
                quantity, price = 1000, 35 + index
            else:
                quantity, price = 500, 150 + index * 2
            PurchaseLine.objects.create(
                purchase=purchase, material=material, input_quantity=Decimal(quantity),
                input_unit=material.base_unit, price_per_input_unit=Decimal(price),
            )
        post_purchase(purchase.pk, actor=None)


def _batches(month, index, variants, garments, supplies):
    batches = []
    count = 5 if index in (0, 6) else 4
    month_variants = [variants[(index * 3 + offset) % 20] for offset in range(count)]
    month_variants[-1] = month_variants[0]
    for offset, variant in enumerate(month_variants):
        produced = 32 + offset * 3
        defects = produced if index in (3, 9) and offset == 1 else (offset % 3)
        batch = Batch.objects.create(
            code=f"DEMO-B-{index + 1:02d}-{offset + 1}", variant=variant, business_date=month,
            planned_units=produced, produced_units=produced, defective_units=defects,
            sellable_units=produced - defects, labor_minor=(120_000 + offset * 5000) * 100,
        )
        for material, per_unit in ((garments[variant], 1), (supplies[1], 2), (supplies[8], 1)):
            BatchMaterial.objects.create(
                batch=batch, material=material, used_microunits=produced * per_unit * int(MICRO),
            )
        batches.append(complete_batch(batch.pk, actor=None))
    return batches


def _cash(order, month, amount, label, direction="payment"):
    return post_payment(order.pk, actor=None, business_date=month, amount_minor=amount, direction=direction,
                        method="Cash", reference="Fictional demo transaction", posting_key=_key(label))


def _orders(month, index, batches, customers, random):
    for offset in range(25):
        number = f"DEMO-SO-{index + 1:02d}-{offset + 1:02d}"
        remaining = [b for b in Batch.objects.filter(pk__in=[row.pk for row in batches]).order_by("pk") if b.on_hand > b.reserved]
        batch = remaining[offset % len(remaining)]
        order = Order.objects.create(number=number, customer=random.choice(customers), business_date=month)
        quantity = min(random.randint(1, 3), batch.on_hand - batch.reserved)
        extra = next((other for other in remaining if other.pk != batch.pk and other.variant_id == batch.variant_id), None)
        split = offset == 0 and extra is not None
        if split:
            quantity = 2
        discount = 100_000 if offset % 5 == 0 else 0
        line = OrderLine.objects.create(
            order=order, variant=batch.variant, quantity=quantity,
            price_minor=batch.variant.product.default_price_minor, discount_minor=discount,
        )
        allocation = Allocation.objects.create(line=line, batch=batch, quantity=1 if split else quantity)
        if split:
            Allocation.objects.create(line=line, batch=extra, quantity=1)
        if offset == 22:
            cancel_order(order.pk, actor=None, business_date=month)
        elif offset != 23:
            confirm_order(order.pk, actor=None, business_date=month)
            if offset == 24:
                continue
            order = complete_order(order.pk, actor=None, business_date=month)
            balance = order_balance(order)
            if offset % 3 == 0:
                _cash(order, month, balance.due, f"{number}-payment")
            elif offset % 3 == 1:
                _cash(order, month, balance.due // 2, f"{number}-payment")
            if offset in (3, 7, 11):
                post_return(
                    order.pk, actor=None, business_date=month, allocation_id=allocation.pk,
                    quantity=1, condition="restockable" if offset == 3 else "damaged",
                    reason="Fictional demonstration return.", posting_key=_key(f"{number}-return"),
                )
                if offset == 3:
                    due = order_balance(order).due
                    if due < 0:
                        _cash(order, month, -due, f"{number}-refund", "refund")


@transaction.atomic
def seed(reference=None, *, resetting=False):
    reference = reference or business_today()
    if reference > business_today() or reference.year < 1901:
        raise ValidationError("Use a demonstration reference date from 1901 through today.")
    if not resetting and Activity.objects.filter(entity="demo", reference=DEMO_KEY).exists():
        return False
    if not resetting and any(model.objects.exists() for model in (
        Category, Product, Material, Supplier, Order, Customer, Expense, ExpenseCategory, Batch, Purchase,
    )):
        raise ValidationError("Demo data is only added to a workspace without operational records.")
    if resetting:
        with connection.cursor() as cursor:
            for model in RESET_MODELS:
                table = connection.ops.quote_name(model._meta.db_table)
                cursor.execute(f"DELETE FROM {table}")
    BusinessProfile.objects.get_or_create(pk=1, defaults={"name": "Urban Thread Apparel"})
    variants = _catalog()
    produced_variants = variants[::4] + variants[1::4][:5]
    garments, supplies = _materials(produced_variants)
    materials = list(garments.values()) + supplies
    suppliers = [Supplier.objects.create(name=f"Demo Supplier {number:02d}") for number in range(1, 7)]
    customers = [Customer.objects.create(name=f"Demo Customer {number:03d}") for number in range(1, 81)]
    categories = [ExpenseCategory.objects.create(name=name) for name in ("Rent", "Marketing", "Utilities", "Admin", "Transport")]
    for variant in variants:
        sync_variant_alert(variant)
        if variant in garments:
            for material, per_unit in ((garments[variant], 1), (supplies[1], 2), (supplies[8], 1)):
                RecipeLine.objects.create(variant=variant, material=material, microunits_per_item=per_unit * int(MICRO))
    for material in materials:
        sync_material_alert(material)
    random = Random(72)
    for index, month in enumerate(_months(reference)):
        _receipts(month, index, materials, suppliers)
        batches = _batches(month, index, produced_variants, garments, supplies)
        _orders(month, index, batches, customers, random)
        for offset, category in enumerate(categories):
            expense = Expense.objects.create(
                reference=f"DEMO-EXP-{index + 1:02d}-{offset + 1}", category=category, business_date=month,
                classification=Expense.Classification.FIXED if offset < 3 else Expense.Classification.VARIABLE,
                amount_minor=(random.randint(12_000, 35_000) + (1_000_000 if index in (3, 9) and offset == 0 else 0)) * 100,
                description=f"Fictional monthly {category.name.lower()} cost.",
            )
            post_expense(expense.pk, actor=None)
        ProfitTarget.objects.create(month=month, amount_minor=30_000_000)
    Activity.objects.create(action="seed", entity="demo", reference=DEMO_KEY, summary=f"Fictional demo · {reference.isoformat()}")
    return True
