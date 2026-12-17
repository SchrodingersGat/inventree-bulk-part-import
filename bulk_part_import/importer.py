"""Save the parts which the user has approved."""

import traceback
from typing import Any

import structlog
from company.models import Company, ManufacturerPart, SupplierPart
from company.serializers import (
    CompanySerializer,
    ManufacturerPartSerializer,
    SupplierPartSerializer,
)
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.utils.translation import gettext_lazy as _
from InvenTree.tasks import batch_offload_tasks
from part.models import Part
from part.serializers import PartSerializer
from plugin.base.event.events import batch_events
from plugin.models import PluginConfig
from rest_framework.exceptions import ValidationError

from .plan import ImportPlanner, PlannedPart

logger = structlog.get_logger("inventree")


def collect_messages(detail: Any) -> list[str]:
    """Collect every message from a (possibly nested) validation error."""
    if isinstance(detail, dict):
        detail = list(detail.values())

    if isinstance(detail, (list, tuple)):
        return [message for item in detail for message in collect_messages(item)]

    return [str(detail)]


class PartImporter:
    """Import parts one at a time, so that a failure does not affect the others.

    Arguments:
        request: The API request. New parts are recorded against this user.
        rows: The workbook rows for the parts to import
        options: The other arguments for the ImportPlanner
    """

    def __init__(self, request, rows: list[dict], options: dict[str, Any]):
        """Find the rows which belong to each part."""
        self.context = {"request": request}
        self.options = options
        self.rows = {
            item.key: item.rows for item in ImportPlanner(rows, **options).group_rows()
        }

    def run(self, approved: list[dict]) -> list[dict[str, Any]]:
        """Import each part which was approved by the user."""
        return [self.import_part(**entry) for entry in approved]

    def import_part(self, key: str, fingerprint: str) -> dict[str, Any]:
        """Import a single part. Either everything is saved for this part, or nothing.

        The plan is calculated again here. Nothing is saved if it does not match the
        fingerprint, as it is no longer what the user approved.
        """
        result = {"key": key, "status": "failed", "part": None, "message": ""}

        try:
            # Background tasks are queued together, or discarded if the part fails
            with transaction.atomic(), batch_events(), batch_offload_tasks():
                return {**result, **self.save_approved(key, fingerprint)}
        except ValidationError as exc:
            message = " ".join(collect_messages(exc.detail))
        except DjangoValidationError as exc:
            message = " ".join(exc.messages)
        except IntegrityError:
            message = _("This conflicts with an existing record")
        except Exception as exc:  # noqa: BLE001
            # The error message may contain workbook data, so it is not logged
            logger.error(
                "Failed to import part",
                error=type(exc).__name__,
                traceback="".join(traceback.format_tb(exc.__traceback__)),
            )
            message = _("An unexpected error occurred. Refer to the server log.")

        return {**result, "message": str(message)}

    def save_approved(self, key: str, fingerprint: str) -> dict[str, Any]:
        """Check that the plan has not changed, and save it."""
        # Imports wait for each other, so that a repeated request cannot
        # create the same part or company twice
        list(PluginConfig.objects.select_for_update().filter(key="bulk-part-import"))

        if key not in self.rows:
            return {"status": "changed", "message": str(_("The part was not found"))}

        planner = ImportPlanner(self.rows[key], **self.options)
        plan = planner.build()["parts"][0]
        item = planner.parts[0]

        # A part with the same IPN but a different name is not what was approved
        same_part = all(problem["code"] != "not_updated" for problem in item.problems)

        # This is also the result if a finished import is sent again
        if item.status == "ready" and item.action == "none" and same_part:
            return {"status": "unchanged", "part": item.part.pk}

        if item.status != "ready" or plan["fingerprint"] != fingerprint:
            return {
                "status": "changed",
                "message": str(
                    _("This is different to what was approved. Check the part again.")
                ),
            }

        part = self.save_item(planner, item)

        return {
            "status": "created" if item.action == "create" else "updated",
            "part": part.pk,
        }

    def save(self, serializer_class, data: dict, instance=None):
        """Save a record using the InvenTree serializer, so that its rules apply."""
        serializer = serializer_class(
            instance, data=data, partial=instance is not None, context=self.context
        )
        serializer.is_valid(raise_exception=True)
        return serializer.save()

    def save_item(self, planner: ImportPlanner, item: PlannedPart) -> Part:
        """Save a part, and its manufacturer and supplier parts."""
        companies = {
            key: self.save_company(planner.companies[key])
            for key in {
                entry["company"]
                for entry in item.manufacturer_parts + item.supplier_parts
            }
        }

        part = item.part

        if part is None:
            part = self.save(PartSerializer, item.values)
        elif item.changes:
            changes = {change["field"]: change["new"] for change in item.changes}
            part = self.save(PartSerializer, changes, part)

        manufacturer_parts = {}

        for entry in item.manufacturer_parts:
            if entry["action"] == "create":
                record = self.save(
                    ManufacturerPartSerializer,
                    {
                        "part": part.pk,
                        "manufacturer": companies[entry["company"]],
                        "MPN": entry["MPN"],
                    },
                )
            else:
                record = ManufacturerPart.objects.get(pk=entry["pk"])

            manufacturer_parts[entry["company"], entry["MPN"]] = record.pk

        for entry in item.supplier_parts:
            link = manufacturer_parts.get((entry["manufacturer"], entry["MPN"]))

            if entry["action"] == "create":
                data = {
                    "part": part.pk,
                    "supplier": companies[entry["company"]],
                    "SKU": entry["SKU"],
                }
                if link:
                    data["manufacturer_part"] = link

                self.save(SupplierPartSerializer, data)
            elif entry["action"] == "link":
                self.save(
                    SupplierPartSerializer,
                    {"manufacturer_part": link},
                    SupplierPart.objects.get(pk=entry["pk"]),
                )

        return part

    def save_company(self, entry: dict) -> int:
        """Create or update a company if required, and return its ID."""
        if entry["action"] == "create":
            data = {
                "name": entry["name"],
                "is_manufacturer": "manufacturer" in entry["roles"],
                "is_supplier": "supplier" in entry["roles"],
                "is_customer": False,
            }
            return self.save(CompanySerializer, data).pk

        pk = entry["company"]["pk"]

        if entry["new_roles"]:
            data = {f"is_{role}": True for role in entry["new_roles"]}
            self.save(CompanySerializer, data, Company.objects.get(pk=pk))

        return pk
