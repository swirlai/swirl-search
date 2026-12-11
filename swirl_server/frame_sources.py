"""Reads CSP_FRAME_ANCESTORS from the environment for settings.py.

The value names who may show SWIRL in a frame: 'none' (the default), 'self',
and origins such as https://portal.example.com, separated by commas or spaces.
The keywords may be written with or without their quotes, because a .env file
or a shell often removes them.

Kept free of Django imports so that settings.py can use it while it loads.
"""

import logging
import re

logger = logging.getLogger(__name__)

NOBODY = ["'none'"]
KEYWORDS = {"none": "'none'", "self": "'self'"}
# scheme://host[:port], a bare host, or a wildcard host. No path, no spaces,
# and none of the characters that would end the directive or the header.
_ORIGIN = re.compile(r"^(?:[a-z][a-z0-9+.-]*://)?(?:\*\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*(?::(?:\d{1,5}|\*))?$", re.IGNORECASE)
_SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:$", re.IGNORECASE)


def parse_frame_ancestors(value):
    """Return the list for settings.CSP_FRAME_ANCESTORS.

    An unset or blank value gives the default, nobody. A value with an entry
    that is not a keyword, an origin or a scheme also gives nobody, with a
    warning: a setting with a mistake in it must not open framing.
    """
    if value is None or not str(value).strip():
        return list(NOBODY)
    sources = []
    for raw in re.split(r"[,\s]+", str(value).strip()):
        token = raw.strip().strip("'\"")
        if not token:
            continue
        keyword = KEYWORDS.get(token.lower())
        if keyword:
            source = keyword
        elif _ORIGIN.match(token) or _SCHEME.match(token):
            source = token
        else:
            logger.warning(
                "CSP_FRAME_ANCESTORS has an entry that is not 'self', 'none' or an origin: %r. "
                "Nobody may frame SWIRL until it is corrected.", raw)
            return list(NOBODY)
        if source not in sources:
            sources.append(source)
    if not sources or "'none'" in sources:
        return list(NOBODY)
    return sources
