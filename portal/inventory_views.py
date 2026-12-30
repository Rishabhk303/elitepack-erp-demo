from django.contrib import messages
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import inventory
from .forms import MovementForm, ProductionForm, ReceiptForm, VendorForm, save_or_show_errors
from .models import Receipt, StockMovement, Vendor, format_quantity


def _movement_rows(movements):
    movements = movements.select_related("material", "product")
    return [
        {"movement": movement, "stock_item": inventory.StockItem.of(movement)}
        for movement in movements
    ]


def _balance_rows(rows):
    return [
        {"stock_item": stock_item, "balance": format_quantity(balance)}
        for stock_item, balance in rows
    ]


def inventory_home(request):
    stock = inventory.stock_by_category()
    wip = [row for row in stock[inventory.Category.WIP] if row[1]]
    return render(
        request,
        "portal/inventory.html",
        {
            "raw": _balance_rows(stock[inventory.Category.RAW]),
            "wip": _balance_rows(wip),
            "finished": _balance_rows(stock[inventory.Category.FINISHED]),
            "movements": _movement_rows(StockMovement.objects.all()[:10]),
        },
    )


def stock_item_detail(request, key):
    stock_item = inventory.StockItem.from_key(key)
    if stock_item is None:
        raise Http404("No such stock item.")
    return render(
        request,
        "portal/stock_item.html",
        {
            "stock_item": stock_item,
            "balance": format_quantity(stock_item.balance),
            "movements": _movement_rows(stock_item.movements),
        },
    )


def movement_list(request):
    page = Paginator(
        StockMovement.objects.select_related("material", "product"), 50
    ).get_page(request.GET.get("page"))
    rows = [
        {"movement": movement, "stock_item": inventory.StockItem.of(movement)}
        for movement in page
    ]
    return render(request, "portal/movement_list.html", {"page": page, "movements": rows})


def movement_create(request):
    form = MovementForm(
        request.POST or None, initial={"stock_item": request.GET.get("item", "")}
    )
    if request.method == "POST" and form.is_valid() and save_or_show_errors(form, form.save):
        stock_item = form.cleaned_data["stock_item"]
        messages.success(request, f"Stock of {stock_item.label} updated.")
        return redirect("stock_item", key=stock_item.key)
    return _form_page(
        request,
        form,
        title="Record a stock change",
        intro="Use this for a first count, for stock taken out, or to correct a balance. "
        "Entries are permanent: fix a mistake with an adjustment.",
        button="Save stock change",
        cancel="inventory",
    )


def production_create(request):
    form = ProductionForm(request.POST or None)
    if request.method == "POST" and form.is_valid() and save_or_show_errors(form, form.save):
        messages.success(request, "Production recorded. Materials were taken from stock.")
        return redirect("inventory")
    return _form_page(
        request,
        form,
        title="Record production",
        intro="Move bags to a later stage. The materials for the steps in between are "
        "taken from stock using the product’s BOM.",
        button="Record production",
        cancel="inventory",
    )


def receipt_list(request):
    receipts = Receipt.objects.select_related("vendor", "material")
    return render(request, "portal/receipt_list.html", {"receipts": receipts})


def receipt_create(request):
    form = ReceiptForm(request.POST or None)
    if (
        request.method == "POST"
        and form.is_valid()
        and save_or_show_errors(form, lambda: inventory.receive(form.instance))
    ):
        receipt = form.instance
        messages.success(
            request,
            f"Received {receipt.quantity_display} {receipt.material.unit} of "
            f"{receipt.material.name}. Total cost ₹{receipt.total_cost_display}.",
        )
        return redirect("receipt_list")
    return _form_page(
        request,
        form,
        title="Receive material",
        intro="Record a delivery from a vendor. It is added to raw-material stock.",
        button="Save receipt",
        cancel="receipt_list",
        rolls=["roll_count", "roll_width_mm", "roll_length_m"],
    )


def vendor_list(request):
    show_archived = request.GET.get("show") == "archived"
    return render(
        request,
        "portal/vendor_list.html",
        {
            "vendors": Vendor.objects.filter(is_active=not show_archived),
            "show_archived": show_archived,
        },
    )


def vendor_create(request):
    return _vendor_form(request)


def vendor_edit(request, vendor_id):
    return _vendor_form(request, get_object_or_404(Vendor, pk=vendor_id))


def _vendor_form(request, vendor=None):
    form = VendorForm(request.POST or None, instance=vendor)
    if request.method == "POST" and form.is_valid():
        messages.success(request, f"{form.save().name} saved.")
        return redirect("vendor_list")
    return _form_page(
        request,
        form,
        title="Edit vendor" if vendor else "Add a vendor",
        intro="A vendor supplies raw materials.",
        button="Save vendor",
        cancel="vendor_list",
    )


@require_POST
def vendor_archive(request, vendor_id):
    return _set_vendor_active(request, vendor_id, False, "archived. Past receipts are kept.")


@require_POST
def vendor_restore(request, vendor_id):
    return _set_vendor_active(request, vendor_id, True, "restored.")


def _set_vendor_active(request, vendor_id, is_active, result):
    vendor = get_object_or_404(Vendor, pk=vendor_id)
    vendor.is_active = is_active
    vendor.save(update_fields=["is_active"])
    messages.success(request, f"{vendor.name} {result}")
    return redirect("vendor_list")


def _form_page(request, form, *, title, intro, button, cancel, rolls=()):
    """Show a form, with the sample-data tick box last and any roll boxes grouped."""
    main = [f for f in form if f.name != "is_illustrative" and f.name not in rolls]
    return render(
        request,
        "portal/stock_form.html",
        {
            "form": form,
            "main_fields": main,
            "roll_fields": [form[name] for name in rolls],
            "title": title,
            "intro": intro,
            "button": button,
            "cancel": cancel,
        },
    )
