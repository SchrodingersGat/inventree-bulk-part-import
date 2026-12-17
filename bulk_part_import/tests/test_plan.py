"""Tests for the 'plan' endpoint."""

from unittest import mock

from common.models import InvenTreeSetting
from company.models import Company, ManufacturerPart, SupplierPart
from django.urls import reverse
from part.models import Part, PartCategory

from bulk_part_import.permissions import check_request_permission
from bulk_part_import.plan import parse_assembly

from .test_api import ImportAPITestCase


class PlanTestCase(ImportAPITestCase):
    """Base class for planning tests."""

    roles = [
        "part.view",
        "part.add",
        "part.change",
        "purchase_order.view",
        "purchase_order.add",
        "purchase_order.change",
    ]

    category_required = False

    def setUp(self):
        """Find the endpoint."""
        super().setUp()
        self.url = reverse("plugin:bulk-part-import:plan")

        # Most tests do not need a category. The default is tested separately.
        if not self.category_required:
            self.plugin.set_setting("CATEGORY_REQUIRED", False)

    def plan(self, *rows, expected_code=200, **options):
        """Plan an import. The first row is on line 2, as for a real workbook."""
        data = {
            "rows": [{"line": n, "data": row} for n, row in enumerate(rows, start=2)],
            **options,
        }
        return self.post(
            self.url, data, format="json", expected_code=expected_code
        ).data

    def plan_one(self, *rows, **options):
        """Plan an import which contains a single part."""
        parts = self.plan(*rows, **options)["parts"]
        self.assertEqual(len(parts), 1)
        return parts[0]

    def codes(self, part, level=None):
        """Return the problem codes for a part."""
        return [p["code"] for p in part["problems"] if level in [None, p["level"]]]


