"""The one way an eval runner sends a request that carries the API key: no redirect is followed.

urllib re-sends every header to wherever a redirect points, `Authorization` included, so a 3xx from
the API host would hand the key to another one (sota-python rules/05: redirects off for a credentialed
call, even to a fixed host). A 3xx raises HTTPError here instead, which every caller already handles.
"""
import urllib.request


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def urlopen(req, timeout):
    return _OPENER.open(req, timeout=timeout)
