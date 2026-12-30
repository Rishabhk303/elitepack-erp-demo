from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q
from django.utils import timezone


class Order(models.Model):
    """A customer order for a single product."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        CONFIRMED = "confirmed", "Confirmed"

    class Unit(models.TextChoices):
        PIECES = "pieces", "Pieces"
        BOXES = "boxes", "Boxes"
        BUNDLES = "bundles", "Bundles"
        ROLLS = "rolls", "Rolls"
        KILOGRAMS = "kg", "Kilograms (kg)"

    customer_name = models.CharField("customer / company name", max_length=200)
    customer_reference = models.CharField(
        "customer order reference", max_length=100, blank=True
    )
    date_received = models.DateField(default=timezone.localdate)
    due_date = models.DateField()
    product_name = models.CharField(max_length=200)
    # Older orders have only the typed name. Material planning needs this link.
    product = models.ForeignKey(
        "Product",
        verbose_name="product variant",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="orders",
    )
    quantity = models.DecimalField(max_digits=12, decimal_places=2)
    unit = models.CharField(max_length=20, choices=Unit, default=Unit.PIECES)
    specifications = models.TextField("product specifications")
    artwork_reference = models.CharField(
        "artwork or design reference", max_length=200, blank=True
    )
    notes = models.TextField(blank=True)
    status = models.CharField(
        "order status", max_length=20, choices=Status, default=Status.DRAFT
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0), name="order_quantity_above_zero"
            ),
            models.CheckConstraint(
                condition=Q(due_date__gte=F("date_received")),
                name="order_due_not_before_received",
            ),
        ]

    def __str__(self):
        return f"{self.customer_name} - {self.product_name}"

    def clean(self):
        errors = {}
        if self.quantity is not None:
            if self.quantity <= 0:
                errors["quantity"] = "Quantity must be more than zero."
            elif self.unit != self.Unit.KILOGRAMS and self.quantity % 1:
                errors["quantity"] = "Use a whole number unless the unit is kilograms."
        if self.date_received and self.due_date and self.due_date < self.date_received:
            errors["due_date"] = "Due date cannot be before the date received."
        if errors:
            raise ValidationError(errors)

    @property
    def quantity_display(self):
        """Quantity with its unit, for example "5,000 pieces" or "12.5 kg"."""
        return f"{self.quantity.normalize():,f} {self.unit}"


class Item(models.Model):
    """Fields and rules shared by finished products and raw materials."""

    class Unit(models.TextChoices):
        PIECES = "pcs", "Pieces"
        SHEETS = "sheets", "Sheets"
        ROLLS = "rolls", "Rolls"
        BOXES = "boxes", "Boxes"
        BUNDLES = "bundles", "Bundles"
        KILOGRAMS = "kg", "Kilograms (kg)"
        GRAMS = "g", "Grams (g)"
        METRES = "m", "Metres (m)"
        LITRES = "l", "Litres (L)"
        MILLILITRES = "ml", "Millilitres (ml)"

    item_code = models.CharField(
        max_length=50,
        unique=True,
        error_messages={"unique": "This item code is already in use."},
    )
    name = models.CharField(max_length=200)
    unit = models.CharField("unit of measure", max_length=20, choices=Unit)

    class Meta:
        abstract = True
        ordering = ["item_code"]

    def __str__(self):
        return f"{self.item_code} - {self.name}"

    def clean(self):
        # Store codes in capitals so "rm-1" and "RM-1" count as the same code.
        self.item_code = self.item_code.strip().upper()
        # The database keeps codes unique within each list. This also stops a
        # product and a material from sharing one.
        other = Material if isinstance(self, Product) else Product
        if other.objects.filter(item_code=self.item_code).exists():
            raise ValidationError(
                {"item_code": f"A {other._meta.verbose_name} already uses this item code."}
            )


class Product(Item):
    """A finished product variant that the company sells."""

    class Size(models.TextChoices):
        SMALL = "small", "Small"
        MEDIUM = "medium", "Medium"
        LARGE = "large", "Large"

    size = models.CharField(max_length=20, choices=Size, blank=True)
    unit_price = models.DecimalField(
        "illustrative price per unit (INR)", max_digits=10, decimal_places=2, default=0
    )
    is_active = models.BooleanField(default=True)

    @property
    def display_name(self):
        if self.size:
            return f"{self.name} — {self.get_size_display()}"
        return self.name

    def clean(self):
        super().clean()
        # Stock quantities are in this unit, so changing it would change their meaning.
        if self.pk and self.stock_movements.exists():
            if self.unit != Product.objects.get(pk=self.pk).unit:
                raise ValidationError(
                    {"unit": "This product has stock history, so its unit cannot be changed."}
                )


class Material(Item):
    """A raw material used to make products."""

    class Type(models.TextChoices):
        PAPER = "paper", "Paper"
        INK = "ink", "Ink"
        GLUE = "glue", "Glue / adhesive"
        HANDLE = "handle", "Handle"
        OTHER = "other", "Other"

    class HandleStyle(models.TextChoices):
        TWISTED = "twisted", "Twisted"
        FLAT = "flat", "Flat"

    # The optional details that apply to each material type.
    TYPE_FIELDS = {
        Type.PAPER: ["gsm", "roll_width_mm", "roll_length_m", "paper_grade"],
        Type.INK: ["ink_colour"],
        Type.GLUE: ["glue_type"],
        Type.HANDLE: ["handle_style"],
    }

    material_type = models.CharField(max_length=20, choices=Type, default=Type.OTHER)
    gsm = models.PositiveIntegerField(
        "paper GSM", null=True, blank=True, validators=[MinValueValidator(1)]
    )
    roll_width_mm = models.PositiveIntegerField(
        "roll width (mm)", null=True, blank=True, validators=[MinValueValidator(1)]
    )
    roll_length_m = models.PositiveIntegerField(
        "roll length (metres)", null=True, blank=True, validators=[MinValueValidator(1)]
    )
    paper_grade = models.CharField("paper colour / grade", max_length=100, blank=True)
    ink_colour = models.CharField("ink colour or colour set", max_length=100, blank=True)
    glue_type = models.CharField("glue / adhesive type", max_length=100, blank=True)
    handle_style = models.CharField(max_length=20, choices=HandleStyle, blank=True)
    is_active = models.BooleanField(default=True)
    is_illustrative = models.BooleanField(
        "illustrative sample data, not a real specification", default=True
    )

    def clean(self):
        super().clean()
        # Drop details left over from another type, such as GSM on a glue.
        for material_type, fields in self.TYPE_FIELDS.items():
            if material_type != self.material_type:
                for name in fields:
                    setattr(self, name, self._meta.get_field(name).get_default())
        # BOM and stock quantities are in this unit, so changing it would change
        # their meaning.
        if self.pk and (self.bom_lines.exists() or self.stock_movements.exists()):
            saved_unit = Material.objects.get(pk=self.pk).unit
            if self.unit != saved_unit:
                raise ValidationError(
                    {"unit": "This material is used in a BOM or has stock history, "
                        "so its unit cannot be changed."}
                )

    @property
    def details(self):
        """The details that apply to this material, as one short line."""
        parts = {
            self.Type.PAPER: [
                self.gsm and f"{self.gsm} GSM",
                self.paper_grade,
                self.roll_width_mm and f"{self.roll_width_mm:,} mm wide",
                self.roll_length_m and f"{self.roll_length_m:,} m roll",
            ],
            self.Type.INK: [self.ink_colour],
            self.Type.GLUE: [self.glue_type],
            self.Type.HANDLE: [self.handle_style and self.get_handle_style_display()],
        }
        return ", ".join(part for part in parts.get(self.material_type, []) if part)


class BillOfMaterials(models.Model):
    """The materials needed to make one unit of a product."""

    product = models.OneToOneField(
        Product, on_delete=models.PROTECT, related_name="bom"
    )
    is_illustrative = models.BooleanField(
        "illustrative sample quantities, not a real production recipe", default=True
    )

    class Meta:
        verbose_name = "bill of materials"
        verbose_name_plural = "bills of materials"

    def __str__(self):
        return f"BOM for {self.product}"


class BOMLine(models.Model):
    class Step(models.TextChoices):
        """Production steps, in the order they happen."""

        FORMING = "forming", "1. Cutting and forming"
        PRINTING = "printing", "2. Printing"
        GLUING = "gluing", "3. Gluing and finishing"
        HANDLES = "handles", "4. Attaching handles"

    bom = models.ForeignKey(
        BillOfMaterials, on_delete=models.CASCADE, related_name="lines"
    )
    material = models.ForeignKey(
        Material, on_delete=models.PROTECT, related_name="bom_lines"
    )
    quantity = models.DecimalField(
        "quantity per product", max_digits=12, decimal_places=4
    )
    production_step = models.CharField(
        "used at step", max_length=20, choices=Step, blank=True
    )

    class Meta:
        verbose_name = "BOM line"
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["bom", "material"], name="bom_line_material_once"
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0), name="bom_line_quantity_above_zero"
            ),
        ]

    def __str__(self):
        return f"{self.material}: {self.quantity_display}"

    def clean(self):
        errors = {}
        if self.quantity is not None and self.quantity <= 0:
            errors["quantity"] = "Quantity must be more than zero."
        if self.bom_id or getattr(self, "bom", None):
            product = self.bom.product
            if self.material_id and (
                self.material.item_code == product.item_code
                or self.material.name.strip().lower() == product.name.strip().lower()
            ):
                errors["material"] = "A product cannot be used as its own raw material."
        if errors:
            raise ValidationError(errors)

    @property
    def quantity_display(self):
        return f"{self.quantity.normalize():,f}"


def format_quantity(value):
    """Show a quantity without trailing zeros, for example 1,250.5."""
    return f"{value.normalize():,f}"


def not_in_future(value):
    if value > timezone.localdate():
        raise ValidationError("The date cannot be in the future.")


class Vendor(models.Model):
    """A supplier of raw materials."""

    name = models.CharField(
        max_length=200,
        unique=True,
        error_messages={"unique": "This vendor is already in the list."},
    )
    contact = models.CharField("contact details", max_length=200, blank=True)
    supplies = models.CharField("what they supply", max_length=200, blank=True)
    is_active = models.BooleanField(default=True)
    is_illustrative = models.BooleanField("illustrative sample vendor", default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class PermanentRecord(models.Model):
    """A history record. It can be added, but not changed or deleted afterwards."""

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("Stock history cannot be changed. Add an adjustment.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Stock history cannot be deleted. Add an adjustment.")


class Receipt(PermanentRecord):
    """A dated delivery of one material from a vendor."""

    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT, related_name="receipts")
    receipt_date = models.DateField(
        default=timezone.localdate, validators=[not_in_future]
    )
    material = models.ForeignKey(
        Material, on_delete=models.PROTECT, related_name="receipts"
    )
    reference = models.CharField("reference / lot number", max_length=100)
    quantity = models.DecimalField(
        "quantity received", max_digits=14, decimal_places=4
    )
    unit_price = models.DecimalField(
        "price per stock unit (INR)",
        max_digits=12,
        decimal_places=4,
        validators=[MinValueValidator(0)],
    )
    # Roll details are copied here so later edits to the material don't alter history.
    roll_count = models.PositiveIntegerField(
        "number of rolls", null=True, blank=True, validators=[MinValueValidator(1)]
    )
    roll_width_mm = models.PositiveIntegerField(
        "roll width (mm)", null=True, blank=True, validators=[MinValueValidator(1)]
    )
    roll_length_m = models.PositiveIntegerField(
        "length of each roll (metres)",
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
    )
    gsm = models.PositiveIntegerField("paper GSM", null=True, blank=True, editable=False)
    is_illustrative = models.BooleanField(
        "illustrative sample price and quantity", default=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-receipt_date", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=Q(quantity__gt=0), name="receipt_quantity_above_zero"
            ),
            models.CheckConstraint(
                condition=Q(unit_price__gte=0), name="receipt_price_not_negative"
            ),
        ]

    def __str__(self):
        return f"{self.reference} - {self.material.name}"

    @staticmethod
    def rolls_to_kg(count, width_mm, length_m, gsm):
        """Width (m) x length (m) x GSM gives grams per roll."""
        grams = Decimal(width_mm) / 1000 * length_m * gsm * count
        return (grams / 1000).quantize(Decimal("0.0001"))

    @property
    def total_cost(self):
        return (self.quantity * self.unit_price).quantize(Decimal("0.01"))

    @property
    def total_cost_display(self):
        return f"{self.total_cost:,.2f}"

    @property
    def unit_price_display(self):
        price = self.unit_price.normalize()
        return f"{price:,.2f}" if price == round(price, 2) else f"{price:,f}"

    @property
    def quantity_display(self):
        return format_quantity(self.quantity)

    @property
    def roll_summary(self):
        if not self.roll_count:
            return ""
        size = f"{self.roll_width_mm:,} mm x {self.roll_length_m:,} m"
        rolls = "roll" if self.roll_count == 1 else "rolls"
        summary = f"{self.roll_count:,} {rolls}, {self.gsm} GSM, {size}"
        weight = self.rolls_to_kg(
            self.roll_count, self.roll_width_mm, self.roll_length_m, self.gsm
        )
        return f"{summary} = {format_quantity(weight)} kg calculated"


class WIPStage(models.TextChoices):
    """What a semi-finished bag is waiting for, in production order."""

    FORMED = "formed", "Cut or formed bag body, not yet printed"
    PRINTED = "printed", "Printed bag body, glue/finishing pending"
    AWAITING_HANDLES = "awaiting_handles", "Carry bag awaiting handles"


class ProductionRecord(PermanentRecord):
    """Bags moved from one production stage to a later one."""

    START = "start"
    FINISHED = "finished"

    product = models.ForeignKey(
        Product, on_delete=models.PROTECT, related_name="production_records"
    )
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    from_stage = models.CharField(
        max_length=20, choices=[(START, "Raw materials (new bags)"), *WIPStage.choices]
    )
    to_stage = models.CharField(
        max_length=20, choices=[*WIPStage.choices, (FINISHED, "Finished goods")]
    )
    date = models.DateField(default=timezone.localdate, validators=[not_in_future])
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.quantity:,} x {self.product.display_name}"


class StockMovement(PermanentRecord):
    """One change to stock. Balances are always the sum of these records."""

    class Category(models.TextChoices):
        RAW = "raw", "Raw material"
        WIP = "wip", "Work in progress"
        FINISHED = "finished", "Finished goods"

    class Kind(models.TextChoices):
        OPENING = "opening", "Opening stock"
        RECEIPT = "receipt", "Receipt"
        ISSUE = "issue", "Issue / consumption"
        ADJUSTMENT = "adjustment", "Adjustment"
        COMPLETION = "completion", "Production completed"

    category = models.CharField(max_length=20, choices=Category)
    kind = models.CharField(max_length=20, choices=Kind)
    material = models.ForeignKey(
        Material,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="stock_movements",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="stock_movements",
    )
    wip_stage = models.CharField(max_length=20, choices=WIPStage, blank=True)
    # Positive adds stock and negative removes it, in the item's own unit.
    quantity = models.DecimalField(max_digits=14, decimal_places=4)
    date = models.DateField(default=timezone.localdate, validators=[not_in_future])
    reason = models.CharField(max_length=300, blank=True)
    receipt = models.OneToOneField(
        Receipt,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="stock_movement",
    )
    production = models.ForeignKey(
        ProductionRecord,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="stock_movements",
    )
    is_illustrative = models.BooleanField("illustrative sample quantity", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-pk"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(category="raw", material__isnull=False, product__isnull=True)
                    & Q(wip_stage="")
                )
                | (
                    Q(category="wip", material__isnull=True, product__isnull=False)
                    & ~Q(wip_stage="")
                )
                | (
                    Q(category="finished", material__isnull=True, product__isnull=False)
                    & Q(wip_stage="")
                ),
                name="movement_item_matches_category",
            ),
            models.CheckConstraint(
                condition=~Q(quantity=0), name="movement_quantity_not_zero"
            ),
            models.CheckConstraint(
                condition=~Q(kind="adjustment", reason=""),
                name="movement_adjustment_has_reason",
            ),
            models.CheckConstraint(
                condition=Q(kind="receipt", receipt__isnull=False)
                | (~Q(kind="receipt") & Q(receipt__isnull=True)),
                name="movement_receipt_matches_kind",
            ),
        ]

    def __str__(self):
        return f"{self.get_kind_display()}: {self.quantity_display}"

    @property
    def quantity_display(self):
        return f"{'+' if self.quantity > 0 else ''}{format_quantity(self.quantity)}"
