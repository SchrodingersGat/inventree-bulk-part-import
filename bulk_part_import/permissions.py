"""Permission checks for the BulkPartImport plugin."""

from InvenTree.permissions import OASTokenMixin
from rest_framework import permissions
from users.oauth2_scopes import get_granular_scope
from users.permissions import check_user_role


def can_import_parts(user) -> bool:
    """Determine if a user can view parts, and either add or change them."""
    return check_user_role(user, "part", "view") and (
        check_user_role(user, "part", "add") or check_user_role(user, "part", "change")
    )


class PartImportPermission(OASTokenMixin, permissions.BasePermission):
    """Allow access to users who can import parts.

    The same rule is applied to the scopes of an OAuth2 token.
    """

    def has_permission(self, request, view):
        """Check the roles of the user."""
        user = request.user
        return bool(user and user.is_authenticated and can_import_parts(user))

    def get_required_alternate_scopes(self, request, view):
        """Return the alternative sets of scopes for each request method."""
        view_scope = get_granular_scope("view", "part")

        return {
            "POST": [
                [view_scope, get_granular_scope("add", "part")],
                [view_scope, get_granular_scope("change", "part")],
            ]
        }
