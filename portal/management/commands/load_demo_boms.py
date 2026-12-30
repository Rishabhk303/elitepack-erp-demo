from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from portal.models import BillOfMaterials, BOMLine, Material, Product

# ILLUSTRATIVE SAMPLE DATA. The GSM and handle choices are demo assumptions, and
# every quantity below is invented. None of it is a real factory specification.
PAPER_GSMS = [45, 60, 70, 80, 90, 100, 120]

MATERIALS = {
    f"RM-PAPER-{gsm:03}": {
        "name": f"Sample kraft paper {gsm} GSM",
        "unit": "kg",
        "material_type": "paper",
        "gsm": gsm,
        "roll_width_mm": 1000,
        "roll_length_m": 1000,
        "paper_grade": "Brown kraft",
    }
    for gsm in PAPER_GSMS
} | {
    "RM-INK-01": {
        "name": "Sample printing ink",
        "unit": "g",
        "material_type": "ink",
        "ink_colour": "Black",
    },
    "RM-GLUE-01": {
        "name": "Sample paper glue",
        "unit": "g",
        "material_type": "glue",
        "glue_type": "Water-based",
    },
    "RM-HANDLE-TWIST": {
        "name": "Sample twisted paper handle",
        "unit": "pcs",
        "material_type": "handle",
        "handle_style": "twisted",
    },
    "RM-HANDLE-FLAT": {
        "name": "Sample flat paper handle",
        "unit": "pcs",
        "material_type": "handle",
        "handle_style": "flat",
    },
}

# Product code: (paper GSM, paper kg, ink g, glue g, handle), all for one bag.
BOMS = {
    "VBP-VEG-S": (45, "0.008", "0.1", "0.5", None),
    "VBP-VEG-M": (45, "0.012", "0.15", "0.8", None),
    "VBP-VEG-L": (45, "0.018", "0.2", "1", None),
    "HCB-GRO-S": (70, "0.025", "0.3", "1.5", "RM-HANDLE-TWIST"),
    "HCB-GRO-M": (80, "0.04", "0.5", "2", "RM-HANDLE-TWIST"),
    "HCB-GRO-L": (100, "0.07", "0.8", "3", "RM-HANDLE-FLAT"),
    "MLB-APP-S": (90, "0.015", "0.3", "1", None),
    "MLB-APP-M": (100, "0.025", "0.5", "1.5", None),
    "MLB-APP-L": (120, "0.045", "0.8", "2", None),
    "TKB-FOOD-S": (60, "0.008", "0.2", "0.6", None),
    "TKB-FOOD-M": (70, "0.012", "0.3", "0.8", None),
    "TKB-FOOD-L": (80, "0.02", "0.4", "1.2", None),
}
HANDLES_PER_BAG = "2"


class Command(BaseCommand):
    help = "Add illustrative materials and BOMs for the demo catalog. Existing records are not changed."

    @transaction.atomic
    def handle(self, *args, **options):
        materials = {}
        added_materials = 0
        for code, details in MATERIALS.items():
            materials[code], created = Material.objects.get_or_create(
                item_code=code, defaults=details
            )
            added_materials += created

        added_boms = 0
        kept_boms = 0
        for code, (gsm, paper, ink, glue, handle) in BOMS.items():
            product = Product.objects.filter(item_code=code).first()
            if product is None:
                self.stdout.write(f"Skipped {code}: no product has this code.")
                continue
            lines = [
                (f"RM-PAPER-{gsm:03}", paper, "forming"),
                ("RM-INK-01", ink, "printing"),
                ("RM-GLUE-01", glue, "gluing"),
            ]
            if handle:
                lines.append((handle, HANDLES_PER_BAG, "handles"))

            # These quantities only make sense in the units listed above.
            changed = [
                material
                for material, _, _ in lines
                if materials[material].unit != MATERIALS[material]["unit"]
            ]
            if changed:
                self.stdout.write(
                    f"Skipped {code}: the unit has been changed for {', '.join(changed)}."
                )
                continue

            bom, created = BillOfMaterials.objects.get_or_create(product=product)
            if not created:
                kept_boms += 1
                continue
            BOMLine.objects.bulk_create(
                BOMLine(
                    bom=bom,
                    material=materials[material],
                    quantity=Decimal(quantity),
                    production_step=step,
                )
                for material, quantity, step in lines
            )
            added_boms += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Illustrative sample data ready: {added_materials} materials and "
                f"{added_boms} BOMs added, {kept_boms} existing BOMs left unchanged."
            )
        )
