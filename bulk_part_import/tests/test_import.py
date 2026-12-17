"""Tests for the 'import' endpoint."""

from unittest import mock

from common.models import InvenTreeSetting
from company.models import Company, ManufacturerPart, SupplierPart
from company.serializers import SupplierPartSerializer
from django.urls import reverse
from part.models import Part, PartCategory

from .test_plan import PlanTestCase

ROW = {
    "ipn": "SC-1",
    "name": "Screw",
    "revision": "A",
    "description": "A screw",
    "manufacturer": "Boltworks",
    "mpn": "B-1",
    "supplier": "Example Metals",
    "sku": "EM-1",
}


class ImportTestCase(PlanTestCase):
    """Base class for import tests."""

    def setUp(self):
        """Find the endpoint."""
        super().setUp()
        self.import_url = reverse("plugin:bulk-part-import:import")

    def confirm(self, *rows):
        """Confirm that every new company should be created."""
        return [
            {"key": company["key"], "action": "create", "roles": company["roles"]}
            for company in self.plan(*rows)["companies"]
            if company["status"] == "decision"
        ]

    def run_import(self, *rows, plan=None, approved=None, expected_code=200, **options):
        """Import every part in the plan, as if it was approved by the user."""
        plan = plan or self.plan(*rows, **options)

        if approved is None:
            approved = [
                {"key": part["key"], "fingerprint": part["fingerprint"]}
                for part in plan["parts"]
            ]

        data = {
            "rows": [{"line": n, "data": row} for n, row in enumerate(rows, start=2)],
            "approved": approved,
            **options,
        }
        response = self.post(
            self.import_url, data, format="json", expected_code=expected_code
        )
        return response.data["results"] if expected_code == 200 else response.data

    def statuses(self, results):
        """Return the status of each result."""
        return [result["status"] for result in results]


class CategoryRequiredTests(ImportTestCase):
    """Tests for the default value of the 'Category Required' setting."""

    category_required = True

    def test_new_part(self):
        """A new part needs a category, from either its row or the whole import."""
        category = PartCategory.objects.create(name="Fasteners")
        row = {"name": "Screw"}

        plan = self.plan(row)
        self.assertTrue(plan["category_required"])
        self.assertEqual(self.codes(plan["parts"][0], "error"), ["category_required"])

        # The server does not rely on the panel to check this
        self.assertEqual(self.statuses(self.run_import(row)), ["changed"])
        self.assertFalse(Part.objects.exists())

        rows = [{**row, "category": "Fasteners"}, {"name": "Nut"}]
        self.assertEqual(self.statuses(self.run_import(*rows)), ["created", "changed"])
        self.assertEqual(
            self.statuses(self.run_import(*rows, category=category.pk)),
            ["unchanged", "created"],
        )
        self.assertEqual(category.parts.count(), 2)

    def test_setting_changed(self):
        """Approval is not valid if the setting is turned on after the review."""
        row = {"name": "Screw"}
        self.plugin.set_setting("CATEGORY_REQUIRED", False)
        plan = self.plan(row)
        self.assertEqual(plan["parts"][0]["status"], "ready")

        self.plugin.set_setting("CATEGORY_REQUIRED", True)
        results = self.run_import(row, plan=plan)
        self.assertEqual(self.statuses(results), ["changed"])
        self.assertFalse(Part.objects.exists())

    def test_existing_part(self):
        """An existing part can be updated, even if it has no category."""
        Part.objects.create(name="Screw", description="Old")
        results = self.run_import({"name": "Screw", "description": "New"})
        self.assertEqual(self.statuses(results), ["updated"])


