"""Bounded extraction of visible, same-origin links from fetched HTML.

The caller has already fetched and validated ``base_url``. This module only
parses the supplied string: it never downloads anything, resolves DNS, or
trusts a document ``<base>`` element.
"""
import re
import unicodedata
from html.parser import HTMLParser
from urllib.parse import unquote, urljoin, urlsplit, urlunsplit

from .web_input import citation_url

_MAX_HTML_CHARS = 1_048_576
_MAX_TAGS = 20_000
_MAX_ANCHORS = 2_000
_MAX_LINKS = 100
_MAX_HREF_CHARS = 2_048
_MAX_TEXT_CHARS = 200
_MAX_RAW_TEXT_CHARS = 1_024
_HIDDEN_TAGS = frozenset(
    "head iframe noscript object script style svg template textarea title xmp".split())
_VOID_TAGS = frozenset(
    "area base br col embed hr img input link meta param source track wbr".split())
_HIDDEN_CLASSES = frozenset({"d-none", "hidden", "invisible", "sr-only", "visually-hidden"})
_SENSITIVE_SEGMENTS = frozenset("""
    account accounts admin administrator auth authenticate authentication
    authorize authorization callback confirm credential credentials dashboard
    invite invites login logout oauth password passwords passwd private
    reset secret secrets session sessions settings share shared sign signed signin
    sign-in signout sign-out signup sign-up token tokens verification verify
    wp-admin wp-login""".split())
_HOST_RE = re.compile(r"(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63}")
_HIDDEN_STYLE_RE = re.compile(
    r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*(?:hidden|collapse)"
    r"|content-visibility\s*:\s*hidden"
    r"|font-size\s*:\s*0(?:\.0+)?(?:px|pt|em|rem|%)?(?=\s*(?:!important)?\s*(?:;|$))"
    r"|opacity\s*:\s*0(?:\.0+)?(?=\s*(?:!important)?\s*(?:;|$)))\b", re.I)
_INVISIBLE_CHARS_RE = re.compile("[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")


class _LimitReached(Exception):
    """Internal stop signal once a processing bound is reached."""


def _base_parts(base_url):
    """Return (canonical base for urljoin, host) or None.

    ``base_url`` is documented as already validated; this recheck only keeps
    the extractor safe if a caller passes something else. A query on the
    base is dropped (it never affects path resolution for the hrefs we
    accept), and a fragment or credentials reject the base outright.
    """
    if (not isinstance(base_url, str) or not 1 <= len(base_url) <= 2048
            or not base_url.isascii()
            or re.search(r'[\s\x00-\x20\x7f\\<>"#]', base_url)):
        return None
    try:
        parsed = urlsplit(base_url)
        port = parsed.port
    except ValueError:
        return None
    host = (parsed.hostname or "").lower()
    if (parsed.scheme.lower() != "https" or parsed.username is not None
            or parsed.password is not None or port not in (None, 443)
            or parsed.netloc.endswith(":") or not _HOST_RE.fullmatch(host)
            or not citation_url(f"https://{host}/")):
        return None
    path = parsed.path or "/"
    if not path.startswith("/"):
        path = "/" + path
    return urlunsplit(("https", host, path, "", "")), host


def _clean_url(href, base, host):
    """Resolve ``href`` against ``base``; return a safe URL or "".

    Only HTTPS URLs on the exact same public host survive: no credentials,
    no non-default port, no query, no fragment, and no sensitive path
    segments. The path checks mirror ``citation_url`` (encoded
    controls/slashes, ``;@=`` credentials-in-path), except its long-opaque-
    ID rule: that guards model-presented citations, while here a long slug
    on the already-fetched origin is an ordinary public link.
    """
    if not isinstance(href, str):
        return ""
    href = href.strip(" \t\r\n\f")
    if (not href or len(href) > _MAX_HREF_CHARS or href[0] in "#?"
            or re.search(r'[\s\x00-\x20\x7f\\<>"`]', href)):
        return ""
    try:
        parsed = urlsplit(urljoin(base, href))
        port = parsed.port
    except ValueError:
        return ""
    if (parsed.scheme.lower() != "https"
            or (parsed.hostname or "").lower() != host
            or parsed.username is not None or parsed.password is not None
            or port not in (None, 443) or parsed.netloc.endswith(":")
            or parsed.query or parsed.fragment):
        return ""
    path = parsed.path or "/"
    if not path.startswith("/") or "//" in path:
        return ""
    if any(segment in (".", "..") for segment in path.split("/")):
        return ""
    decoded = unquote(path)
    if re.search(r"[\x00-\x20\x7f\\]", decoded):
        return ""
    for segment in decoded.lower().split("/"):
        if re.search(r"[a-z0-9_]{48,}", segment):
            return ""
        if segment.startswith(".") and segment != ".well-known":
            return ""
        if (segment in _SENSITIVE_SEGMENTS
                or segment.split(".", 1)[0] in _SENSITIVE_SEGMENTS):
            return ""
    if (not path.isascii() or re.search(r"[\[\]()`{}|]", path)
            or re.search(r"(?i)%(?:0.|1.|25|2f|5c|7f)|[;@=]", path)):
        return ""
    return urlunsplit(("https", host, path, "", ""))