class PartPlanTests(PlanTestCase):
    """Tests for matching and validating parts."""

    def test_create(self):
        """A new part is planned, and nothing is saved."""
        models = [Part, Company, ManufacturerPart, SupplierPart, PartCategory]
        counts = [model.objects.count() for model in models]

        data = self.plan({
            "ipn": "BRK-1",
            "name": "Bracket",
            "description": "A bracket",
            "supplier": "Example Metals",
            "sku": "EM-1",
        })

        part = data["parts"][0]
        self.assertEqual(part["action"], "create")
        self.assertEqual(part["lines"], [2])
        self.assertEqual(part["status"], "decision")
        self.assertEqual(data["companies"][0]["status"], "decision")
        self.assertEqual([model.objects.count() for model in models], counts)

    def test_name_or_ipn(self):
        """Parts can be matched by IPN or by name alone."""
        part = Part.objects.create(name="Plate", IPN="PL-1", description="Old")

        for row in [{"ipn": "PL-1"}, {"name": "Plate"}]:
            result = self.plan_one({**row, "description": "New"})
            self.assertEqual(result["action"], "update")
            self.assertEqual(result["part"]["pk"], part.pk)
            self.assertEqual(
                result["changes"],
                [{"field": "description", "old": "Old", "new": "New"}],
            )

        # A new part cannot be created without a name
        self.assertIn("name_required", self.codes(self.plan_one({"ipn": "PL-2"})))

        data = self.plan({"description": "A"}, {"description": "B"})
        self.assertEqual(len(data["parts"]), 2)
        self.assertEqual(data["summary"]["error"], 2)

    def test_update_fields(self):
        """Blank values are ignored, and other fields are not updated."""
        Part.objects.create(name="Plate", description="Old", units="mm")

        result = self.plan_one({"name": "Plate", "description": "", "units": "kg"})
        self.assertEqual(result["action"], "none")
        self.assertEqual(result["changes"], [])

        result = self.plan_one({"name": "Plate", "assembly": "Sub-assembly"})
        self.assertEqual(
            result["changes"], [{"field": "assembly", "old": False, "new": True}]
        )

    def test_parse_assembly(self):
        """Yes / no values and part types are understood."""
        for text, expected in [
            ("", None),
            ("Yes", True),
            ("0", False),
            ("ASSEMBLY", True),
            ("Purchased", False),
        ]:
            self.assertIs(parse_assembly(text), expected)

    def test_revision_mismatch(self):
        """The user must confirm if only one part has a revision."""
        part = Part.objects.create(name="Plate", IPN="PL-1", description="Old")
        row = {"ipn": "PL-1", "name": "Plate", "revision": "B"}

        result = self.plan_one(row)
        self.assertEqual(result["status"], "decision")
        self.assertIsNone(result["action"])
        self.assertEqual(self.codes(result), ["revision_mismatch"])
        self.assertEqual([c["pk"] for c in result["candidates"]], [part.pk])

        # It is the same part, so the revision is added
        decision = {"key": result["key"], "action": "update", "part": part.pk}
        updated = self.plan_one(row, part_decisions=[decision])
        self.assertEqual(updated["status"], "ready")
        self.assertEqual(
            updated["changes"], [{"field": "revision", "old": "", "new": "B"}]
        )

        # It is a different part
        decision = {"key": result["key"], "action": "create"}
        InvenTreeSetting.set_setting("PART_ALLOW_DUPLICATE_IPN", True, None)
        created = self.plan_one(row, part_decisions=[decision])
        self.assertEqual((created["action"], created["status"]), ("create", "ready"))

        InvenTreeSetting.set_setting("PART_ALLOW_DUPLICATE_IPN", False, None)
        created = self.plan_one(row, part_decisions=[decision])
        self.assertIn("duplicate_ipn", self.codes(created, "error"))

        # The row can also be skipped
        decision = {"key": result["key"], "action": "skip"}
        data = self.plan(row, part_decisions=[decision])
        self.assertEqual(data["summary"]["skipped"], 1)

    def test_invalid_decision(self):
        """A part which was not offered to the user cannot be selected."""
        Part.objects.create(name="Plate", IPN="PL-1", description="Old")
        other = Part.objects.create(name="Other", description="Other")
        row = {"ipn": "PL-1", "name": "Plate", "revision": "B"}

        decision = {
            "key": self.plan_one(row)["key"],
            "action": "update",
            "part": other.pk,
        }
        result = self.plan_one(row, part_decisions=[decision])
        self.assertEqual(result["status"], "decision")
        self.assertIsNone(result["part"])

    def test_different_revision(self):
        """A part with a different revision is a new part."""
        InvenTreeSetting.set_setting("PART_ALLOW_DUPLICATE_IPN", True, None)
        Part.objects.create(name="Plate", IPN="PL-1", revision="A", description="Old")

        result = self.plan_one({"ipn": "PL-1", "name": "Plate", "revision": "B"})
        self.assertEqual(result["action"], "create")
        self.assertEqual(result["candidates"], [])

    def test_unclear_matches(self):
        """Each unclear match must be confirmed by the user."""
        Part.objects.create(name="Plate", IPN="PL-1", description="-")
        Part.objects.create(name="Bracket", IPN="BR-1", description="-")
        Part.objects.create(name="Washer", description="-")
        Part.objects.create(name="Old", IPN="OLD", description="-", active=False)

        for row, code in [
            ({"ipn": "pl-1", "name": "Plate"}, "case_mismatch"),
            ({"name": "PLATE"}, "case_mismatch"),
            ({"ipn": "PL-1", "name": "Bracket"}, "ipn_name_conflict"),
            ({"ipn": "WA-1", "name": "Washer"}, "ipn_missing"),
            ({"ipn": "OLD"}, "inactive_part"),
        ]:
            with self.subTest(code=code):
                result = self.plan_one(row)
                self.assertEqual(self.codes(result, "decision"), [code])
                self.assertTrue(result["candidates"])

    def test_identical_part(self):
        """An identical part cannot be created again."""
        Part.objects.create(name="Old", description="-", active=False)

        result = self.plan_one({"name": "Old"})
        self.assertEqual(result["choices"], ["update", "skip"])

        decision = {"key": result["key"], "action": "create"}
        result = self.plan_one({"name": "Old"}, part_decisions=[decision])
        self.assertIsNone(result["action"])

    def test_multiple_matches(self):
        """The user must select from identical parts."""
        # The database does not prevent this, if the IPN is blank
        Part.objects.bulk_create([
            Part(name="Twin", description="-", lft=0, rght=0, level=0, tree_id=900 + n)
            for n in range(2)
        ])

        result = self.plan_one({"name": "Twin"})
        self.assertEqual(self.codes(result), ["multiple_matches"])
        self.assertEqual(len(result["candidates"]), 2)

    def test_grouped_rows(self):
        """Rows for the same part are combined, if they agree."""
        rows = [
            {"name": "Plate", "description": "A plate"},
            {"name": "Plate", "description": "", "units": "mm"},
        ]
        result = self.plan_one(*rows)
        self.assertEqual(result["lines"], [2, 3])
        self.assertEqual(result["data"]["description"], "A plate")
        self.assertEqual(result["data"]["units"], "mm")

        rows[1]["description"] = "Something else"
        result = self.plan_one(*rows)
        self.assertEqual(self.codes(result, "error"), ["conflicting_values"])

    def test_duplicates(self):
        """Different rows cannot update the same part, or use the same IPN."""
        InvenTreeSetting.set_setting("PART_ALLOW_DUPLICATE_IPN", False, None)
        Part.objects.create(name="Plate", IPN="PL-1", description="Old")

        data = self.plan({"ipn": "PL-1"}, {"name": "Plate"})
        for part in data["parts"]:
            self.assertIn("duplicate_target", self.codes(part, "error"))

        data = self.plan({"ipn": "X-1", "name": "A"}, {"ipn": "x-1", "name": "B"})
        for part in data["parts"]:
            self.assertIn("duplicate_ipn", self.codes(part, "error"))

    def test_validation(self):
        """Values are checked using the rules from InvenTree."""
        # InvenTree 1.7 cannot save a part with no IPN if there is a pattern
        Part.objects.create(name="Plate", IPN="PL-1", description="Old")
        InvenTreeSetting.set_setting("PART_IPN_REGEX", r"^[A-Z]+-\d+$", None)

        for row, field in [
            ({"name": "x" * 101}, "name"),
            ({"name": "A", "ipn": "wrong"}, "ipn"),
            ({"name": "A", "units": "not a unit"}, "units"),
            ({"name": "A", "link": "javascript:alert(1)"}, "link"),
        ]:
            with self.subTest(field=field):
                result = self.plan_one(row)
                self.assertEqual(result["status"], "error")
                problems = [p for p in result["problems"] if p["level"] == "error"]

                # InvenTree 1.7 does not specify the field for an invalid IPN
                self.assertTrue(
                    any(
                        p["field"] == field
                        or (field == "ipn" and "IPN must match" in p["message"])
                        for p in problems
                    ),
                    problems,
                )

        result = self.plan_one({"name": "Plate", "description": "x" * 251})
        self.assertIn("invalid_value", self.codes(result, "error"))

    def test_locked_part(self):
        """The details of a locked part are not changed."""
        Part.objects.create(name="Plate", description="Old", locked=True)
        row = {"name": "Plate", "description": "New"}

        InvenTreeSetting.set_setting("PART_ENABLE_LOCKING", True, None)
        result = self.plan_one(row)
        self.assertEqual(result["action"], "none")
        self.assertEqual(self.codes(result, "warning"), ["locked_part"])

        InvenTreeSetting.set_setting("PART_ENABLE_LOCKING", False, None)
        self.assertEqual(self.plan_one(row)["action"], "update")

    def test_category(self):
        """The category can be a path or a name. The default is only used if it is blank."""
        default = PartCategory.objects.create(name="Imported")
        parent = PartCategory.objects.create(name="Metal", structural=True)
        child = PartCategory.objects.create(name="Plates", parent=parent)

        for name, expected in [
            ("", default),
            ("metal / plates", child),
            ("Plates", child),
            ("Missing", None),
            ("Metal", None),
        ]:
            with self.subTest(name=name):
                result = self.plan_one(
                    {"name": "New part", "category": name}, category=default.pk
                )
                if expected:
                    self.assertEqual(result["data"]["category"], expected.pathstring)
                    self.assertEqual(result["status"], "ready")
                else:
                    self.assertEqual(self.codes(result, "error"), ["invalid_category"])
                    self.assertEqual(result["data"]["category"], name)

        self.plan({"name": "A"}, category=parent.pk, expected_code=400)

    def test_select_category(self):
        """The selected category is checked, and its path is returned."""
        url = reverse("plugin:bulk-part-import:category")
        parent = PartCategory.objects.create(name="Metal", structural=True)
        child = PartCategory.objects.create(name="Plates", parent=parent)

        # The field definition is used to display the form
        field = self.options(url).data["actions"]["POST"]["category"]
        self.assertEqual(field["type"], "related field")
        self.assertEqual(field["model"], "partcategory")
        self.assertEqual(field["api_url"], reverse("api-part-category-list"))

        data = self.post(url, {"category": child.pk}, expected_code=200).data
        self.assertEqual(
            data["category"], {"pk": child.pk, "pathstring": "Metal/Plates"}
        )

        data = self.post(url, {"category": None}, expected_code=200).data
        self.assertIsNone(data["category"])

        data = self.post(url, {"category": parent.pk}, expected_code=400).data
        self.assertIn("category", data)

    def test_fingerprint(self):
        """The fingerprint changes if the existing part changes."""
        part = Part.objects.create(name="Plate", description="Old")
        row = {"name": "Plate", "description": "New"}

        before = self.plan_one(row)["fingerprint"]
        self.assertEqual(self.plan_one(row)["fingerprint"], before)

        part.description = "Edited by somebody else"
        part.save()
        self.assertNotEqual(self.plan_one(row)["fingerprint"], before)

    def test_invalid_requests(self):
        """Invalid requests are rejected."""
        self.plan(expected_code=400)
        self.plan({"name": "A", "pk": "1"}, expected_code=400)

        rows = [{"line": 2, "data": {"name": "A"}}] * 2
        self.post(self.url, {"rows": rows}, format="json", expected_code=400)

        self.addCleanup(self.plugin.set_setting, "MAX_ROWS", 2000)
        self.plugin.set_setting("MAX_ROWS", 1)
        data = self.plan({"name": "A"}, {"name": "B"}, expected_code=400)
        self.assertIn("more than 1 rows", str(data["rows"]))

    def test_query_count(self):
        """The number of queries does not depend on the number of rows."""
        Part.objects.create(name="Part 1", description="Old")

        def rows(count):
            return [
                {"name": f"Part {n}", "ipn": f"P-{n}", "supplier": "ABC", "sku": str(n)}
                for n in range(count)
            ]

        self.plan(*rows(2))

        with self.assertNumQueriesLessThan(60):
            self.plan(*rows(200))


