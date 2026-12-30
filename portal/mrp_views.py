from django.shortcuts import render
from django.views.decorators.http import require_safe

from . import inventory, mrp
from .models import Order, format_quantity


@require_safe
def mrp_plan(request):
    """Choose orders and WIP, and show the plan. The choices are kept in the page address."""
    calculated = "plan" in request.GET
    chosen_orders = set(request.GET.getlist("order"))
    chosen_wip = set(request.GET.getlist("wip"))

    plannable, unplannable = [], []
    for order in mrp.confirmed_orders():
        reasons = mrp.reasons_not_plannable(order)
        if reasons:
            unplannable.append({"order": order, "reasons": reasons})
        else:
            # Everything starts ticked until the user has made a choice.
            selected = not calculated or str(order.pk) in chosen_orders
            plannable.append({"order": order, "selected": selected})

    stock = inventory.stock_by_category()
    wip_items = mrp.wip_in_stock(stock)
    for item in wip_items:
        item.included = not item.problem and (not calculated or item.key in chosen_wip)

    context = {
        "calculated": calculated,
        "plannable": plannable,
        "unplannable": unplannable,
        "draft_count": Order.objects.filter(status=Order.Status.DRAFT).count(),
    }
    if calculated:
        orders = [row["order"] for row in plannable if row["selected"]]
        order_plans, material_plans = mrp.build_plan(orders, stock, wip_items)
        context["order_plans"] = [
            {
                "order": plan.order,
                "finished": format_quantity(plan.finished),
                "wip": [
                    {"stage": item.stock_item.stage_label, "quantity": format_quantity(quantity)}
                    for item, quantity in plan.wip
                ],
                "new": format_quantity(plan.new),
                "unit": plan.order.product.unit,
            }
            for plan in order_plans
        ]
        context["materials"] = [_material_row(plan) for plan in material_plans]
        context["shortage_count"] = sum(1 for plan in material_plans if plan.shortage)
    context["wip"] = [
        {
            "item": item,
            "balance": format_quantity(item.balance),
            "used": format_quantity(item.used),
        }
        for item in wip_items
    ]
    return render(request, "portal/mrp.html", context)


def _material_row(plan):
    return {
        "material": plan.material,
        "gross": format_quantity(plan.gross),
        "net": format_quantity(plan.net),
        "available": format_quantity(plan.available),
        "is_short": plan.shortage > 0,
        "shortage": format_quantity(plan.shortage),
        "purchase": format_quantity(plan.purchase),
        "demands": [
            {
                "order": demand.order,
                "gross": format_quantity(demand.gross),
                "net": format_quantity(demand.net),
            }
            for demand in plan.demands
        ],
    }
