"""Material planning (MRP). Everything here only reads: nothing is saved or reserved."""

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import ROUND_CEILING, Decimal

from . import inventory
from .models import Item, Material, Order, ProductionRecord

# Order units and product units that mean the same thing. Nothing is converted.
SAME_UNIT = {
    Order.Unit.PIECES: Item.Unit.PIECES,
    Order.Unit.BOXES: Item.Unit.BOXES,
    Order.Unit.BUNDLES: Item.Unit.BUNDLES,
    Order.Unit.ROLLS: Item.Unit.ROLLS,
    Order.Unit.KILOGRAMS: Item.Unit.KILOGRAMS,
}
# Materials counted in these units can only be bought whole.
WHOLE_UNITS = {
    Item.Unit.PIECES,
    Item.Unit.SHEETS,
    Item.Unit.ROLLS,
    Item.Unit.BOXES,
    Item.Unit.BUNDLES,
}


def confirmed_orders():
    """Confirmed orders in the order they get stock: earliest due date first."""
    return (
        Order.objects.filter(status=Order.Status.CONFIRMED)
        .select_related("product__bom")
        .prefetch_related("product__bom__lines__material")
        .order_by("due_date", "pk")
    )


def _lines(product):
    bom = getattr(product, "bom", None)
    return list(bom.lines.all()) if bom else []


def reasons_not_plannable(order):
    product = order.product
    if product is None:
        return ["No linked product. Edit the order and choose a product variant."]
    reasons = []
    if not _lines(product):
        reasons.append(f"{product.display_name} has no BOM.")
    if SAME_UNIT[order.unit] != product.unit:
        reasons.append(
            f"The order is in {order.get_unit_display().lower()}, but "
            f"{product.display_name} is counted in {product.get_unit_display().lower()}. "
            "Units are not converted."
        )
    return reasons


def sort_confirmed_orders():
    """Split confirmed orders into those that can be planned and [(order, reasons), ...]."""
    plannable, unplannable = [], []
    for order in confirmed_orders():
        reasons = reasons_not_plannable(order)
        if reasons:
            unplannable.append((order, reasons))
        else:
            plannable.append(order)
    return plannable, unplannable


@dataclass
class WIPItem:
    """Half-finished stock of one product at one stage."""

    stock_item: inventory.StockItem
    balance: Decimal
    problem: str = ""  # Why it cannot be subtracted, if it can't.
    included: bool = False
    used: Decimal = Decimal(0)

    @property
    def key(self):
        return self.stock_item.key


def wip_in_stock(stock):
    items = []
    for stock_item, balance in stock[inventory.Category.WIP]:
        if balance <= 0:
            continue
        lines = _lines(stock_item.item)
        problem = ""
        if not lines:
            problem = "This product has no BOM, so the materials still needed are unknown."
        elif any(not line.production_step for line in lines):
            problem = (
                "Its BOM has a material with no production step, so the materials "
                "still needed are unknown."
            )
        items.append(WIPItem(stock_item, balance, problem))
    return items


@dataclass
class OrderPlan:
    """How one order is covered."""

    order: Order
    finished: Decimal = Decimal(0)
    wip: list = field(default_factory=list)  # [(WIPItem, quantity), ...]
    new: Decimal = Decimal(0)


@dataclass
class Demand:
    """One order's need for one material."""

    order: Order
    gross: Decimal
    net: Decimal


@dataclass
class MaterialPlan:
    material: Material
    available: Decimal
    demands: list = field(default_factory=list)

    @property
    def gross(self):
        return sum((demand.gross for demand in self.demands), Decimal(0))

    @property
    def net(self):
        return sum((demand.net for demand in self.demands), Decimal(0))

    @property
    def shortage(self):
        return max(self.net - self.available, Decimal(0))

    @property
    def purchase(self):
        """The shortage, rounded up when the material only comes in whole units."""
        if self.material.unit in WHOLE_UNITS:
            return self.shortage.to_integral_value(rounding=ROUND_CEILING)
        return self.shortage


def build_plan(orders, stock, wip_items):
    """Cover each order with finished goods, then included WIP, then new bags.

    `orders` must all be plannable and in priority order. Stock used for one order is
    not offered to the next. Returns (order plans, material plans).
    """
    finished = {item.item.pk: balance for item, balance in stock[inventory.Category.FINISHED]}
    raw = {item.item.pk: balance for item, balance in stock[inventory.Category.RAW]}
    wip = defaultdict(list)
    for item in wip_items:
        if item.included and not item.problem:
            wip[item.stock_item.item.pk].append(item)
    for items in wip.values():
        items.sort(
            key=lambda item: inventory.STAGE_ORDER.index(item.stock_item.stage), reverse=True
        )

    order_plans = []
    materials = {}
    for order in orders:
        product = order.product
        plan = OrderPlan(order)
        left = order.quantity

        plan.finished = min(left, finished.get(product.pk, Decimal(0)))
        if plan.finished:
            finished[product.pk] -= plan.finished
            left -= plan.finished
        for item in wip[product.pk]:
            quantity = min(left, item.balance - item.used)
            if quantity:
                item.used += quantity
                left -= quantity
                plan.wip.append((item, quantity))
        plan.new = left
        order_plans.append(plan)

        for line in _lines(product):
            # New bags need every material. WIP needs only those for its remaining steps.
            bags = plan.new + sum(
                quantity
                for item, quantity in plan.wip
                if line.production_step
                in inventory.steps_between(item.stock_item.stage, ProductionRecord.FINISHED)
            )
            material = line.material
            if material.pk not in materials:
                materials[material.pk] = MaterialPlan(
                    material, raw.get(material.pk, Decimal(0))
                )
            materials[material.pk].demands.append(
                Demand(order, order.quantity * line.quantity, bags * line.quantity)
            )

    material_plans = sorted(materials.values(), key=lambda plan: plan.material.item_code)
    return order_plans, material_plans