class CompanyPlanTests(PlanTestCase):
    """Tests for manufacturer and supplier data."""

    row = {
        "name": "Screw",
        "description": "A screw",
        "manufacturer": "Boltworks",
        "mpn": "B-1",
        "supplier": "Example Metals",
        "sku": "EM-1",
    }

    def test_new_companies(self):
        """Each new company must be confirmed individually."""
        similar = Company.objects.create(name="Bolt-Works Ltd", is_manufacturer=True)

        data = self.plan(self.row)
        self.assertEqual([c["status"] for c in data["companies"]], ["decision"] * 2)
        self.assertEqual(data["summary"]["decision"], 1)

        manufacturer, supplier = data["companies"]
        self.assertEqual([c["pk"] for c in manufacturer["matches"]], [similar.pk])
        self.assertEqual(manufacturer["lines"], [2])

        decisions = [{"key": manufacturer["key"], "action": "create"}]
        data = self.plan(self.row, company_decisions=decisions)
        self.assertEqual(data["summary"]["decision"], 1)

        decisions.append({"key": supplier["key"], "action": "create"})
        data = self.plan(self.row, company_decisions=decisions)
        self.assertEqual(data["summary"]["create"], 1)

        # Use a similar company, and leave out the supplier
        decisions = [
            {"key": manufacturer["key"], "action": "use", "company": similar.pk},
            {"key": supplier["key"], "action": "skip"},
        ]
        data = self.plan(self.row, company_decisions=decisions)
        part = data["parts"][0]
        self.assertEqual(part["status"], "ready")
        self.assertEqual(len(part["manufacturer_parts"]), 1)
        self.assertEqual(part["supplier_parts"], [])

    def test_existing_company(self):
        """An existing company is used, and missing roles are listed."""
        Company.objects.create(name="BOLTWORKS", is_manufacturer=True)
        Company.objects.create(
            name="Example Metals", is_supplier=False, is_manufacturer=True
        )

        data = self.plan(self.row)
        self.assertEqual([c["action"] for c in data["companies"]], ["use", "use"])
        self.assertEqual(
            [c["new_roles"] for c in data["companies"]], [[], ["supplier"]]
        )
        self.assertEqual(data["parts"][0]["status"], "ready")

    def test_select_company(self):
        """Any existing company can be used in place of the workbook name."""
        url = reverse("plugin:bulk-part-import:company")
        matched = Company.objects.create(name="Boltworks", is_manufacturer=True)
        other = Company.objects.create(name="Unrelated", is_supplier=True)

        field = self.options(url).data["actions"]["POST"]["company"]
        self.assertEqual(field["type"], "related field")
        self.assertEqual(field["model"], "company")

        data = self.post(url, {"company": other.pk}, expected_code=200).data
        self.assertEqual(data["company"], {"pk": other.pk, "name": "Unrelated"})
        self.post(url, {"company": 999999}, expected_code=400)

        # This also replaces a company which was matched by name
        company = self.plan(self.row, suppliers=False)["companies"][0]
        self.assertEqual(company["company"]["pk"], matched.pk)
        self.assertTrue(company["can_select"])

        decision = {"key": company["key"], "action": "use", "company": other.pk}
        data = self.plan(self.row, suppliers=False, company_decisions=[decision])
        company = data["companies"][0]
        self.assertEqual(company["company"]["pk"], other.pk)
        self.assertEqual(company["new_roles"], ["manufacturer"])

    def test_ambiguous_company(self):
        """The user must choose between companies with the same name."""
        for email in ["a@example.com", "b@example.com"]:
            Company.objects.create(name="Boltworks", email=email, is_manufacturer=True)

        company = self.plan(self.row, suppliers=False)["companies"][0]
        self.assertEqual(company["status"], "decision")
        self.assertEqual(len(company["matches"]), 2)

        # A third company with the same name cannot be created
        decisions = [{"key": company["key"], "action": "create"}]
        data = self.plan(self.row, suppliers=False, company_decisions=decisions)
        self.assertEqual(data["companies"][0]["status"], "decision")

    def test_existing_records(self):
        """Existing manufacturer and supplier parts are not created again."""
        maker = Company.objects.create(name="Boltworks", is_manufacturer=True)
        seller = Company.objects.create(name="Example Metals", is_supplier=True)
        part = Part.objects.create(
            name="Screw", description="A screw", purchaseable=True
        )
        mp = ManufacturerPart.objects.create(part=part, manufacturer=maker, MPN="B-1")
        sp = SupplierPart.objects.create(part=part, supplier=seller, SKU="EM-1")

        # The supplier part is not yet linked to the manufacturer part
        result = self.plan_one(self.row)
        self.assertEqual(result["action"], "update")
        self.assertEqual(result["manufacturer_parts"][0]["action"], "none")
        self.assertEqual(result["supplier_parts"][0]["action"], "link")

        sp.manufacturer_part = mp
        sp.save()
        self.assertEqual(self.plan_one(self.row)["action"], "none")

        result = self.plan_one({**self.row, "mpn": "B-2"})
        self.assertIn("different_link", self.codes(result, "warning"))
        self.assertEqual(result["supplier_parts"][0]["action"], "none")

    def test_multiple_suppliers(self):
        """A part can have more than one supplier, each on a separate row."""
        for name in ["First", "Second"]:
            Company.objects.create(name=name, is_supplier=True)

        result = self.plan_one(
            {"name": "Screw", "supplier": "First", "sku": "1"},
            {"name": "Screw", "supplier": "Second", "sku": "2"},
            {"name": "Screw", "supplier": "First", "sku": "1"},
        )
        self.assertEqual([s["SKU"] for s in result["supplier_parts"]], ["1", "2"])

    def test_incomplete_data(self):
        """A supplier without a part number is ignored, with a warning."""
        data = self.plan({"name": "Screw", "supplier": "Example Metals"})
        self.assertEqual(data["companies"], [])
        self.assertIn("incomplete_company_data", self.codes(data["parts"][0]))

    def test_not_purchaseable(self):
        """Supplier data cannot be added if the part is not purchaseable."""
        Part.objects.create(name="Screw", description="A screw", purchaseable=False)
        Company.objects.create(name="Example Metals", is_supplier=True)

        result = self.plan_one(self.row, manufacturers=False)
        self.assertEqual(self.codes(result, "error"), ["not_purchaseable"])


