from django.urls import URLPattern, URLResolver, get_resolver

# The session bootstrap runs before the browser has a CSRF cookie. Every other
# view must keep Django's CSRF protection.
CSRF_EXEMPT_ROUTES = {"start-session"}


def _routes(patterns, prefix=""):
    for pattern in patterns:
        route = prefix + str(pattern.pattern)
        if isinstance(pattern, URLResolver):
            yield from _routes(pattern.url_patterns, route)
        elif isinstance(pattern, URLPattern):
            yield route, pattern


def test_only_the_session_bootstrap_is_csrf_exempt():
    exempt = {
        pattern.name or route
        for route, pattern in _routes(get_resolver().url_patterns)
        if getattr(pattern.callback, "csrf_exempt", False)
    }

    assert exempt == CSRF_EXEMPT_ROUTES
