"""Sign-in, sessions, roles and device tokens.

Routers use these dependencies:

    user: User = Depends(current_user)                # any signed-in person
    user: User = Depends(require_role("student"))     # 403 `wrong_role` for other roles
    device: Device = Depends(require_device)          # the extension's bearer token

The CSRF check is installed for the whole app (`csrf.csrf_guard`); a router does nothing for it.
"""

from app.auth.dependencies import current_user, require_device, require_role

__all__ = ["current_user", "require_device", "require_role"]
