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


class FrameAncestorsFromEnvironmentTests(SimpleTestCase):
    """CSP_FRAME_ANCESTORS can be set in the environment or .env."""

    def parse(self, value):
        from swirl_server.frame_sources import parse_frame_ancestors
        return parse_frame_ancestors(value)

    def test_unset_or_blank_means_nobody(self):
        for value in (None, "", "   "):
            self.assertEqual(self.parse(value), ["'none'"])

    def test_keywords_with_or_without_quotes(self):
        self.assertEqual(self.parse("self"), ["'self'"])
        self.assertEqual(self.parse("'self'"), ["'self'"])
        self.assertEqual(self.parse('"SELF"'), ["'self'"])
        self.assertEqual(self.parse("none"), ["'none'"])

    def test_origins_separated_by_commas_or_spaces(self):
        expected = ["'self'", DOC_ORIGIN, "https://portal.example.test:8443"]
        self.assertEqual(self.parse(f"self,{DOC_ORIGIN},https://portal.example.test:8443"), expected)
        self.assertEqual(self.parse(f"'self' {DOC_ORIGIN}  https://portal.example.test:8443"), expected)
        self.assertEqual(self.parse("https://*.example.test"), ["https://*.example.test"])
        self.assertEqual(self.parse("https:"), ["https:"])

    def test_none_wins_over_anything_else(self):
        self.assertEqual(self.parse(f"none,{DOC_ORIGIN}"), ["'none'"])

    def test_duplicates_are_dropped(self):
        self.assertEqual(self.parse(f"{DOC_ORIGIN},{DOC_ORIGIN}"), [DOC_ORIGIN])

    def test_a_malformed_entry_closes_framing(self):
        for value in (f"{DOC_ORIGIN}; script-src *", "https://a.example.test/path", "*", f"{DOC_ORIGIN},unsafe-inline'x"):
            with self.assertLogs("swirl_server.frame_sources", level="WARNING"):
                self.assertEqual(self.parse(value), ["'none'"], value)

    def test_line_breaks_never_reach_the_header(self):
        # Line breaks only separate entries; none survives into a source.
        sources = self.parse("https://a.example.test\r\nhttps://b.example.test")
        self.assertEqual(sources, ["https://a.example.test", "https://b.example.test"])
        self.assertFalse(any(c in source for source in sources for c in "\r\n ;"))

    def test_parsed_value_reaches_the_header(self):
        with override_settings(CSP_FRAME_ANCESTORS=self.parse(f"self,{DOC_ORIGIN}")):
            response = _answer()
        self.assertEqual(response["Content-Security-Policy"], f"frame-ancestors 'self' {DOC_ORIGIN}")
        self.assertNotIn("X-Frame-Options", response)

