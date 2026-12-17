"""API views for the BulkPartImport plugin."""

from common.settings import get_global_setting
from company.models import Company
from django.db import transaction
from django.utils.translation import gettext_lazy as _
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from part.models import Part
from part.serializers import PartThumbSerializerUpdate
from plugin import registry
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.generics import GenericAPIView
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.response import Response

from .columns import parse_custom_columns
from .importer import PartImporter
from .parse import parse_workbook
from .permissions import PartImportPermission, check_request_permission
from .plan import ImportPlanner, get_image_status
from .serializers import (
    CategorySerializer,
    CompanySerializer,
    ImportRequestSerializer,
    ParseRequestSerializer,
    ParseResponseSerializer,
    PartImageSerializer,
    PlanRequestSerializer,
)
from .workbook import WorkbookError


def get_max_upload_size() -> int:
    """Return the maximum size of an uploaded file, in MB."""
    return int(get_global_setting("INVENTREE_UPLOAD_MAX_SIZE", create=False))


def check_file_size(name: str, file) -> None:
    """Check the size of an uploaded file, before it is read into memory."""
    max_size = get_max_upload_size()

    if getattr(file, "size", 0) > max_size * 1024 * 1024:
        raise ValidationError({
            name: _("The file is larger than the upload limit of %(limit)s MB")
            % {"limit": max_size}
        })


class ParseWorkbookView(GenericAPIView):
    """Read a workbook, and return its contents.

    The workbook is not stored, and no changes are made to the database.
    """

    permission_classes = [PartImportPermission]
    parser_classes = [MultiPartParser]
    serializer_class = ParseRequestSerializer

    @extend_schema(responses={200: ParseResponseSerializer})
    def post(self, request, *args, **kwargs):
        """Read the uploaded workbook."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        file = serializer.validated_data["file"]
        check_file_size("file", file)

        plugin = registry.get_plugin("bulk-part-import")

        try:
            result = parse_workbook(
                file.read(),
                file.name,
                max_rows=int(plugin.get_setting("MAX_ROWS")),
                custom_columns=parse_custom_columns(
                    plugin.get_setting("CUSTOM_COLUMNS")
                ),
            )
        except WorkbookError as exc:
            raise ValidationError({"file": exc.args[0]})

        return Response(result)


class SelectCategoryView(GenericAPIView):
    """Check the category which is selected for new parts.

    This provides the category form in the panel. No changes are made to the database.
    """

    permission_classes = [PartImportPermission]
    parser_classes = [JSONParser]
    serializer_class = CategorySerializer

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def post(self, request, *args, **kwargs):
        """Return the details of the selected category."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        category = serializer.validated_data["category"]

        return Response({
            "category": {"pk": category.pk, "pathstring": category.pathstring}
            if category
            else None
        })


class SelectCompanyView(GenericAPIView):
    """Check the existing company which is selected in place of a workbook name.

    This provides the company form in the panel. No changes are made to the database.
    """

    permission_classes = [PartImportPermission]
    parser_classes = [JSONParser]
    serializer_class = CompanySerializer

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def post(self, request, *args, **kwargs):
        """Return the details of the selected company."""
        # Check this first, so that the response does not reveal which companies exist
        if not check_request_permission(request, Company, "view"):
            raise PermissionDenied(_("You do not have permission to view companies"))

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        company = serializer.validated_data["company"]

        return Response({"company": {"pk": company.pk, "name": company.name}})


class PlanImportView(GenericAPIView):
    """Compare rows with the existing records, and return what an import would do.

    No changes are made to the database.
    """

    permission_classes = [PartImportPermission]
    parser_classes = [JSONParser]
    serializer_class = PlanRequestSerializer

    def validate_request(self, request) -> dict:
        """Check the request, and return the validated data."""
        plugin = registry.get_plugin("bulk-part-import")
        max_rows = int(plugin.get_setting("MAX_ROWS"))
        rows = request.data.get("rows") if isinstance(request.data, dict) else None

        # Check this first, to avoid validating a huge number of rows
        if isinstance(rows, list) and len(rows) > max_rows:
            raise ValidationError({
                "rows": _("There are more than %(limit)s rows") % {"limit": max_rows}
            })

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        return serializer.validated_data

    def get_options(self, request, data: dict) -> dict:
        """Return the options for the import planner."""
        plugin = registry.get_plugin("bulk-part-import")

        return {
            "can": lambda model, permission: check_request_permission(
                request, model, permission
            ),
            "category": data["category"],
            "category_required": plugin.get_setting("CATEGORY_REQUIRED"),
            "manufacturers": data["manufacturers"],
            "suppliers": data["suppliers"],
            "part_decisions": {d["key"]: d for d in data.get("part_decisions", [])},
            "company_decisions": {
                d["key"]: d for d in data.get("company_decisions", [])
            },
        }

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def post(self, request, *args, **kwargs):
        """Plan the import."""
        data = self.validate_request(request)
        planner = ImportPlanner(data["rows"], **self.get_options(request, data))

        return Response({
            **planner.build(),
            "max_upload_size": get_max_upload_size(),
        })


class ImportPartsView(PlanImportView):
    """Save the parts which were approved by the user.

    Each part is saved separately, and the response contains a result for each.
    """

    serializer_class = ImportRequestSerializer

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def post(self, request, *args, **kwargs):
        """Import the approved parts."""
        data = self.validate_request(request)
        importer = PartImporter(request, data["rows"], self.get_options(request, data))

        return Response({"results": importer.run(data["approved"])})


class PartImageView(GenericAPIView):
    """Add an image to a part which was imported. An existing image is never replaced."""

    permission_classes = [PartImportPermission]
    parser_classes = [MultiPartParser]
    serializer_class = PartImageSerializer

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def post(self, request, *args, **kwargs):
        """Save the image."""
        if not check_request_permission(request, Part, "change"):
            raise PermissionDenied(_("You do not have permission to edit parts"))

        check_file_size("image", request.data.get("image"))

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        with transaction.atomic():
            # If a request is repeated, the second one waits for the first
            part = (
                Part.objects.select_for_update(of=("self",))
                .filter(pk=data["part"])
                .first()
            )

            if not part:
                raise NotFound(_("The part was not found"))

            status = get_image_status(part)

            if status == "none":
                # The content was read when it was checked
                data["image"].seek(0)
                update = PartThumbSerializerUpdate(part, data={"image": data["image"]})
                update.is_valid(raise_exception=True)
                update.save()
                status = "saved"

        return Response({"status": status})
