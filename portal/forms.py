from django import forms
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.utils import timezone

from . import inventory
from .models import (
    BillOfMaterials,
    BOMLine,
    Material,
    Order,
    Product,
    ProductionRecord,
    Receipt,
    StockMovement,
    Vendor,
    not_in_future,
)


class ProductChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, product):
        return f"{product.item_code} - {product.display_name}"


class OrderProductField(ProductChoiceField):
    def label_from_instance(self, product):
        archived = "" if product.is_active else " (archived)"
        return f"{super().label_from_instance(product)} [{product.get_unit_display()}]{archived}"


class OrderForm(forms.ModelForm):
    product = OrderProductField(
        queryset=Product.objects.none(),
        required=False,
        empty_label="Not linked",
        label="Product variant",
        help_text="Needed for material planning (MRP). The unit in brackets must match "
        "the order’s unit, because units are not converted.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Offer active products, plus an archived one this order already uses.
        self.fields["product"].queryset = Product.objects.filter(
            Q(is_active=True) | Q(pk=self.instance.product_id)
        )

    class Meta:
        model = Order
        fields = [
            "customer_name",
            "customer_reference",
            "date_received",
            "due_date",
            "product_name",
            "product",
            "quantity",
            "unit",
            "specifications",
            "artwork_reference",
            "notes",
            "status",
        ]
        widgets = {
            # Browser date pickers only accept the YYYY-MM-DD format.
            "date_received": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "due_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "specifications": forms.Textarea(attrs={"rows": 4}),
            "notes": forms.Textarea(attrs={"rows": 3}),
        }
        help_texts = {
            "customer_reference": "The customer's own order or PO number, if they gave one.",
            "specifications": "Size, material, thickness, colours, printing, handles and so on.",
            "artwork_reference": "A design name, file name or code.",
            "status": "Choose Draft if details are still being checked, "
            "or Confirmed if the customer has agreed.",
        }


class ProductForm(forms.ModelForm):
    unit_price = forms.DecimalField(
        min_value=0,
        max_digits=10,
        decimal_places=2,
        label="Illustrative price per unit (INR)",
    )

    class Meta:
        model = Product
        fields = ["item_code", "name", "size", "unit", "unit_price"]
        help_texts = {
            "item_code": "A unique code for this product and size, for example VBP-S.",
            "name": "Product family, for example V-bottom paper bag for vegetables.",
            "size": "Choose a size for a standard variant, or leave blank for a custom product.",
            "unit": "How this product is counted, for example Pieces.",
            "unit_price": "Dummy selling price in Indian rupees per unit. Edit it for your demo; it is not a quote.",
        }


class MaterialForm(forms.ModelForm):
    class Meta:
        model = Material
        fields = [
            "item_code",
            "unit",
            "name",
            "material_type",
            "gsm",
            "paper_grade",
            "roll_width_mm",
            "roll_length_m",
            "ink_colour",
            "glue_type",
            "handle_style",
            "is_illustrative",
        ]
        help_texts = {
            "item_code": "A short code used only for this item, for example RM-001.",
            "unit": "How this material is measured. BOM quantities use this unit.",
            "paper_grade": "For example Brown kraft.",
            "ink_colour": "For example Black, or a four-colour set.",
            "glue_type": "For example Water-based.",
        }

    def details_by_type(self):
        """Group the optional boxes by the material type they belong to."""
        return [
            (material_type.value, [self[name] for name in names])
            for material_type, names in Material.TYPE_FIELDS.items()
        ]


class MaterialChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, material):
        return f"{material.item_code} ({material.unit}) - {material.name}"


class BOMForm(forms.ModelForm):
    class Meta:
        model = BillOfMaterials
        fields = ["is_illustrative"]


