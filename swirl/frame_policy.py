"""Which sites may show SWIRL inside a frame.

Django's XFrameOptionsMiddleware only sees responses that reach it. Static
files, the Galaxy page among them, are answered earlier by WhiteNoise and left
without any frame header. This middleware sits outside WhiteNoise, so every
response carries the policy.

The policy is settings.CSP_FRAME_ANCESTORS, sent as the frame-ancestors
directive of Content-Security-Policy:

- ``'none'`` (the default): nobody may frame SWIRL. X-Frame-Options: DENY is
  sent as well, for anything that does not read the directive.
- a list of origins: only those may. The older X-Frame-Options header cannot
  name another origin, so it is removed and the directive decides.
"""

from django.conf import settings

CSP_HEADER = "Content-Security-Policy"
XFO_HEADER = "X-Frame-Options"
NOBODY = ["'none'"]


def frame_ancestors():
    sources = list(getattr(settings, "CSP_FRAME_ANCESTORS", None) or NOBODY)
    # 'none' cannot be combined with anything else.
    if "'none'" in sources:
        return NOBODY
    return sources


class FrameAncestorsMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        sources = frame_ancestors()
        directive = "frame-ancestors " + " ".join(sources)

        existing = response.get(CSP_HEADER, "")
        if "frame-ancestors" not in existing:
            response[CSP_HEADER] = f"{existing.rstrip('; ')}; {directive}" if existing.strip() else directive

        if sources == NOBODY:
            response[XFO_HEADER] = "DENY"
        elif XFO_HEADER in response:
            del response[XFO_HEADER]
        return response
