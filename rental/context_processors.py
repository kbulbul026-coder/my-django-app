from .roles import can_view_rental, is_owner, is_viewer


def rental_roles(request):
    """Expose owner and view-only role flags to templates."""
    user = getattr(request, 'user', None)
    return {
        'is_owner': is_owner(user),
        'is_viewer': is_viewer(user),
        'can_view_rental': can_view_rental(user),
    }