class PlanPermissionTests(PlanTestCase):
    """Tests for the permission checks."""

    roles = ["part.view", "part.change"]

    def test_permissions(self):
        """Each action requires the matching permission."""
        Part.objects.create(name="Plate", description="Old")

        result = self.plan_one({"name": "Plate", "description": "New"})
        self.assertEqual(result["status"], "ready")

        result = self.plan_one({"name": "Another"})
        self.assertIn("permission", self.codes(result, "error"))

    def test_company_names(self):
        """Company names are hidden from users who cannot view companies."""
        Company.objects.create(name="Example Metals", is_supplier=True)

        row = {"name": "Plate", "supplier": "Example", "sku": "1"}
        company = self.plan(row)["companies"][0]
        self.assertEqual(company["status"], "error")
        self.assertEqual(company["matches"], [])
        self.assertFalse(company["can_select"])

        # The response is the same if the company does not exist
        url = reverse("plugin:bulk-part-import:company")
        for pk in [Company.objects.first().pk, 999999]:
            self.post(url, {"company": pk}, expected_code=403)

    def test_no_access(self):
        """The endpoint is not available to other users."""
        self.logout()
        rows = [{"line": 2, "data": {"name": "A"}}]
        self.post(self.url, {"rows": rows}, format="json", expected_code=401)

        self.login()
        self.group.rule_sets.all().update(can_view=False, can_change=False)
        self.user.refresh_from_db()
        self.plan({"name": "A"}, expected_code=403)

    def test_oauth_scopes(self):
        """An OAuth2 token must include the scope for the permission."""
        request = mock.Mock(user=self.user)
        path = "bulk_part_import.permissions.OASTokenMixin.is_oauth2ed"

        with mock.patch(path, return_value=True):
            request.auth.is_valid.side_effect = lambda scopes: (
                scopes == ["r:change:part"]
            )
            self.assertTrue(check_request_permission(request, Part, "change"))
            self.assertFalse(check_request_permission(request, Part, "view"))
            self.assertFalse(check_request_permission(request, Company, "view"))
