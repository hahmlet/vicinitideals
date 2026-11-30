"""Who may change the factory pages.

One account edits (``settings.factory_editor_email``; DECISIONS O-pages: Steph's
own account only, for now). Every other signed-in account may look, read-only.
The address lives in that one setting and nowhere else.
"""

from __future__ import annotations

from app.config import settings
from app.models.org import User


def is_editor(user: User | None) -> bool:
    """True only for the editor's own active, verified account."""
    want = (settings.factory_editor_email or "").strip().lower()
    if user is None or not want or not getattr(user, "is_active", False):
        return False
    if getattr(user, "email_verified", True) is False:
        return False
    return (user.email or "").strip().lower() == want
