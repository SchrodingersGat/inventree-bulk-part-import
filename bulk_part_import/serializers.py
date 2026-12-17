"""API serializers for the BulkPartImport plugin."""

from company.models import Company
from django.core.validators import FileExtensionValidator
from django.utils.translation import gettext_lazy as _
from part.models import PartCategory
from rest_framework import serializers

from .columns import FIELDS

# Image types which can be displayed by a browser. SVG files can contain scripts.
IMAGE_EXTENSIONS = ["png", "jpg", "jpeg", "gif", "webp", "bmp"]
IMAGE_FORMATS = ["PNG", "JPEG", "GIF", "WEBP", "BMP"]

# Larger images use too much memory when the thumbnails are created
MAX_IMAGE_PIXELS = 90_000_000


class ParseRequestSerializer(serializers.Serializer):
    """Request to read a workbook."""

    file = serializers.FileField(
        label=_("Workbook"), help_text=_("CSV, XLS or XLSX file")
    )


class FieldSerializer(serializers.Serializer):
    """A field which can be imported."""

    key = serializers.CharField()
    label = serializers.CharField()
    identifier = serializers.BooleanField(
        help_text=_("The field identifies a record, so must match exactly")
    )


class ColumnSerializer(serializers.Serializer):
    """A column in the workbook."""

    index = serializers.IntegerField()
    header = serializers.CharField(allow_blank=True)
    field = serializers.CharField(allow_null=True)
    converted_lines = serializers.ListField(child=serializers.IntegerField())


class RowSerializer(serializers.Serializer):
    """A row in the workbook, with one value for each column."""

    line = serializers.IntegerField()
    values = serializers.ListField(child=serializers.CharField(allow_blank=True))


class WarningSerializer(serializers.Serializer):
    """A problem which does not prevent the workbook from being read."""

    code = serializers.CharField()
    message = serializers.CharField()
    column = serializers.IntegerField(allow_null=True)
    lines = serializers.ListField(child=serializers.IntegerField())


class ParseResponseSerializer(serializers.Serializer):
    """The contents of a workbook."""

    filename = serializers.CharField()
    sheet = serializers.CharField(allow_blank=True)
    columns = ColumnSerializer(many=True)
    rows = RowSerializer(many=True)
    warnings = WarningSerializer(many=True)

    def get_fields(self):
        """Add the 'fields' entry, which cannot be declared as a class attribute."""
        return {**super().get_fields(), "fields": FieldSerializer(many=True)}


class PlanRowSerializer(serializers.Serializer):
    """A row to import, with the text for each field."""

    line = serializers.IntegerField(min_value=1)
    data = serializers.DictField(
        child=serializers.CharField(allow_blank=True, max_length=5000)
    )

    def validate_data(self, data):
        """Check that only known fields are provided."""
        if unknown := set(data) - set(FIELDS):
            raise serializers.ValidationError(
                _("Unknown fields: %(fields)s") % {"fields": ", ".join(sorted(unknown))}
            )

        return data


class PartDecisionSerializer(serializers.Serializer):
    """A decision made by the user, for a single part."""

    key = serializers.CharField()
    action = serializers.ChoiceField(choices=["update", "create", "skip"])
    part = serializers.IntegerField(required=False, allow_null=True)


class CompanyDecisionSerializer(serializers.Serializer):
    """A decision made by the user, for a single company."""

    key = serializers.CharField()
    action = serializers.ChoiceField(choices=["use", "create", "skip"])
    company = serializers.IntegerField(required=False, allow_null=True)
    roles = serializers.ListField(
        child=serializers.ChoiceField(choices=["manufacturer", "supplier"]),
        required=False,
        help_text=_("Every role of a new company, across the whole workbook"),
    )


class CategorySerializer(serializers.Serializer):
    """The category to use for new parts."""

    category = serializers.PrimaryKeyRelatedField(
        queryset=PartCategory.objects.all(),
        required=False,
        allow_null=True,
        default=None,
        label=_("Category for new parts"),
        help_text=_("Used for each row which has no category"),
    )

    def validate_category(self, category):
        """A structural category cannot contain parts."""
        if category and category.structural:
            raise serializers.ValidationError(
                _("A structural category cannot contain parts")
            )

        return category


class CompanySerializer(serializers.Serializer):
    """An existing company, to use in place of a name from the workbook."""

    company = serializers.PrimaryKeyRelatedField(
        queryset=Company.objects.all(),
        label=_("Company"),
        help_text=_("Existing company to use instead"),
    )


class PlanRequestSerializer(CategorySerializer):
    """Request to work out what an import would do."""

    rows = PlanRowSerializer(many=True, allow_empty=False)
    manufacturers = serializers.BooleanField(default=True)
    suppliers = serializers.BooleanField(default=True)
    part_decisions = PartDecisionSerializer(many=True, required=False)
    company_decisions = CompanyDecisionSerializer(many=True, required=False)

    def validate_rows(self, rows):
        """Check that each line is only provided once."""
        if len({row["line"] for row in rows}) != len(rows):
            raise serializers.ValidationError(_("Each line number must be unique"))

        return rows


class ApprovedPartSerializer(serializers.Serializer):
    """A part which was approved by the user."""

    key = serializers.CharField()
    fingerprint = serializers.CharField()


class ImportRequestSerializer(PlanRequestSerializer):
    """Request to import parts which were approved by the user."""

    # Each request must finish before the server times out
    MAX_PARTS = 25

    approved = serializers.ListField(
        child=ApprovedPartSerializer(), allow_empty=False, max_length=MAX_PARTS
    )

    def validate_approved(self, approved):
        """Check that each part is only provided once."""
        if len({entry["key"] for entry in approved}) != len(approved):
            raise serializers.ValidationError(_("Each part must be unique"))

        return approved


class PartImageSerializer(serializers.Serializer):
    """An image to add to a part which has no image."""

    part = serializers.IntegerField(min_value=1)
    image = serializers.ImageField(
        validators=[FileExtensionValidator(IMAGE_EXTENSIONS)],
        help_text=_("PNG, JPEG, GIF, WebP or BMP file"),
    )

    def validate_image(self, file):
        """Check the actual content, as the file name could be misleading."""
        if file.image.format not in IMAGE_FORMATS:
            raise serializers.ValidationError(_("This type of image is not supported"))

        if file.image.width * file.image.height > MAX_IMAGE_PIXELS:
            raise serializers.ValidationError(_("The image dimensions are too large"))

        return file