class BOMLineForm(forms.ModelForm):
    material = MaterialChoiceField(
        queryset=Material.objects.all(), empty_label="Choose a material"
    )

    class Meta:
        model = BOMLine
        fields = ["material", "quantity", "production_step"]

    def __init__(self, *args, product, **kwargs):
        super().__init__(*args, **kwargs)
        # Offer active materials, plus archived ones this BOM already uses.
        self.fields["material"].queryset = Material.objects.filter(
            Q(is_active=True) | Q(bom_lines__bom__product=product)
        ).distinct()
        # Lets BOMLine.clean() compare the chosen material with the product.
        self.instance.bom = BillOfMaterials(product=product)


class BaseBOMLineFormSet(forms.BaseFormSet):
    def clean(self):
        seen = set()
        for form in self.forms:
            material = form.cleaned_data.get("material") if form.is_valid() else None
            if material is None or self._should_delete_form(form):
                continue
            if material in seen:
                form.add_error(
                    "material", "This material is already in the list. Use one line for it."
                )
            seen.add(material)

    def lines(self):
        """Return the details of each line that is being kept."""
        return [
            {name: form.cleaned_data[name] for name in BOMLineForm.Meta.fields}
            for form in self.forms
            if form.cleaned_data.get("material") and not self._should_delete_form(form)
        ]


BOMLineFormSet = forms.formset_factory(
    BOMLineForm,
    formset=BaseBOMLineFormSet,
    extra=0,
    min_num=1,
    validate_min=True,
    can_delete=True,
)


def date_input():
    # Browser date pickers only accept the YYYY-MM-DD format.
    return forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})


class VendorForm(forms.ModelForm):
    class Meta:
        model = Vendor
        fields = ["name", "supplies", "contact", "is_illustrative"]


