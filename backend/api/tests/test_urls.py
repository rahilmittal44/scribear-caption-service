from django.urls import URLPattern, URLResolver, get_resolver


def _patterns(patterns):
    for pattern in patterns:
        if isinstance(pattern, URLResolver):
            yield from _patterns(pattern.url_patterns)
        elif isinstance(pattern, URLPattern):
            yield pattern


def test_no_route_skips_csrf_protection():
    # The submission form is the only state-changing request, and it carries
    # Django's CSRF token. A route marked csrf_exempt would let another site
    # submit on a visitor's behalf.
    assert not [
        pattern.name
        for pattern in _patterns(get_resolver().url_patterns)
        if getattr(pattern.callback, "csrf_exempt", False)
    ]
