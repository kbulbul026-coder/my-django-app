VIEW_ONLY_GROUP_NAME = 'View Only'


def is_viewer(user):
    """Return True if user belongs to the read-only 'View Only' group."""
    if not user or not user.is_authenticated or user.is_superuser:
        return False
    cached = getattr(user, '_cached_is_viewer', None)
    if cached is None:
        cached = user.groups.filter(name=VIEW_ONLY_GROUP_NAME).exists()
        user._cached_is_viewer = cached
    return cached


def is_owner(user):
    """Return True for full owner/admin accounts (excluding View Only users)."""
    return bool(
        user
        and user.is_authenticated
        and (user.is_staff or user.is_superuser)
        and not is_viewer(user)
    )


def can_view_rental(user):
    """Return True if user can view management dashboards and read-only pages."""
    return is_owner(user) or is_viewer(user)
