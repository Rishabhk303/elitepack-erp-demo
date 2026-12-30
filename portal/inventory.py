"""Stock rules: what can be held in stock, balances, and how stock changes."""

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum

from .models import (
    BOMLine,
    Material,
    Product,
    ProductionRecord,
    Receipt,
    StockMovement,
    WIPStage,
    format_quantity,
)

Category = StockMovement.Category
Kind = StockMovement.Kind

# Production stages in order. Moving to a stage completes the BOM step beside it,
# and finishing a bag completes every step that is left.
STAGE_ORDER = [ProductionRecord.START, *WIPStage.values, ProductionRecord.FINISHED]
STEP_ORDER = BOMLine.Step.values


def steps_between(from_stage, to_stage):
    """The BOM steps carried out when bags move between two stages."""
    return STEP_ORDER[STAGE_ORDER.index(from_stage) : STAGE_ORDER.index(to_stage)]


@dataclass(frozen=True)
class StockItem:
    """One thing with its own balance: a material, a product, or a product at a WIP stage."""

    category: str
    item: Material | Product
    stage: str = ""

    @property
    def key(self):
        return "-".join(part for part in (self.category, str(self.item.pk), self.stage) if part)

    @property
    def name(self):
        return self.item.display_name if self.category != Category.RAW else self.item.name

    @property
    def label(self):
        return f"{self.name} ({self.stage_label})" if self.stage else self.name

    @property
    def stage_label(self):
        return WIPStage(self.stage).label if self.stage else ""

    @property
    def category_label(self):
        return Category(self.category).label

    @property
    def handle(self):
        """The handle type from the BOM, for example "Twisted"."""
        if self.category == Category.RAW:
            return ""
        return ", ".join(
            line.material.get_handle_style_display() or line.material.name
            for line in _bom_lines(self.item)
            if line.production_step == BOMLine.Step.HANDLES
        )

    @property
    def filter(self):
        field = "material" if self.category == Category.RAW else "product"
        return {"category": self.category, field: self.item, "wip_stage": self.stage}

    @property
    def movements(self):
        return StockMovement.objects.filter(**self.filter)

    @property
    def balance(self):
        return self.movements.aggregate(total=Sum("quantity"))["total"] or Decimal(0)

    def movement(self, kind, quantity, **details):
        return StockMovement(kind=kind, quantity=quantity, **self.filter, **details)

    @classmethod
    def of(cls, movement):
        return cls(
            movement.category, movement.material or movement.product, movement.wip_stage
        )

    @classmethod
    def from_key(cls, key):
        """Find the stock item for a key such as "wip-12-printed", or return None."""
        category, _, rest = key.partition("-")
        item_id, _, stage = rest.partition("-")
        if (
            category not in Category.values
            or not (item_id.isascii() and item_id.isdigit() and len(item_id) < 10)
            or (stage in WIPStage.values) != (category == Category.WIP)
            or (stage and category != Category.WIP)
        ):
            return None
        model = Material if category == Category.RAW else Product
        item = model.objects.filter(pk=item_id).first()
        return cls(category, item, stage) if item else None


def _bom_lines(product):
    bom = getattr(product, "bom", None)
    return bom.lines.all() if bom else []


def _products():
    return Product.objects.select_related("bom").prefetch_related("bom__lines__material")


def stock_by_category():
    """List every active item, plus anything archived that still has stock.

    WIP includes every stage of each product, even when none is in stock.
    Returns {category: [(stock item, balance), ...]}.
    """
    balances = {
        (row["category"], row["material_id"] or row["product_id"], row["wip_stage"]): row["total"]
        for row in StockMovement.objects.order_by()
        .values("category", "material_id", "product_id", "wip_stage")
        .annotate(total=Sum("quantity"))
    }

    def rows(category, items, stage=""):
        for item in items:
            balance = balances.get((category, item.pk, stage), Decimal(0))
            if item.is_active or balance:
                yield StockItem(category, item, stage), balance

    products = list(_products())
    wip = [row for stage in WIPStage.values for row in rows(Category.WIP, products, stage)]
    wip.sort(key=lambda row: (row[0].item.item_code, STAGE_ORDER.index(row[0].stage)))
    return {
        Category.RAW: list(rows(Category.RAW, Material.objects.all())),
        Category.WIP: wip,
        Category.FINISHED: list(rows(Category.FINISHED, products)),
    }


