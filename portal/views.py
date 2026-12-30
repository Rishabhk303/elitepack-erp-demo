from django.contrib import messages
from django.db import transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import inventory, mrp
from .forms import BOMForm, BOMLineFormSet, MaterialForm, OrderForm, ProductForm
from .models import (
    BillOfMaterials,
    BOMLine,
    Material,
    Order,
    Product,
    WIPStage,
    format_quantity,
)


def home(request):
    stock = inventory.stock_by_category()
    plannable, unplannable = mrp.sort_confirmed_orders()

    # The same plan the MRP page gives with every order and all WIP ticked.
    wip_items = mrp.wip_in_stock(stock)
    for item in wip_items:
        item.included = not item.problem
    _, material_plans = mrp.build_plan(plannable, stock, wip_items)

    # Totals are kept apart by unit, because units are never converted.
    wip_totals = {stage: {} for stage in WIPStage.values}
    for item in wip_items:
        totals, unit = wip_totals[item.stock_item.stage], item.stock_item.item.unit
        totals[unit] = totals.get(unit, 0) + item.balance

    return render(
        request,
        "portal/home.html",
        {
            "shortages": [
                {
                    "material": plan.material,
                    "quantity": f"{format_quantity(plan.shortage)} {plan.material.unit}",
                }
                for plan in material_plans
                if plan.shortage
            ],
            "wip": [
                {
                    "stage": WIPStage(stage).label,
                    "quantities": [
                        f"{format_quantity(total)} {unit}" for unit, total in totals.items()
                    ],
                }
                for stage, totals in wip_totals.items()
            ],
            "finished": [
                {
                    "stock_item": stock_item,
                    "quantity": f"{format_quantity(balance)} {stock_item.item.unit}",
                }
                for stock_item, balance in stock[inventory.Category.FINISHED]
                if balance
            ],
            "plannable": plannable,
            "unplannable": unplannable,
            "drafts": Order.objects.filter(status=Order.Status.DRAFT),
        },
    )


def order_list(request):
    orders = Order.objects.select_related("product")
    return render(request, "portal/order_list.html", {"orders": orders})


def order_create(request):
    return _order_form(request)


def order_edit(request, order_id):
    return _order_form(request, get_object_or_404(Order, pk=order_id))


def _order_form(request, order=None):
    form = OrderForm(request.POST or None, instance=order)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        messages.success(
            request,
            f"Order for {saved.customer_name} saved as {saved.get_status_display()}.",
        )
        return redirect("order_list")
    return render(
        request, "portal/order_form.html", {"form": form, "editing": order is not None}
    )


def product_list(request):
    show_archived = request.GET.get("show") == "archived"
    products = Product.objects.select_related("bom").filter(is_active=not show_archived)
    return render(
        request,
        "portal/product_list.html",
        {"products": products, "show_archived": show_archived},
    )


def material_list(request):
    show_archived = request.GET.get("show") == "archived"
    return render(
        request,
        "portal/material_list.html",
        {
            "materials": Material.objects.filter(is_active=not show_archived),
            "show_archived": show_archived,
        },
    )


def product_create(request):
    form = ProductForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        product = form.save()
        messages.success(
            request, f"{product.display_name} saved with item code {product.item_code}."
        )
        return redirect("product_list")
    return render(request, "portal/product_form.html", {"form": form})


def product_edit(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    form = ProductForm(request.POST or None, instance=product)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"{product.display_name} updated.")
        return redirect("product_list")
    return render(
        request,
        "portal/product_form.html",
        {"form": form, "product": product, "editing": True},
    )


@require_POST
def product_archive(request, product_id):
    product = get_object_or_404(Product, pk=product_id, is_active=True)
    product.is_active = False
    product.save(update_fields=["is_active"])
    messages.success(
        request,
        f"{product.display_name} archived. Its BOM and history are preserved.",
    )
    return redirect("product_list")


@require_POST
def product_restore(request, product_id):
    product = get_object_or_404(Product, pk=product_id, is_active=False)
    product.is_active = True
    product.save(update_fields=["is_active"])
    messages.success(request, f"{product.display_name} restored to active products.")
    return redirect("product_list")


def material_create(request):
    return _material_form(request)


def material_edit(request, material_id):
    return _material_form(request, get_object_or_404(Material, pk=material_id))


def _material_form(request, material=None):
    form = MaterialForm(request.POST or None, instance=material)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        messages.success(request, f"{saved.name} saved with item code {saved.item_code}.")
        return redirect("material_list")
    return render(
        request, "portal/item_form.html", {"form": form, "editing": material is not None}
    )


@require_POST
def material_archive(request, material_id):
    material = get_object_or_404(Material, pk=material_id, is_active=True)
    material.is_active = False
    material.save(update_fields=["is_active"])
    messages.success(request, f"{material.name} archived. BOMs that use it are unchanged.")
    return redirect("material_list")


@require_POST
def material_restore(request, material_id):
    material = get_object_or_404(Material, pk=material_id, is_active=False)
    material.is_active = True
    material.save(update_fields=["is_active"])
    messages.success(request, f"{material.name} restored to active materials.")
    return redirect("material_list")


def bom_list(request):
    products = (
        Product.objects.filter(is_active=True)
        .select_related("bom")
        .annotate(material_count=Count("bom__lines"))
        .order_by("item_code")
    )
    return render(request, "portal/bom_list.html", {"products": products})


def bom_detail(request, product_id):
    product = get_object_or_404(Product.objects.select_related("bom"), pk=product_id)
    lines = BOMLine.objects.filter(bom__product=product).select_related("material")
    return render(
        request, "portal/bom_detail.html", {"product": product, "lines": lines}
    )


def bom_edit(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    bom = BillOfMaterials.objects.filter(product=product).first()
    options = {
        "prefix": "lines",
        "form_kwargs": {"product": product},
        "error_messages": {"too_few_forms": "Add at least one material."},
    }
    if request.method == "POST":
        bom_form = BOMForm(request.POST, instance=bom)
        formset = BOMLineFormSet(request.POST, **options)
        if formset.is_valid() and bom_form.is_valid():
            _save_bom(product, formset.lines(), bom_form.cleaned_data["is_illustrative"])
            messages.success(request, f"BOM for {product.display_name} saved.")
            return redirect("bom_detail", product_id=product.pk)
    else:
        lines = BOMLine.objects.filter(bom__product=product)
        initial = [
            {
                "material": line.material_id,
                "quantity": line.quantity_display.replace(",", ""),
                "production_step": line.production_step,
            }
            for line in lines
        ]
        bom_form = BOMForm(instance=bom)
        formset = BOMLineFormSet(initial=initial, **options)
    return render(
        request,
        "portal/bom_form.html",
        {
            "product": product,
            "bom_form": bom_form,
            "formset": formset,
            "has_materials": Material.objects.exists(),
        },
    )


@transaction.atomic
def _save_bom(product, lines, is_illustrative):
    """Replace the product's BOM lines with the ones from the form."""
    # Locking the product stops two people saving the same BOM at once.
    Product.objects.select_for_update().get(pk=product.pk)
    bom, _ = BillOfMaterials.objects.update_or_create(
        product=product, defaults={"is_illustrative": is_illustrative}
    )
    bom.lines.all().delete()
    BOMLine.objects.bulk_create(BOMLine(bom=bom, **line) for line in lines)
