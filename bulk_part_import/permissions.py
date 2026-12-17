"""Permission checks for the BulkPartImport plugin."""

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _
from InvenTree.permissions import OASTokenMixin, precalculated_roles
from plugin import registry
from rest_framework import permissions
from users.oauth2_scopes import get_granular_scope
from users.permissions import check_user_permission, check_user_role


def can_import_parts(user) -> bool:
    """Determine if a user can view parts, and either add or change them."""
    return check_user_role(user, "part", "view") and (
        check_user_role(user, "part", "add") or check_user_role(user, "part", "change")
    )


def validate_group(value) -> None:
    """Check that the value of the 'ACCESS_GROUP' setting is blank, or an existing group."""
    from django.contrib.auth.models import Group

    value = str(value or "").strip()

    if value and not (
        value.isdecimal() and Group.objects.filter(pk=int(value)).exists()
    ):
        raise ValidationError({"value": _("Select an existing group")})


def is_in_access_group(user, plugin) -> bool:
    """Determine if a user is a member of the group selected in the plugin settings.

    If no group is selected, this is true for every user. If the selected group no
    longer exists, it is false for every user until the setting is changed.
    """
    group = str(plugin.get_setting("ACCESS_GROUP") or "").strip()

    if not group:
        return True

    return group.isdecimal() and user.groups.filter(pk=int(group)).exists()


def can_use_plugin(user, plugin) -> bool:
    """Determine if a user has the required roles, and is in the selected group."""
    return can_import_parts(user) and is_in_access_group(user, plugin)


class PartImportPermission(OASTokenMixin, permissions.BasePermission):
    """Allow access to users who can import parts, and are in the selected group.

    The rule for roles is also applied to the scopes of an OAuth2 token.
    """

    def has_permission(self, request, view):
        """Check the roles and the group of the user."""
        user = request.user
        plugin = registry.get_plugin("bulk-part-import")

        return bool(
            plugin and user and user.is_authenticated and can_use_plugin(user, plugin)
        )

    def get_required_alternate_scopes(self, request, view):
        """Return the alternative sets of scopes for each request method."""
        view_scope = get_granular_scope("view", "part")

        return {
            "POST": [
                [view_scope, get_granular_scope("add", "part")],
                [view_scope, get_granular_scope("change", "part")],
            ]
        }


def check_request_permission(request, model, permission: str) -> bool:
    """Check a permission for a model which is not covered by the permission class.

    An OAuth2 token must also hold the scope for a role which includes the model.

    Arguments:
        request: The API request
        model: The model class, e.g. Company
        permission: The permission to check, e.g. 'view'
    """
    if not check_user_permission(request.user, model, permission):
        return False

    if not OASTokenMixin().is_oauth2ed(request):
        return True

    table = f"{model._meta.app_label}_{model._meta.model_name}"

    return any(
        request.auth.is_valid([get_granular_scope(permission, role)])
        for role in precalculated_roles.get(table, [])
    )
