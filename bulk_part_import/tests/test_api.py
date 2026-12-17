"""Tests for the plugin API and user interface features."""

from pathlib import Path
from unittest import mock

from common.models import InvenTreeSetting
from company.models import Company
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from InvenTree.unit_test import InvenTreeAPITestCase
from part.models import Part
from plugin import registry

from bulk_part_import.permissions import PartImportPermission
from bulk_part_import.serializers import ParseResponseSerializer

from .helpers import make_csv, make_xlsx


class ImportAPITestCase(InvenTreeAPITestCase):
    """Base class for API tests."""

    roles = ["part.view", "part.add"]

    def setUp(self):
        """Ensure that the plugin URLs are registered."""
        super().setUp()
        InvenTreeSetting.set_setting("ENABLE_PLUGINS_URL", True, None)
        self.plugin = registry.get_plugin("bulk-part-import")
        self.url = reverse("plugin:bulk-part-import:parse")

    def parse(self, data, filename="parts.csv", expected_code=200):
        """Upload a workbook."""
        return self.post(
            self.url,
            {"file": SimpleUploadedFile(filename, data)},
            format="multipart",
            expected_code=expected_code,
        ).data


class ParseTests(ImportAPITestCase):
    """Tests for the 'parse' endpoint."""

    def test_parse(self):
        """The workbook contents are returned, and nothing is saved."""
        counts = (Part.objects.count(), Company.objects.count())

        data = self.parse(
            make_xlsx(
                [
                    ["Part Number", "Supplier", "Colour"],
                    [10023, "Example Metals", "red"],
                    ["00123", "Example Metals", None],
                ],
                extra_sheets=["Notes"],
            ),
            "parts.xlsx",
        )

        self.assertEqual(data["filename"], "parts.xlsx")
        self.assertEqual(data["sheet"], "Parts")
        self.assertEqual(
            [column["field"] for column in data["columns"]], ["name", "supplier", None]
        )
        self.assertEqual(data["columns"][0]["converted_lines"], [2])
        self.assertEqual(
            data["rows"],
            [
                {"line": 2, "values": ["10023", "Example Metals", "red"]},
                {"line": 3, "values": ["00123", "Example Metals", ""]},
            ],
        )
        self.assertIn(
            {"key": "ipn", "label": "IPN", "identifier": True}, data["fields"]
        )

        # The documented response format matches the actual response
        self.assertEqual(ParseResponseSerializer(data).data, data)

        warnings = {warning["code"]: warning for warning in data["warnings"]}
        self.assertEqual(
            set(warnings), {"ignored_sheets", "assumed_field", "converted_value"}
        )
        self.assertEqual(warnings["converted_value"]["lines"], [2])

        self.assertEqual(counts, (Part.objects.count(), Company.objects.count()))

    def test_demo_file(self):
        """The demo workbook can be read, and its columns are recognised."""
        path = Path(__file__).parents[2] / "demo" / "demo_parts.xlsx"
        data = self.parse(path.read_bytes(), path.name)

        self.assertEqual(len(data["rows"]), 12)

        # Every field has a column
        fields = [column["field"] for column in data["columns"]]
        self.assertEqual({f["key"] for f in data["fields"]}, set(fields) - {None})

        # The demo includes one numeric IPN, and columns which are not imported
        self.assertEqual([w["code"] for w in data["warnings"]], ["converted_value"])
        self.assertEqual(
            [c["header"] for c in data["columns"] if c["field"] is None],
            ["QTY", "Finish"],
        )

    def test_unrecognised_columns(self):
        """A warning is given if there is no column for the name or IPN."""
        data = self.parse(b"Widget,Colour\nP1,red\n")
        self.assertEqual([w["code"] for w in data["warnings"]], ["no_identifier"])

    def test_errors(self):
        """Problems with the file are reported against the 'file' field."""
        data = self.parse(b"hello", "parts.txt", expected_code=400)
        self.assertIn("Unsupported", str(data["file"]))

        data = self.post(self.url, {}, format="multipart", expected_code=400).data
        self.assertIn("file", data)

    def test_upload_limit(self):
        """The InvenTree upload limit is applied."""
        InvenTreeSetting.set_setting("INVENTREE_UPLOAD_MAX_SIZE", 1, None)
        data = self.parse(b"Name\n" + b"x" * 1024 * 1024, expected_code=400)
        self.assertIn("upload limit of 1 MB", str(data["file"]))

    def test_settings(self):
        """The plugin settings are applied."""
        rows = make_csv([["Drawing Number"], ["P1"], ["P2"]])
        self.assertIsNone(self.parse(rows)["columns"][0]["field"])

        self.plugin.set_setting("CUSTOM_COLUMNS", "Drawing Number = ipn")
        self.assertEqual(self.parse(rows)["columns"][0]["field"], "ipn")

        self.plugin.set_setting("MAX_ROWS", 1)
        self.assertIn("more than 1 rows", str(self.parse(rows, expected_code=400)))

    def test_method(self):
        """Only POST requests are allowed."""
        self.get(self.url, expected_code=405)


