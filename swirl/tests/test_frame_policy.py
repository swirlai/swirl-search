"""Every response says who may frame SWIRL, static files included."""

from django.conf import settings
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, override_settings

from swirl.frame_policy import FrameAncestorsMiddleware

DOC_ORIGIN = "https://docs.example.test"


def _answer(response=None):
    """Run the middleware around a view that returns ``response``."""
    response = response if response is not None else HttpResponse("ok")
    return FrameAncestorsMiddleware(lambda request: response)(RequestFactory().get("/galaxy/index.html"))


class DefaultPolicyTests(SimpleTestCase):
    def test_default_setting_lets_nobody_frame_swirl(self):
        self.assertEqual(settings.CSP_FRAME_ANCESTORS, ["'none'"])

    def test_response_without_any_frame_header_gets_both(self):
        # What WhiteNoise hands back for a static file: no frame header at all.
        response = _answer()
        self.assertEqual(response["Content-Security-Policy"], "frame-ancestors 'none'")
        self.assertEqual(response["X-Frame-Options"], "DENY")

    def test_runs_outside_whitenoise(self):
        order = settings.MIDDLEWARE
        self.assertLess(
            order.index("swirl.frame_policy.FrameAncestorsMiddleware"),
            order.index("whitenoise.middleware.WhiteNoiseMiddleware"),
        )

    def test_an_existing_policy_keeps_its_other_directives(self):
        inner = HttpResponse("ok")
        inner["Content-Security-Policy"] = "default-src 'self'"
        response = _answer(inner)
        self.assertEqual(response["Content-Security-Policy"], "default-src 'self'; frame-ancestors 'none'")

    def test_an_existing_frame_directive_is_left_alone(self):
        inner = HttpResponse("ok")
        inner["Content-Security-Policy"] = "frame-ancestors 'self'"
        self.assertEqual(_answer(inner)["Content-Security-Policy"], "frame-ancestors 'self'")

    @override_settings(CSP_FRAME_ANCESTORS=[])
    def test_an_empty_setting_means_nobody(self):
        self.assertEqual(_answer()["Content-Security-Policy"], "frame-ancestors 'none'")

    @override_settings(CSP_FRAME_ANCESTORS=["'none'", DOC_ORIGIN])
    def test_none_is_not_combined_with_an_origin(self):
        response = _answer()
        self.assertEqual(response["Content-Security-Policy"], "frame-ancestors 'none'")
        self.assertEqual(response["X-Frame-Options"], "DENY")


@override_settings(CSP_FRAME_ANCESTORS=["'self'", DOC_ORIGIN])
class NamedOriginPolicyTests(SimpleTestCase):
    def test_only_the_named_origins_may_frame(self):
        response = _answer()
        self.assertEqual(response["Content-Security-Policy"], f"frame-ancestors 'self' {DOC_ORIGIN}")

    def test_the_older_header_is_removed_so_the_directive_decides(self):
        # X-Frame-Options cannot name another origin; left as DENY it would
        # contradict the directive.
        inner = HttpResponse("ok")
        inner["X-Frame-Options"] = "DENY"
        self.assertNotIn("X-Frame-Options", _answer(inner))