def can_be_at_stage(product, stage):
    """Only products whose BOM has a handle step can be waiting for handles."""
    return stage != WIPStage.AWAITING_HANDLES or any(
        line.production_step == BOMLine.Step.HANDLES for line in _bom_lines(product)
    )


@transaction.atomic
def post(movements):
    """Save stock movements together, refusing any that would take stock below zero."""
    # Locking the items makes two people using the same stock wait their turn.
    for model, name in ((Product, "product_id"), (Material, "material_id")):
        ids = {getattr(movement, name) for movement in movements} - {None}
        list(model.objects.select_for_update().filter(pk__in=ids).order_by("pk"))

    changes = defaultdict(Decimal)
    for movement in movements:
        movement.full_clean()
        changes[StockItem.of(movement)] += movement.quantity
    errors = []
    for stock_item, change in changes.items():
        balance = stock_item.balance
        if change < 0 and balance + change < 0:
            unit = stock_item.item.get_unit_display()
            errors.append(
                f"Not enough stock of {stock_item.label}: {format_quantity(-change)} "
                f"needed, {format_quantity(balance)} on hand ({unit})."
            )
    if errors:
        raise ValidationError(errors)
    for movement in movements:
        movement.save()


@transaction.atomic
def receive(receipt: Receipt):
    """Save a receipt and add its quantity to stock."""
    receipt.save()
    post(
        [
            StockItem(Category.RAW, receipt.material).movement(
                Kind.RECEIPT,
                receipt.quantity,
                date=receipt.receipt_date,
                reason=f"From {receipt.vendor.name}, ref. {receipt.reference}"[:300],
                receipt=receipt,
                is_illustrative=receipt.is_illustrative,
            )
        ]
    )


@transaction.atomic
def record_production(product, quantity, from_stage, to_stage, date, is_illustrative=True):
    """Move bags to a later stage, using up the BOM materials for the steps done."""
    # Locked first so the BOM cannot be edited while its quantities are being used.
    Product.objects.select_for_update().get(pk=product.pk)
    product = _products().get(pk=product.pk)
    lines = list(_bom_lines(product))

    if STAGE_ORDER.index(to_stage) <= STAGE_ORDER.index(from_stage):
        raise ValidationError("Choose a later stage to move the bags to.")
    if not lines:
        raise ValidationError(f"{product.display_name} has no BOM. Create one first.")
    for stage in (from_stage, to_stage):
        if not can_be_at_stage(product, stage):
            raise ValidationError(
                f"The BOM for {product.display_name} has no “Attaching handles” step, "
                "so it cannot wait for handles."
            )
    whole_process = (from_stage, to_stage) == (STAGE_ORDER[0], STAGE_ORDER[-1])
    if not whole_process and any(not line.production_step for line in lines):
        raise ValidationError(
            f"Set “Used at step” for every material in the BOM for "
            f"{product.display_name}, so the right materials are used."
        )

    record = ProductionRecord(
        product=product, quantity=quantity, from_stage=from_stage, to_stage=to_stage, date=date
    )
    record.full_clean()
    record.save()
    details = {
        "date": date,
        "production": record,
        "is_illustrative": is_illustrative,
        "reason": f"Production of {quantity:,} x {product.display_name}"[:300],
    }
    steps = steps_between(from_stage, to_stage)
    movements = [
        StockItem(Category.RAW, line.material).movement(
            Kind.ISSUE, -line.quantity * quantity, **details
        )
        for line in lines
        if whole_process or line.production_step in steps
    ]
    if from_stage != ProductionRecord.START:
        movements.append(
            StockItem(Category.WIP, product, from_stage).movement(
                Kind.ISSUE, Decimal(-quantity), **details
            )
        )
    made = (
        StockItem(Category.FINISHED, product)
        if to_stage == ProductionRecord.FINISHED
        else StockItem(Category.WIP, product, to_stage)
    )
    movements.append(made.movement(Kind.COMPLETION, Decimal(quantity), **details))
    post(movements)
    return record
