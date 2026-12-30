from decimal import Decimal

from django.core.management.base import BaseCommand

from portal.models import Product


CATALOG = [
    {
        "prefix": "VBP-VEG",
        "name": "V-bottom paper bag (vegetables)",
        "prices": {"small": "3.00", "medium": "4.50", "large": "6.00"},
    },
    {
        "prefix": "HCB-GRO",
        "name": "Handle carry bag (groceries)",
        "prices": {"small": "5.00", "medium": "8.00", "large": "11.00"},
    },
    {
        "prefix": "MLB-APP",
        "name": "Mailer bag (clothing and apparel)",
        "prices": {"small": "7.00", "medium": "10.00", "large": "15.00"},
    },
    {
        "prefix": "TKB-FOOD",
        "name": "Takeaway bag (burgers and food)",
        "prices": {"small": "4.00", "medium": "6.00", "large": "9.00"},
    },
]

SIZE_CODES = {"small": "S", "medium": "M", "large": "L"}


class Command(BaseCommand):
    help = "Add the illustrative 4-family, 3-size demo product catalog without overwriting existing items."

    def handle(self, *args, **options):
        created = 0
        skipped = 0
        for family in CATALOG:
            for size, price in family["prices"].items():
                code = f"{family['prefix']}-{SIZE_CODES[size]}"
                _, was_created = Product.objects.get_or_create(
                    item_code=code,
                    defaults={
                        "name": family["name"],
                        "size": size,
                        "unit": Product.Unit.PIECES,
                        "unit_price": Decimal(price),
                    },
                )
                if was_created:
                    created += 1
                else:
                    skipped += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Demo catalog ready: {created} products added, {skipped} existing product codes left unchanged."
            )
        )
