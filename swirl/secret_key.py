"""
Notice when SWIRL runs on the SECRET_KEY from the .env templates.

The ``.env*`` template files carry a Django ``SECRET_KEY`` so that a fresh
checkout and the container image start without any set-up.  That key is the
same in every copy of SWIRL.  Django signs with it (password-reset links,
the hash that ties a session to its account's password, signed cookies), so
an installation should have its own.

``install.sh`` writes a fresh key into the ``.env`` it creates.  For an
installation that still runs on the template key, a warning is logged once
per process at start-up.  Nothing else changes: SWIRL starts as before.
"""
import logging

from django.conf import settings

logger = logging.getLogger(__name__)

# Django's own marker for a key that was generated as a placeholder; the key
# in the .env template files carries it.
SHIPPED_PREFIX = 'django-insecure-'

GENERATE = "python -c 'import secrets; print(secrets.token_urlsafe(50))'"

SHIPPED_SECRET_KEY_WARNING = (
    "SWIRL is running with the SECRET_KEY that ships in the .env templates. It "
    "is the same in every copy of SWIRL. Set SECRET_KEY to a "
    "value of your own, in .env or in the environment, the same for every "
    f"SWIRL process of this installation. To generate one: {GENERATE} . "
    "Changing the key signs everyone out once and ends password-reset links "
    "that are still open."
)

_warned = False


def uses_shipped_secret_key() -> bool:
    key = getattr(settings, 'SECRET_KEY', '') or ''
    return isinstance(key, str) and key.startswith(SHIPPED_PREFIX)


def warn_if_shipped_secret_key() -> bool:
    """Log the warning once per process; True when it applies."""
    global _warned
    if not uses_shipped_secret_key():
        return False
    if not _warned:
        _warned = True
        logger.warning(SHIPPED_SECRET_KEY_WARNING)
    return True


def reset_warning():
    """Test hook."""
    global _warned
    _warned = False
