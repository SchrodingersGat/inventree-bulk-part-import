"""API views for the BulkPartImport plugin."""

from common.settings import get_global_setting
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema
from plugin import registry
from rest_framework.exceptions import ValidationError
from rest_framework.generics import GenericAPIView
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from .columns import parse_custom_columns
from .parse import parse_workbook
from .permissions import PartImportPermission
from .serializers import ParseRequestSerializer, ParseResponseSerializer
from .workbook import WorkbookError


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
        max_size = int(get_global_setting("INVENTREE_UPLOAD_MAX_SIZE", create=False))

        # Check the size before the file is read into memory
        if file.size > max_size * 1024 * 1024:
            raise ValidationError({
                "file": _("The file is larger than the upload limit of %(limit)s MB")
                % {"limit": max_size}
            })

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