class ImportTests(ImportTestCase):
    """Tests for saving parts."""

    def test_create(self):
        """Every record is created, and linked together."""
        category = PartCategory.objects.create(name="Fasteners")
        options = {
            "category": category.pk,
            "company_decisions": self.confirm(ROW),
        }

        results = self.run_import(ROW, **options)
        self.assertEqual(self.statuses(results), ["created"])

        part = Part.objects.get(pk=results[0]["part"])
        self.assertEqual(
            (part.IPN, part.name, part.revision, part.description),
            ("SC-1", "Screw", "A", "A screw"),
        )
        self.assertEqual(part.category, category)
        self.assertEqual(part.creation_user, self.user)
        self.assertTrue(part.purchaseable)

        mp = ManufacturerPart.objects.get(part=part)
        sp = SupplierPart.objects.get(part=part)
        self.assertEqual((mp.manufacturer.name, mp.MPN), ("Boltworks", "B-1"))
        self.assertEqual((sp.supplier.name, sp.SKU), ("Example Metals", "EM-1"))
        self.assertEqual(sp.manufacturer_part, mp)
        self.assertEqual(
            (mp.manufacturer.is_manufacturer, mp.manufacturer.is_supplier),
            (True, False),
        )

    def test_repeat(self):
        """Importing the same data again does not change anything."""
        options = {"company_decisions": self.confirm(ROW)}
        plan = self.plan(ROW, **options)
        models = [Part, Company, ManufacturerPart, SupplierPart]

        first = self.run_import(ROW, plan=plan, **options)
        counts = [model.objects.count() for model in models]

        # The same request is sent again, e.g. if the first response was lost
        second = self.run_import(ROW, plan=plan, **options)
        self.assertEqual(self.statuses(second), ["unchanged"])
        self.assertEqual(second[0]["part"], first[0]["part"])

        # The workbook is loaded again
        self.assertEqual(self.plan(ROW)["summary"]["none"], 1)
        self.assertEqual([model.objects.count() for model in models], counts)

    def test_shared_company(self):
        """A new company is only created once, and approvals remain valid."""
        rows = [
            {"name": "One", "supplier": "ABC", "sku": "1"},
            {"name": "Two", "supplier": "abc", "sku": "2"},
            {"name": "Three", "manufacturer": "ABC", "mpn": "3"},
        ]
        options = {"company_decisions": self.confirm(*rows)}
        plan = self.plan(*rows, **options)

        # Each part is in a separate request
        for row, part in zip(rows, plan["parts"], strict=True):
            results = self.run_import(row, plan={"parts": [part]}, **options)
            self.assertEqual(self.statuses(results), ["created"])

        company = Company.objects.get(name__iexact="ABC")
        self.assertTrue(company.is_supplier)
        self.assertTrue(company.is_manufacturer)

    def test_unconfirmed_company(self):
        """A new company is never created without confirmation."""
        results = self.run_import(ROW)
        self.assertEqual(self.statuses(results), ["changed"])
        self.assertFalse(Company.objects.exists())
        self.assertFalse(Part.objects.exists())

    def test_update(self):
        """An existing part is updated, and company roles are added."""
        part = Part.objects.create(
            name="Screw", description="Old", units="mm", purchaseable=True
        )
        company = Company.objects.create(
            name="ABC", is_supplier=False, is_manufacturer=True
        )
        row = {
            "name": "Screw",
            "description": "New",
            "assembly": "yes",
            "units": "kg",
            "supplier": "ABC",
            "sku": "1",
        }

        self.assertEqual(self.statuses(self.run_import(row)), ["updated"])

        part.refresh_from_db()
        company.refresh_from_db()
        self.assertEqual((part.description, part.assembly), ("New", True))
        self.assertEqual(part.units, "mm")
        self.assertTrue(company.is_supplier)
        self.assertTrue(company.is_manufacturer)
        self.assertEqual(SupplierPart.objects.get(part=part).SKU, "1")

    def test_link_supplier_part(self):
        """An existing supplier part is linked to the manufacturer part."""
        part = Part.objects.create(
            name="Screw", description="A screw", purchaseable=True
        )
        seller = Company.objects.create(name="Example Metals", is_supplier=True)
        Company.objects.create(name="Boltworks", is_manufacturer=True)
        sp = SupplierPart.objects.create(part=part, supplier=seller, SKU="EM-1")

        row = {**ROW, "ipn": "", "revision": ""}
        self.assertEqual(self.statuses(self.run_import(row)), ["updated"])
        sp.refresh_from_db()
        self.assertEqual(sp.manufacturer_part.MPN, "B-1")

    def test_part_decision(self):
        """The decision made by the user is applied."""
        part = Part.objects.create(name="Plate", IPN="PL-1", description="Old")
        row = {"ipn": "PL-1", "name": "Plate", "revision": "B"}
        key = self.plan_one(row)["key"]

        self.assertEqual(self.statuses(self.run_import(row)), ["changed"])

        decisions = [{"key": key, "action": "update", "part": part.pk}]
        results = self.run_import(row, part_decisions=decisions)
        self.assertEqual(self.statuses(results), ["updated"])
        part.refresh_from_db()
        self.assertEqual(part.revision, "B")

    def test_changed_record(self):
        """Nothing is saved if the part was edited after the review."""
        part = Part.objects.create(name="Plate", description="Old")
        row = {"name": "Plate", "description": "New"}
        plan = self.plan(row)

        part.description = "Edited by somebody else"
        part.save()

        self.assertEqual(self.statuses(self.run_import(row, plan=plan)), ["changed"])
        part.refresh_from_db()
        self.assertEqual(part.description, "Edited by somebody else")

    def test_changed_rows(self):
        """Nothing is saved if the rows are not those which were approved."""
        plan = self.plan({"name": "Plate", "description": "Approved"})
        row = {"name": "Plate", "description": "Not approved"}
        self.assertEqual(self.statuses(self.run_import(row, plan=plan)), ["changed"])

        approved = [{"key": "missing", "fingerprint": "x"}]
        results = self.run_import(row, approved=approved)
        self.assertEqual(self.statuses(results), ["changed"])
        self.assertFalse(Part.objects.exists())

    def test_rollback(self):
        """If any record fails, the part is undone and the others are imported."""
        rows = [ROW, {"name": "Plate"}]
        options = {"company_decisions": self.confirm(*rows)}
        plan = self.plan(*rows, **options)

        with mock.patch.object(
            SupplierPartSerializer, "save", side_effect=RuntimeError("secret data")
        ):
            results = self.run_import(*rows, plan=plan, **options)

        self.assertEqual(self.statuses(results), ["failed", "created"])
        self.assertIn("unexpected error", results[0]["message"])
        self.assertNotIn("secret", results[0]["message"])
        self.assertEqual([part.name for part in Part.objects.all()], ["Plate"])
        self.assertFalse(Company.objects.exists())
        self.assertFalse(ManufacturerPart.objects.exists())

        # The failed part can be imported again
        results = self.run_import(*rows, plan=plan, **options)
        self.assertEqual(self.statuses(results), ["created", "unchanged"])

    def test_duplicate_ipn(self):
        """Parts in the same request are checked against each other."""
        InvenTreeSetting.set_setting("PART_ALLOW_DUPLICATE_IPN", False, None)
        rows = [{"ipn": "X-1", "name": "A"}, {"ipn": "X-1", "name": "B"}]

        # The user could not approve these together
        approved = [
            {"key": part["key"], "fingerprint": part["fingerprint"]}
            for row in rows
            for part in self.plan(row)["parts"]
        ]
        results = self.run_import(*rows, approved=approved)
        self.assertEqual(self.statuses(results), ["created", "changed"])
        self.assertEqual(Part.objects.count(), 1)

    def test_invalid_requests(self):
        """Invalid requests are rejected."""
        row = {"name": "Plate"}
        entry = {"key": "a", "fingerprint": "b"}

        self.run_import(row, approved=[], expected_code=400)
        self.run_import(row, approved=[entry, entry], expected_code=400)
        self.run_import(
            row,
            approved=[{**entry, "key": str(n)} for n in range(26)],
            expected_code=400,
        )


