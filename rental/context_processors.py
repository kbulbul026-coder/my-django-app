from django.conf import settings

from .roles import can_view_rental, is_owner, is_viewer


def rental_roles(request):
    """Expose owner/view-only role flags and public APK download URL to templates."""
    user = getattr(request, 'user', None)
    return {
        'is_owner': is_owner(user),
        'is_viewer': is_viewer(user),
        'can_view_rental': can_view_rental(user),
        'flutter_apk_url': getattr(settings, 'FLUTTER_APK_URL', ''),
    }
