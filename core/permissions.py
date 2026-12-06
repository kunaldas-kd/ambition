"""Role-based access control decorators and view mixins for AMBITION."""
from functools import wraps
from urllib.parse import quote

from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.urls import reverse

from accounts.models import User

STAFF_ROLES = {
    User.Role.SUPER_ADMIN,
    User.Role.ADMIN,
    User.Role.CONTENT_MANAGER,
    User.Role.MARKETING_MANAGER,
}


def user_has_role(user, allowed_roles: set[str]) -> bool:
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser or user.role == User.Role.SUPER_ADMIN:
        return True
    return user.role in allowed_roles


def _login_route_for_roles(role_set: set[str]) -> str:
    if User.Role.STUDENT not in role_set:
        return "accounts:admin_login"
    return "accounts:login"


def role_required(*allowed_roles: str):
    """Decorator enforcing backend role checks and directing unauthenticated users to the matching portal login."""
    role_set = set(allowed_roles)
    login_route = _login_route_for_roles(role_set)

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                login_url = reverse(login_route)
                next_param = quote(request.get_full_path())
                return redirect(f"{login_url}?next={next_param}")
            if not user_has_role(request.user, role_set):
                raise PermissionDenied("You do not have permission to access this resource.")
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator


class RoleRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """CBV mixin enforcing role membership."""

    allowed_roles: set[str] = set()

    def test_func(self) -> bool:
        return user_has_role(self.request.user, set(self.allowed_roles))
