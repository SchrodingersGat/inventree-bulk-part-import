"""API serializers for the BulkPartImport plugin."""

from django.utils.translation import gettext_lazy as _
from rest_framework import serializers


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
