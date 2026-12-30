from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from portal.models import BillOfMaterials, BOMLine, Material, Product

# Invented values for trying out the pages. These are not real recipes.
MATERIALS = [
    ("DEMO-RM-01", "Demo kraft paper", "kg"),
    ("DEMO-RM-02", "Demo twisted paper handle", "pcs"),
    ("DEMO-RM-03", "Demo adhesive", "g"),
    ("DEMO-RM-04", "Demo printing ink", "g"),
]
PRODUCTS = [
    (
        "DEMO-FG-01",
        "Demo carry bag with handles",
        "pcs",
        [("DEMO-RM-01", "0.1"), ("DEMO-RM-02", "2"), ("DEMO-RM-03", "5"), ("DEMO-RM-04", "1")],
    ),
    (
        "DEMO-FG-02",
        "Demo flat paper bag",
        "pcs",
        [("DEMO-RM-01", "0.02"), ("DEMO-RM-03", "1")],
    ),
]


class Command(BaseCommand):
    help = "Add made-up products, materials and BOMs. Existing records are not changed."

    @transaction.atomic
    def handle(self, *args, **options):
        materials = {
            code: Material.objects.get_or_create(
                item_code=code, defaults={"name": name, "unit": unit}
            )[0]
            for code, name, unit in MATERIALS
        }
        for code, name, unit, lines in PRODUCTS:
            product, _ = Product.objects.get_or_create(
                item_code=code, defaults={"name": name, "unit": unit}
            )
            bom, created = BillOfMaterials.objects.get_or_create(product=product)
            if created:
                BOMLine.objects.bulk_create(
                    BOMLine(bom=bom, material=materials[material], quantity=Decimal(quantity))
                    for material, quantity in lines
                )
        self.stdout.write(self.style.SUCCESS("Demo products, materials and BOMs are ready."))
