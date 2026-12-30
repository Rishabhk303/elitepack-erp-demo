from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand
from django.db import transaction

from portal import inventory
from portal.inventory import Category, Kind, StockItem
from portal.models import Material, Product, ProductionRecord, Receipt, Vendor, WIPStage

# ILLUSTRATIVE SAMPLE DATA. Every vendor, date, price and quantity here is invented.
# None of it is a market price, a supplier quote or a real factory figure.
PAPER_VENDOR = "Sample Paper Supplier (demo)"
INK_VENDOR = "Sample Ink and Glue Supplier (demo)"
HANDLE_VENDOR = "Sample Handle Supplier (demo)"
VENDORS = {
    PAPER_VENDOR: "Kraft paper rolls",
    INK_VENDOR: "Ink and glue",
    HANDLE_VENDOR: "Twisted and flat handles",
}
OPENING_DATE = date(2026, 12, 1)

# Material code: (unit, opening quantity, receipts). A receipt is
# (day in December 2026, vendor, lot, rolls or quantity, price per stock unit).
RAW = {
    "RM-PAPER-045": ("kg", "90", [(4, PAPER_VENDOR, "DEMO-P045-A", 6, "58")]),
    "RM-PAPER-060": ("kg", "60", [(4, PAPER_VENDOR, "DEMO-P060-A", 3, "60")]),
    "RM-PAPER-070": ("kg", "70", [(8, PAPER_VENDOR, "DEMO-P070-A", 4, "61")]),
    "RM-PAPER-080": ("kg", "80", [(8, PAPER_VENDOR, "DEMO-P080-A", 5, "62")]),
    "RM-PAPER-090": ("kg", "45", [(11, PAPER_VENDOR, "DEMO-P090-A", 2, "64")]),
    "RM-PAPER-100": ("kg", "50", [(11, PAPER_VENDOR, "DEMO-P100-A", 3, "65")]),
    "RM-PAPER-120": ("kg", "60", []),
    "RM-INK-01": ("g", "2000", [(9, INK_VENDOR, "DEMO-INK-A", 5000, "0.45")]),
    "RM-GLUE-01": ("g", "5000", [(9, INK_VENDOR, "DEMO-GLUE-A", 20000, "0.12")]),
    "RM-HANDLE-TWIST": ("pcs", "1000", [(10, HANDLE_VENDOR, "DEMO-HT-A", 8000, "0.6")]),
    "RM-HANDLE-FLAT": ("pcs", "500", [(10, HANDLE_VENDOR, "DEMO-HF-A", 3000, "0.5")]),
}
WIP = [
    ("VBP-VEG-S", WIPStage.FORMED, 1200),
    ("TKB-FOOD-M", WIPStage.PRINTED, 800),
    ("HCB-GRO-M", WIPStage.AWAITING_HANDLES, 900),
    ("HCB-GRO-L", WIPStage.AWAITING_HANDLES, 400),
]
FINISHED = [
    ("VBP-VEG-S", 2500),
    ("VBP-VEG-M", 1500),
    ("HCB-GRO-S", 600),
    ("MLB-APP-M", 750),
    ("TKB-FOOD-L", 1000),
]


class Command(BaseCommand):
    help = "Add illustrative vendors, receipts and stock. Items that already have stock history are skipped."

    @transaction.atomic
    def handle(self, *args, **options):
        vendors = {
            name: Vendor.objects.get_or_create(
                name=name, defaults={"supplies": supplies, "contact": "Invented for the demo"}
            )[0]
            for name, supplies in VENDORS.items()
        }
        added = []
        skipped = 0

        for code, (unit, opening, receipts) in RAW.items():
            material = Material.objects.filter(item_code=code).first()
            if material is None or material.unit != unit:
                self.stdout.write(f"Skipped {code}: not found, or its unit is not {unit}.")
                continue
            stock_item = StockItem(Category.RAW, material)
            if stock_item.movements.exists():
                skipped += 1
                continue
            self.open_stock(stock_item, opening)
            for day, vendor, lot, amount, price in receipts:
                self.receive(material, vendors[vendor], day, lot, amount, price)
            added.append(stock_item.key)

        stock = [(Category.WIP, *row) for row in WIP]
        stock += [(Category.FINISHED, code, "", quantity) for code, quantity in FINISHED]
        for category, code, stage, quantity in stock:
            product = Product.objects.filter(item_code=code).first()
            if product is None:
                self.stdout.write(f"Skipped {code}: no product has this code.")
                continue
            stock_item = StockItem(category, product, stage)
            if stock_item.movements.exists():
                skipped += 1
                continue
            self.open_stock(stock_item, quantity)
            added.append(stock_item.key)

        self.add_sample_activity(added)
        self.stdout.write(
            self.style.SUCCESS(
                f"Illustrative sample stock ready: {len(added)} stock items added, "
                f"{skipped} with existing history left unchanged."
            )
        )

    def open_stock(self, stock_item, quantity):
        inventory.post(
            [
                stock_item.movement(
                    Kind.OPENING,
                    Decimal(quantity),
                    date=OPENING_DATE,
                    reason="Illustrative opening stock",
                )
            ]
        )

    def receive(self, material, vendor, day, lot, amount, price):
        details = {"quantity": Decimal(amount)}
        if material.material_type == Material.Type.PAPER:
            # Paper arrives in rolls and is stocked by weight. Fixed roll details keep
            # this sample the same even if the material is edited.
            gsm = int(material.item_code[-3:])
            rolls = (amount, 1000, 1000)
            details = {
                "roll_count": rolls[0],
                "roll_width_mm": rolls[1],
                "roll_length_m": rolls[2],
                "gsm": gsm,
                "quantity": Receipt.rolls_to_kg(*rolls, gsm),
            }
        inventory.receive(
            Receipt(
                vendor=vendor,
                material=material,
                receipt_date=date(2026, 12, day),
                reference=lot,
                unit_price=Decimal(price),
                **details,
            )
        )

    def add_sample_activity(self, added):
        """Show an adjustment and a production run, using only stock added just now."""
        glue = Material.objects.filter(item_code="RM-GLUE-01").first()
        if glue and f"raw-{glue.pk}" in added:
            inventory.post(
                [
                    StockItem(Category.RAW, glue).movement(
                        Kind.ADJUSTMENT,
                        Decimal(-250),
                        date=date(2026, 12, 15),
                        reason="Illustrative adjustment: glue spilled",
                    )
                ]
            )
        bag = Product.objects.filter(item_code="HCB-GRO-M").first()
        handle = Material.objects.filter(item_code="RM-HANDLE-TWIST").first()
        if (
            bag
            and handle
            and f"wip-{bag.pk}-awaiting_handles" in added
            and f"raw-{handle.pk}" in added
        ):
            try:
                inventory.record_production(
                    bag,
                    300,
                    WIPStage.AWAITING_HANDLES,
                    ProductionRecord.FINISHED,
                    date(2026, 12, 18),
                )
            except ValidationError as error:
                self.stdout.write(f"Skipped the sample production run: {' '.join(error.messages)}")