class ImportPermissionTests(ImportTestCase):
    """Tests for the permission checks."""

    roles = ["part.view", "part.change"]

    def test_permissions(self):
        """A part is not saved if the user does not have permission."""
        part = Part.objects.create(name="Plate", description="Old")
        rows = [{"name": "New"}, {"name": "Plate", "description": "New"}]

        results = self.run_import(*rows)
        self.assertEqual(self.statuses(results), ["changed", "updated"])
        self.assertEqual(Part.objects.count(), 1)
        part.refresh_from_db()
        self.assertEqual(part.description, "New")

    def test_company_permission(self):
        """Confirming a company does not replace the permission to create it."""
        self.assignRole("part.add")
        key = self.plan(ROW)["companies"][0]["key"]
        results = self.run_import(
            ROW, company_decisions=[{"key": key, "action": "create"}], suppliers=False
        )
        self.assertEqual(self.statuses(results), ["changed"])
        self.assertFalse(Company.objects.exists())
        self.assertFalse(Part.objects.exists())

    def test_no_access(self):
        """The endpoint is not available to other users."""
        self.group.rule_sets.all().update(can_view=False, can_change=False)
        self.user.refresh_from_db()
        data = {
            "rows": [{"line": 2, "data": {"name": "A"}}],
            "approved": [{"key": "a", "fingerprint": "b"}],
        }
        self.post(self.import_url, data, format="json", expected_code=403)
