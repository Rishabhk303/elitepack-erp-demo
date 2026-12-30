from datetime import date
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from .models import BOMLine, Material, Order, Product


class OrderEntryTests(TestCase):
    def order_data(self, **changes):
        data = {
            "customer_name": "Sample Customer",
            "customer_reference": "",
            "date_received": "2027-01-04",
            "due_date": "2027-01-20",
            "product_name": "Paper carry bag",
            "quantity": "5000",
            "unit": "pieces",
            "specifications": "Brown kraft, 120 gsm",
            "artwork_reference": "",
            "notes": "",
            "status": "draft",
        }
        return data | changes

    def submit(self, **changes):
        return self.client.post(
            reverse("order_create"), self.order_data(**changes), follow=True
        )

    def test_pages_open_when_there_are_no_orders(self):
        for name in ("home", "order_list", "order_create"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)

    def test_saved_order_appears_in_list(self):
        response = self.submit(status="confirmed")
        self.assertRedirects(response, reverse("order_list"))
        self.assertEqual(Order.objects.get().due_date, date(2027, 1, 20))
        for text in ("Sample Customer", "Paper carry bag", "5,000 pieces", "20 Jan 2027"):
            self.assertContains(response, text)
        self.assertContains(response, 'class="status confirmed"')

    def test_required_fields(self):
        for field in (
            "customer_name", "date_received", "due_date", "product_name",
            "quantity", "unit", "specifications", "status",
        ):
            with self.subTest(field=field):
                response = self.submit(**{field: ""})
                self.assertIn(field, response.context["form"].errors)
        self.assertFalse(Order.objects.exists())

    def test_due_date_cannot_be_before_received_date(self):
        self.assertContains(self.submit(due_date="2027-01-03"), "Due date cannot be before")
        self.assertFalse(Order.objects.exists())

    def test_quantity_rules(self):
        self.assertContains(self.submit(quantity="0"), "more than zero")
        self.assertContains(self.submit(quantity="10.5"), "Use a whole number")
        self.assertContains(self.submit(quantity="10.5", unit="kg"), "10.5 kg")
        self.assertEqual(Order.objects.count(), 1)


class ItemTests(TestCase):
    def add(self, kind, code, name="Sample item"):
        return self.client.post(
            reverse(f"{kind}_create"),
            {
                "item_code": code,
                "name": name,
                "unit": "pcs",
                "unit_price": "0",
                "material_type": "other",
            },
            follow=True,
        )

    def test_product_and_material_are_saved_and_listed(self):
        self.assertContains(self.add("product", "fg-1", "Sample bag"), "FG-1")
        self.assertContains(self.add("material", "rm-1", "Sample paper"), "Sample paper")

    def test_item_codes_are_unique_across_both_lists(self):
        self.add("product", "FG-1")
        self.assertContains(self.add("product", " fg-1 "), "already in use")
        self.assertContains(self.add("material", "fg-1"), "already uses this item code")
        self.assertEqual((Product.objects.count(), Material.objects.count()), (1, 0))


class BOMTests(TestCase):
    def setUp(self):
        self.product = Product.objects.create(item_code="FG-1", name="Sample bag", unit="pcs")
        self.paper = Material.objects.create(item_code="RM-1", name="Sample paper", unit="kg")
        self.glue = Material.objects.create(item_code="RM-2", name="Sample glue", unit="g")

    def save(self, *lines, initial=0):
        data = {"lines-TOTAL_FORMS": len(lines), "lines-INITIAL_FORMS": initial}
        for i, (material, quantity, *remove) in enumerate(lines):
            data[f"lines-{i}-material"] = material.pk if material else ""
            data[f"lines-{i}-quantity"] = quantity
            if remove:
                data[f"lines-{i}-DELETE"] = "on"
        return self.client.post(
            reverse("bom_edit", args=[self.product.pk]), data, follow=True
        )

    def saved(self):
        return [(line.material, str(line.quantity)) for line in BOMLine.objects.all()]

    def test_pages_open_before_and_after_a_bom_exists(self):
        for _ in range(2):
            for url in (
                reverse("home"), reverse("product_list"), reverse("material_list"),
                reverse("bom_list"), reverse("bom_detail", args=[self.product.pk]),
                reverse("bom_edit", args=[self.product.pk]),
            ):
                self.assertEqual(self.client.get(url).status_code, 200)
            self.save((self.paper, "1"))

    def test_bom_shows_material_code_quantity_and_unit(self):
        response = self.save((self.paper, "0.05"), (self.glue, "3"))
        self.assertRedirects(response, reverse("bom_detail", args=[self.product.pk]))
        for text in ("Sample paper", "RM-1", "0.05", "Kilograms (kg)", "Sample glue"):
            self.assertContains(response, text)

    def test_bom_can_be_edited(self):
        self.save((self.paper, "1"), (self.glue, "2"))
        # Swap the two materials, then remove one.
        self.save((self.glue, "5"), (self.paper, "6"), initial=2)
        self.assertEqual(self.saved(), [(self.glue, "5.0000"), (self.paper, "6.0000")])
        self.save((self.glue, "5", "remove"), (self.paper, "6"), initial=2)
        self.assertEqual(self.saved(), [(self.paper, "6.0000")])

    def test_invalid_boms_are_not_saved(self):
        for lines, message in (
            ([(self.paper, "0")], "more than zero"),
            ([(self.paper, "-1")], "more than zero"),
            ([(self.paper, "1"), (self.paper, "2")], "already in the list"),
            ([(None, "")], "This field is required"),
            ([(self.paper, "1", "remove")], "Add at least one material"),
        ):
            with self.subTest(message=message):
                self.assertContains(self.save(*lines), message)
        self.assertEqual(self.saved(), [])

    def test_failed_edit_keeps_the_existing_bom(self):
        self.save((self.paper, "1"))
        self.save((self.paper, "0"), initial=1)
        self.assertEqual(self.saved(), [(self.paper, "1.0000")])

    def test_product_cannot_be_its_own_material(self):
        same_name = Material.objects.create(item_code="RM-3", name="sample BAG", unit="pcs")
        same_code = Material.objects.create(item_code="FG-1", name="Other", unit="pcs")
        for material in (same_name, same_code):
            self.assertContains(self.save((material, "1")), "its own raw material")
        self.assertEqual(self.saved(), [])

    def test_demo_data_can_be_loaded_twice(self):
        for _ in range(2):
            call_command("load_demo_items", verbosity=0, stdout=StringIO())
        self.assertEqual(Product.objects.filter(item_code__startswith="DEMO-").count(), 2)
        self.assertEqual(BOMLine.objects.count(), 6)
