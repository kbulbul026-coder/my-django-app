from rest_framework.permissions import BasePermission, SAFE_METHODS

from rental.roles import can_view_rental, is_owner
from rental.services import get_tenant_profile


class IsOwnerRole(BasePermission):
    """Allow access only to owner/admin accounts (excluding View Only)."""

    message = 'Owner access required.'

    def has_permission(self, request, view):
        return is_owner(request.user)


class CanViewRentalRole(BasePermission):
    """Allow access to owner/admin and View Only accounts."""

    message = 'Management or View Only access required.'

    def has_permission(self, request, view):
        return can_view_rental(request.user)


class IsOwnerOrReadOnlyRental(BasePermission):
    """Allow read-only methods for View Only/Owner and write methods for Owner only."""

    message = 'Owner access required for this action.'

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return can_view_rental(request.user)
        return is_owner(request.user)


class IsTenantUser(BasePermission):
    """Allow access only to authenticated users linked to a Tenant profile."""

    message = 'No tenant profile linked to this account.'

    def has_permission(self, request, view):
        return get_tenant_profile(request.user) is not None