class ReceiptForm(forms.ModelForm):
    material = MaterialChoiceField(
        queryset=Material.objects.filter(is_active=True), empty_label="Choose a material"
    )
    vendor = forms.ModelChoiceField(
        queryset=Vendor.objects.filter(is_active=True), empty_label="Choose a vendor"
    )

    class Meta:
        model = Receipt
        fields = [
            "vendor",
            "receipt_date",
            "material",
            "reference",
            "unit_price",
            "quantity",
            "roll_count",
            "roll_width_mm",
            "roll_length_m",
            "is_illustrative",
        ]
        widgets = {"receipt_date": date_input()}
        help_texts = {
            "material": "The stock unit is in brackets after the item code.",
            "reference": "The vendor's invoice, delivery or lot number.",
            "unit_price": "Price for one stock unit, for example one kilogram.",
            "quantity": "In the material's stock unit. For paper stocked in kilograms, "
            "leave this blank to calculate it from the rolls below.",
            "roll_width_mm": "Leave blank to use the size saved with the material.",
            "roll_length_m": "Leave blank to use the size saved with the material.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["quantity"].required = False

    def clean(self):
        data = super().clean()
        material = data.get("material")
        if material is None or self.errors:
            return data

        if data.get("roll_count"):
            if material.material_type != Material.Type.PAPER or not material.gsm:
                self.add_error(
                    "roll_count", "Rolls can only be used for a paper that has a GSM saved."
                )
                return data
            for name in ("roll_width_mm", "roll_length_m"):
                data[name] = data.get(name) or getattr(material, name)
                if not data[name]:
                    self.add_error(name, "Enter this, or save it with the material first.")
            if self.errors:
                return data
            self.instance.gsm = material.gsm
            if data.get("quantity") is None and material.unit == Material.Unit.KILOGRAMS:
                data["quantity"] = Receipt.rolls_to_kg(
                    data["roll_count"],
                    data["roll_width_mm"],
                    data["roll_length_m"],
                    material.gsm,
                )
        elif data.get("roll_width_mm") or data.get("roll_length_m"):
            self.add_error("roll_count", "Enter the number of rolls, or clear the roll size.")

        quantity = data.get("quantity")
        if quantity is None:
            self.add_error("quantity", "Enter the quantity received.")
        else:
            check_quantity(self, quantity, material)
        return data


def check_quantity(form, quantity, item):
    if quantity <= 0:
        form.add_error("quantity", "Quantity must be more than zero.")
    elif item.unit == item.Unit.PIECES and quantity % 1:
        form.add_error("quantity", "Use a whole number for items counted in pieces.")


class MovementForm(forms.Form):
    OPENING = "opening"
    ISSUE = "issue"
    ADD = "add"
    REMOVE = "remove"
    KINDS = {
        OPENING: StockMovement.Kind.OPENING,
        ISSUE: StockMovement.Kind.ISSUE,
        ADD: StockMovement.Kind.ADJUSTMENT,
        REMOVE: StockMovement.Kind.ADJUSTMENT,
    }

    stock_item = forms.ChoiceField(label="Stock item")
    change = forms.ChoiceField(
        label="What happened",
        choices=[
            ("", "Choose one"),
            (OPENING, "Opening stock (first count)"),
            (ISSUE, "Issue: take out of stock"),
            (ADD, "Adjustment: add to stock"),
            (REMOVE, "Adjustment: remove from stock"),
        ],
    )
    quantity = forms.DecimalField(
        max_digits=14,
        decimal_places=4,
        help_text="Always a positive number, in the unit shown beside the stock item.",
    )
    date = forms.DateField(
        initial=timezone.localdate, widget=date_input(), validators=[not_in_future]
    )
    reason = forms.CharField(
        max_length=300,
        required=False,
        help_text="Required for adjustments, for example “Damaged in storage”.",
    )
    is_illustrative = forms.BooleanField(required=False, initial=True)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        groups = []
        for category, rows in inventory.stock_by_category().items():
            options = [
                (item.key, f"{item.item.item_code} ({item.item.unit}) - {item.label}")
                for item, balance in rows
                if balance or inventory.can_be_at_stage(item.item, item.stage)
            ]
            if options:
                groups.append((category.label, options))
        self.fields["stock_item"].choices = [("", "Choose a stock item"), *groups]

    def clean_stock_item(self):
        return inventory.StockItem.from_key(self.cleaned_data["stock_item"])

    def clean(self):
        data = super().clean()
        stock_item, change = data.get("stock_item"), data.get("change")
        if stock_item and data.get("quantity") is not None:
            check_quantity(self, data["quantity"], stock_item.item)
        if change in (self.ADD, self.REMOVE) and not data.get("reason"):
            self.add_error("reason", "Give a reason for this adjustment.")
        if stock_item and change == self.OPENING and stock_item.movements.exists():
            self.add_error(
                "change",
                "This item already has stock history. Use an adjustment instead.",
            )
        return data

    def save(self):
        data = self.cleaned_data
        sign = -1 if data["change"] in (self.ISSUE, self.REMOVE) else 1
        inventory.post(
            [
                data["stock_item"].movement(
                    self.KINDS[data["change"]],
                    sign * data["quantity"],
                    date=data["date"],
                    reason=data["reason"],
                    is_illustrative=data["is_illustrative"],
                )
            ]
        )


class ProductionForm(forms.Form):
    product = ProductChoiceField(
        queryset=Product.objects.filter(is_active=True, bom__isnull=False),
        empty_label="Choose a product",
        help_text="Only products with a BOM are listed.",
    )
    quantity = forms.IntegerField(
        min_value=1, max_value=10_000_000, label="Number of bags"
    )
    from_stage = forms.ChoiceField(
        label="Start from",
        choices=ProductionRecord._meta.get_field("from_stage").choices,
    )
    to_stage = forms.ChoiceField(
        label="Move to",
        choices=ProductionRecord._meta.get_field("to_stage").choices,
        initial=ProductionRecord.FINISHED,
    )
    date = forms.DateField(
        initial=timezone.localdate, widget=date_input(), validators=[not_in_future]
    )
    is_illustrative = forms.BooleanField(required=False, initial=True)

    def save(self):
        return inventory.record_production(**self.cleaned_data)


def save_or_show_errors(form, save):
    """Run save(), turning a stock problem into a message on the form."""
    try:
        save()
    except ValidationError as error:
        form.add_error(None, error.messages)
        return False
    return True
