from operator import attrgetter

from rest_framework import permissions


class IsOwnerOrStaffOrReadOnly(permissions.BasePermission):
    """
    Anyone may read, logged-in users may create, and only a record's owner
    or staff may change or delete it.

    The view names the owner in `owner_field`: "created_by", or a dotted path
    for records owned through a parent, such as "event.organizer".
    """

    def has_permission(self, request, view):
        # Runs on every request, before any record is loaded.
        if request.method in permissions.SAFE_METHODS:
            return True
        return request.user.is_authenticated

    def has_object_permission(self, request, view, obj):
        # Runs only when the view loads one record (`get_object()`): retrieve,
        # update and destroy. Never on list or create.
        if request.method in permissions.SAFE_METHODS:
            return True
        if request.user.is_staff:
            return True
        # Compare users, not ids: an ownerless record's owner is None.
        return attrgetter(view.owner_field)(obj) == request.user