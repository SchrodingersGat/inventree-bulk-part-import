"""Bulk part importer tool for InvenTree"""

from django.core.validators import MaxValueValidator, MinValueValidator
from django.utils.translation import gettext_lazy as _
from plugin import InvenTreePlugin
from plugin.mixins import SettingsMixin, UrlsMixin, UserInterfaceMixin

from . import PLUGIN_VERSION
from .columns import parse_custom_columns
from .permissions import can_use_plugin, validate_group


class BulkPartImport(SettingsMixin, UrlsMixin, UserInterfaceMixin, InvenTreePlugin):
    """BulkPartImport - custom InvenTree plugin."""

    # Plugin metadata
    TITLE = "Bulk Part Import"
    NAME = "BulkPartImport"
    SLUG = "bulk-part-import"
    DESCRIPTION = "Bulk part importer tool for InvenTree"
    VERSION = PLUGIN_VERSION

    # Additional project information
    AUTHOR = "Oliver Walters"
    WEBSITE = "https://github.com/schrodingersgat/inventree-bulk-part-import"
    LICENSE = "MIT"

    MIN_VERSION = "1.7.0"

    # Plugin settings (from SettingsMixin)
    SETTINGS = {
        "ACCESS_GROUP": {
            "name": _("Access Group"),
            "description": _(
                "Only members of this group can import parts. Leave blank to allow all users"
            ),
            "model": "auth.group",
            "validator": validate_group,
            "default": "",
        },
        "MAX_ROWS": {
            "name": _("Maximum Rows"),
            "description": _("Maximum number of rows allowed in a workbook"),
            "validator": [int, MinValueValidator(1), MaxValueValidator(10000)],
            "default": 2000,
        },
        "CATEGORY_REQUIRED": {
            "name": _("Category Required"),
            "description": _("New parts cannot be imported without a category"),
            "validator": bool,
            "default": True,
        },
        "CUSTOM_COLUMNS": {
            "name": _("Additional Column Names"),
            "description": _(
                "Extra column names to recognise, e.g. Drawing Number = ipn; Vendor Code = sku"
            ),
            "validator": parse_custom_columns,
            "default": "",
        },
    }

    def setup_urls(self):
        """Return the URLs defined by this plugin."""
        from django.urls import path

        from .views import (
            ImportPartsView,
            ParseWorkbookView,
            PartImageView,
            PlanImportView,
            SelectCategoryView,
            SelectCompanyView,
        )

        return [
            path("parse/", ParseWorkbookView.as_view(), name="parse"),
            path("category/", SelectCategoryView.as_view(), name="category"),
            path("company/", SelectCompanyView.as_view(), name="company"),
            path("plan/", PlanImportView.as_view(), name="plan"),
            path("import/", ImportPartsView.as_view(), name="import"),
            path("image/", PartImageView.as_view(), name="image"),
        ]

    def get_ui_panels(self, request, context: dict, **kwargs):
        """Return the import panel, for the parts page and each part category page."""
        if context.get("target_model") != "partcategory":
            return []

        if not can_use_plugin(request.user, self):
            return []

        return [
            {
                "key": "bulk-part-import",
                "title": _("Part Import"),
                "description": _("Import parts from a workbook"),
                "icon": "ti:file-import:outline",
                "source": self.plugin_static_file("Panel.js:RenderBulkPartImportPanel"),
            }
        ]
