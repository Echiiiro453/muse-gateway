"""Shared transport constraints for authenticated local maintenance scripts."""
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener


def require_local(url):
    parsed = urlsplit(url)
    if (parsed.scheme not in ("http", "https")
            or parsed.hostname not in ("127.0.0.1", "::1", "localhost")
            or parsed.username is not None or parsed.password is not None
            or parsed.query or parsed.fragment or "\\" in url
            or any(ord(c) <= 32 for c in url) or parsed.port == 0):
        raise ValueError("gateway URL must be loopback")
    return url


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def local_opener():
    return build_opener(ProxyHandler({}), _NoRedirect())