class PermissionTests(ImportAPITestCase):
    """Tests for access to the plugin."""

    roles = []

    def panels(self, model="partcategory"):
        """Return the keys of the panels provided by this plugin."""
        url = reverse("api-plugin-ui-feature-list", kwargs={"feature": "panel"})
        data = self.get(url, {"target_model": model}, expected_code=200).data
        return [p["key"] for p in data if p["plugin_name"] == "bulk-part-import"]

    def test_roles(self):
        """The user must be able to view parts, and add or change them."""
        InvenTreeSetting.set_setting("ENABLE_PLUGINS_INTERFACE", True, None)
        data = make_csv([["Name"], ["P1"]])

        for roles, allowed in [
            ([], False),
            (["part.view"], False),
            (["part_category.add", "stock.add"], False),
            (["part.add"], True),
            (["part.change"], True),
        ]:
            with self.subTest(roles=roles):
                self.clearRoles()
                for role in roles:
                    self.assignRole(role)

                self.parse(data, expected_code=200 if allowed else 403)
                self.assertEqual(
                    self.panels(), ["bulk-part-import"] if allowed else []
                )

        # The panel is not displayed on other pages
        self.assertEqual(self.panels("part"), [])

    def set_group(self, value, expected_code=200):
        """Select the access group, in the same way as the settings page."""
        self.user.is_staff = True
        self.user.save()
        url = reverse(
            "api-plugin-setting-detail",
            kwargs={"plugin": "bulk-part-import", "key": "ACCESS_GROUP"},
        )
        data = self.patch(url, {"value": value}, expected_code=expected_code).data
        self.user.is_staff = False
        self.user.save()
        return data

    def check_access(self, allowed):
        """Check the panel and every endpoint."""
        self.assertEqual(self.panels(), ["bulk-part-import"] if allowed else [])

        for name in ["parse", "category", "company", "plan", "import", "image"]:
            with self.subTest(endpoint=name):
                url = reverse(f"plugin:bulk-part-import:{name}")
                options = (
                    {"format": "multipart"}
                    if name in ["parse", "image"]
                    else {"format": "json"}
                )
                response = self.client.post(url, {}, **options)

                if allowed:
                    self.assertNotIn(response.status_code, [401, 403, 404])
                else:
                    self.assertEqual(response.status_code, 403)

    def test_access_group(self):
        """If a group is selected, only its members have access."""
        InvenTreeSetting.set_setting("ENABLE_PLUGINS_INTERFACE", True, None)
        self.addCleanup(self.plugin.set_setting, "ACCESS_GROUP", "")

        for role in ["part.add", "part.change", "purchase_order.view"]:
            self.assignRole(role)

        group = Group.objects.create(name="Importers")

        # No group is selected
        self.check_access(True)

        data = self.set_group(group.pk)
        self.assertEqual(data["model_name"], "auth.group")
        self.assertEqual(data["api_url"], reverse("api-group-list"))
        self.check_access(False)

        # This includes superusers
        self.user.is_superuser = True
        self.user.save()
        self.check_access(False)
        self.user.is_superuser = False
        self.user.save()

        self.user.groups.add(group)
        self.check_access(True)

        # The roles are still required
        self.clearRoles()
        self.check_access(False)
        self.assignRole("part.add")
        self.assignRole("part.change")
        self.assignRole("purchase_order.view")

        # If the group is deleted, access is not opened to everyone
        group.delete()
        self.check_access(False)

        for invalid in [group.pk or 999999, 999999, "Importers", "-1"]:
            self.set_group(invalid, expected_code=400)

        # Clear the selection
        self.set_group(None)
        self.check_access(True)

    def test_anonymous(self):
        """Anonymous users do not have access."""
        self.client.logout()
        response = self.client.post(
            self.url, {"file": SimpleUploadedFile("parts.csv", b"Name\nP1\n")}
        )
        self.assertEqual(response.status_code, 401)

    def test_token_scopes(self):
        """An OAuth2 token must hold the matching scopes."""

        def check(*scopes):
            request = mock.Mock(method="POST")
            request.auth.is_valid = lambda required: set(required) <= set(scopes)
            return PartImportPermission().has_scope_permission(request, None)

        self.assertTrue(check("r:view:part", "r:add:part"))
        self.assertTrue(check("r:view:part", "r:change:part"))
        self.assertFalse(check("r:view:part"))
        self.assertFalse(check("r:add:part"))
        self.assertFalse(check("g:write", "r:view:part"))