def _normalize_text(value):
    value = unicodedata.normalize("NFC", value)
    value = _INVISIBLE_CHARS_RE.sub("", value)
    return " ".join(value.split())[:_MAX_TEXT_CHARS].rstrip()


def _is_hidden(tag, attrs):
    if tag in _HIDDEN_TAGS or "hidden" in attrs:
        return True
    if (attrs.get("aria-hidden") or "").strip().lower() == "true":
        return True
    if tag == "input" and (attrs.get("type") or "").lower() == "hidden":
        return True
    if _HIDDEN_CLASSES.intersection((attrs.get("class") or "").lower().split()):
        return True
    return bool(_HIDDEN_STYLE_RE.search(attrs.get("style") or ""))


class _LinkParser(HTMLParser):
    def __init__(self, base, host):
        # convert_charrefs preserves entities as the characters they
        # denote, in both text and attribute values.
        super().__init__(convert_charrefs=True)
        self._base, self._host = base, host
        self.links = []
        self._by_url = {}
        self._stack = []  # (tag, hidden) for open non-void elements
        self._open_counts = {}
        self._hidden_depth = 0
        self._anchor = None  # {href, fallback, parts, raw_len}
        self._tags = self._anchors = 0

    def _count_tag(self):
        self._tags += 1
        if self._tags > _MAX_TAGS:
            raise _LimitReached

    def _append_text(self, data):
        anchor = self._anchor
        if anchor is None or self._hidden_depth or anchor["raw_len"] >= _MAX_RAW_TEXT_CHARS:
            return
        chunk = data[:_MAX_RAW_TEXT_CHARS - anchor["raw_len"]]
        anchor["parts"].append(chunk)
        anchor["raw_len"] += len(chunk)

    def _finish_anchor(self):
        anchor, self._anchor = self._anchor, None
        if anchor is None:
            return
        text = _normalize_text(" ".join(anchor["parts"]))
        if not text:
            text = _normalize_text(anchor["fallback"] or "")
        if not text:
            return
        url = _clean_url(anchor["href"], self._base, self._host)
        if not url:
            return
        existing = self._by_url.get(url)
        if existing is not None:
            # A cover-image link often precedes the title link to the same
            # page; keep the more descriptive text, in first-seen order.
            if len(text) > len(existing["text"]):
                existing["text"] = text
            return
        item = {"text": text, "url": url}
        self.links.append(item)
        self._by_url[url] = item
        if len(self.links) >= _MAX_LINKS:
            raise _LimitReached

    def handle_starttag(self, tag, attrs_list):
        self._count_tag()
        attrs = {}
        for name, value in attrs_list:  # first occurrence wins, as in browsers
            attrs.setdefault(name, value)
        hidden = _is_hidden(tag, attrs)
        if tag == "a":
            self._finish_anchor()  # nested <a> closes the previous one
            self._anchors += 1
            if self._anchors > _MAX_ANCHORS:
                raise _LimitReached
            if not hidden and not self._hidden_depth:
                self._anchor = {
                    "href": attrs.get("href"),
                    "fallback": attrs.get("aria-label") or attrs.get("title"),
                    "parts": [], "raw_len": 0}
        elif tag == "img" and not hidden and attrs.get("alt"):
            self._append_text(" " + attrs["alt"] + " ")
        elif tag == "br" and not hidden:
            self._append_text(" ")
        if tag not in _VOID_TAGS:
            self._stack.append((tag, hidden))
            self._open_counts[tag] = self._open_counts.get(tag, 0) + 1
            if hidden:
                self._hidden_depth += 1

    def handle_endtag(self, tag):
        self._count_tag()
        if self._open_counts.get(tag):
            while self._stack:
                name, hidden = self._stack.pop()
                self._open_counts[name] -= 1
                self._hidden_depth -= int(hidden)
                if name == tag:
                    break
        if tag == "a":
            self._finish_anchor()

    def handle_data(self, data):
        self._append_text(data)

    def close(self):
        super().close()
        self._finish_anchor()


def extract_links(html: str, base_url: str) -> list[dict]:
    """Return up to 100 visible same-origin links as {text, url} dicts.

    Relative hrefs resolve against ``base_url`` only; a document ``<base>``
    element is ignored. Hidden subtrees and script-like elements are
    skipped, link text is whitespace-normalized and capped, and processing
    is bounded in input size, tag count, and anchors considered.
    """
    if not isinstance(html, str):
        return []
    parts = _base_parts(base_url)
    if parts is None:
        return []
    parser = _LinkParser(*parts)
    try:
        parser.feed(html[:_MAX_HTML_CHARS])
        parser.close()
    except _LimitReached:
        pass
    return parser.links
