"""Standalone queries and bounded public page text. Never interpret page scripts."""
import hashlib
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit


def question(body):
    if any(body.get(k) is not None for k in ("system", "instructions", "previous_response_id")):
        return ""
    if ("messages" in body) == ("input" in body):
        return ""
    messages = body.get("messages", body.get("input"))
    if isinstance(messages, str):
        return messages.strip()
    if not isinstance(messages, list) or len(messages) != 1:
        return ""
    msg = messages[0]
    if (not isinstance(msg, dict) or msg.get("role") != "user"
            or msg.get("type", "message") != "message" or msg.get("tool_calls")):
        return ""
    content = msg.get("content")
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list) or not all(
            isinstance(p, dict) and p.get("type") in ("text", "input_text")
            and isinstance(p.get("text"), str) for p in content):
        return ""
    return "\n".join(p["text"] for p in content).strip()


def source_url(url):
    if (not isinstance(url, str) or not 1 <= len(url) <= 2048
            or re.search(r'[\s\x00-\x20\x7f\\<>"#]', url)):
        return False
    try:
        p = urlsplit(url)
        return (p.scheme == "https" and p.username is None and p.port in (None, 443)
                and not p.netloc.endswith(":")
                and bool(re.fullmatch(r"(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63}",
                                      p.hostname or "")))
    except ValueError:
        return False


def citation_url(value):
    """Accept public-looking links for display only. Never fetch model URLs."""
    if not isinstance(value, str) or len(value) > 2048:
        return ""
    if (not source_url(value) or not value.isascii()
            or re.search(r"[\[\]()`{}|]", value)):
        return ""
    parsed = urlsplit(value)
    if (parsed.hostname.split(".")[-1] in {"local", "internal", "localhost", "lan", "home", "corp"}
            or parsed.hostname == "metaaivm.com" or parsed.hostname.endswith(".metaaivm.com")):
        return ""
    # Exclude query strings, path credentials, encoded controls and long opaque IDs.
    if ("?" in value or re.search(r"(?i)%(?:0.|1.|25|2f|5c|7f)|[;@=]", parsed.path)
            or re.search(r"(?i)/(?:auth|session|token|private|sign(?:ed)?|invite)(?:/|$)", parsed.path)
            or re.search(r"[a-zA-Z0-9_-]{48,}", parsed.path)):
        return ""
    return value


class NativeSources:
    """Sources surfaced by Muse, distinct from tool activity or live retrieval."""
    def __init__(self, sid=None):
        self.sid = sid
        self.links = {}
        self.presented = {}
        self.pending = []

    def _belongs(self, item, *, require_id=False):
        if not isinstance(item, dict):
            return False
        ctx = item.get("chat_context")
        if ctx is not None and not isinstance(ctx, dict):
            return False
        ids = [v for v in (item.get("session_id"), (ctx or {}).get("chat_id"))
               if v is not None]
        return not self.sid or ((bool(ids) or not require_id) and all(v == self.sid for v in ids))

    def _add(self, item, via):
        if not self._belongs(item):
            return
        link = citation_url(item.get("url") or item.get("uri"))
        if link and len(self.links) < 8:
            self.links.setdefault(link, via)

    def observe(self, event, payload):
        if not self._belongs(payload, require_id=True):
            return
        if event == "delta.presentation":
            data = payload.get("data")
            if not isinstance(data, dict) or len(self.pending) >= 64:
                return
            if not self._belongs(data):
                return
            # A plain card can rank a matching citation, never supply one.
            link = citation_url(data.get("url") or data.get("uri"))
            if not link:
                return
            mid = payload.get("message_id") or data.get("message_id")
            if data.get("message_id") not in (None, mid):
                return
            explicit = "citation" in (payload.get("kind"), payload.get("event_kind"),
                                      data.get("kind"), data.get("type"))
            self.pending.append((mid, link, explicit))
            if explicit and not mid and self.sid is None:
                self._add(data, "presentation")
        elif event == "delta.message_done":
            mid = payload.get("message_id")
            retained = []
            for prior, link, explicit in self.pending:
                if prior and mid and prior != mid:
                    retained.append((prior, link, explicit))
                    continue
                self.presented[link] = None
                if explicit:
                    self._add({"url": link}, "presentation")
            self.pending = retained
            resources = payload.get("resources")
            if isinstance(resources, list):
                valid = [item for item in resources[:64] if isinstance(item, dict)
                         and item.get("kind") == "citation"
                         and (not mid or item.get("message_id") in (None, mid))]
                valid.sort(key=lambda item: citation_url(item.get("url") or item.get("uri"))
                           not in self.presented)
                for item in valid:
                    self._add(item, "resource")

    def fields(self):
        fields = {"mode": "native", "retrieval_verified": False,
                  "citations": [{"url": link, "via": via} for link, via in self.links.items()]}
        cards = [link for link in self.presented if link not in self.links]
        if cards:
            fields["presented_links"] = cards[:3]
        return fields


class _Page(HTMLParser):
    BLOCKS = frozenset(("title article section main div p h1 h2 h3 h4 h5 h6 "
                        "li ul ol tr br hr table blockquote pre dl dt dd").split())
    VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())

    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = {}
        self.head = self.title = self.pre = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        from .web_extract import _HIDDEN_CLASSES, _HIDDEN_STYLE_RE
        if self.hidden:
            if tag == self.hidden["tag"]:
                self.hidden["depth"] += 1
            return
        if (tag in ("script", "style", "template", "noscript", "iframe", "svg", "nav")
                or "hidden" in attrs or (attrs.get("aria-hidden") or "").strip().lower() == "true"
                or _HIDDEN_CLASSES.intersection((attrs.get("class") or "").lower().split())
                or _HIDDEN_STYLE_RE.search(attrs.get("style") or "")):
            if tag not in self.VOID:
                self.hidden = {"tag": tag, "depth": 1}
            return
        if tag == "img" and attrs.get("alt"):
            self.handle_data(" " + attrs["alt"] + " ")
        if tag == "head":
            self.head = True
        elif tag == "body":
            self.head = False
        elif tag == "title":
            self.title = True
        elif tag == "pre":
            self.pre = True
        if tag in self.BLOCKS:
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append("\t")

    def handle_endtag(self, tag):
        if self.hidden:
            if self.hidden["tag"] == tag:
                self.hidden["depth"] -= 1
                if not self.hidden["depth"]:
                    self.hidden.clear()
            return
        if tag == "head":
            self.head = False
        elif tag == "title":
            self.title = False
        elif tag == "pre":
            self.pre = False
        if tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden and (not self.head or self.title):
            self.parts.append(data if self.pre else re.sub(r"\s+", " ", data))


_CHARSET = re.compile(r"""charset\s*=\s*['"]?([a-z0-9._-]+)""", re.I)
_ENCODINGS = {"utf-8": "utf-8-sig", "utf8": "utf-8-sig", "us-ascii": "ascii",
              "windows-1252": "cp1252", "cp1252": "cp1252", "iso-8859-1": "latin1",
              "iso-8859-15": "iso8859-15", "euc-jp": "euc_jp",
              "gb18030": "gb18030", "gbk": "gbk", "shift_jis": "shift_jis"}


def _decode(data, content_type, html):
    charset = _CHARSET.search(content_type)
    if html and not charset:
        for tag in re.findall(r"<meta\b[^>]*>", data[:1024].decode("latin1"), re.I):
            charset = _CHARSET.search(tag)
            if charset:
                break
    name = charset[1].lower() if charset and not data.startswith(b"\xef\xbb\xbf") else "utf-8"
    if name not in _ENCODINGS:
        return "", name
    try:
        return data.decode(_ENCODINGS[name]), name
    except UnicodeError:
        return "", name


def page_text(response, *, offset=0, info=None, link_base=None):
    if not response:
        return ""
    status, headers, data = response
    content_type = headers.get("content-type", "")
    mime = content_type.split(";")[0].strip().lower()
    if (status != 200 or mime not in ("text/html", "text/plain", "application/json", "text/markdown")
            or len(data) > 1024 * 1024 or b"\0" in data):
        return ""
    text, charset = _decode(data, content_type, mime == "text/html")
    if info is not None and link_base:
        from .web_extract import extract_links
        info["links"] = extract_links(text, link_base) if mime == "text/html" else []
    if mime == "text/html":
        page = _Page()
        page.feed(text)
        page.close()
        lines = "".join(page.parts).splitlines()
        text = "\n".join(line.rstrip() for line in lines if line.strip())
    text = text.strip()
    excerpt = text[offset:offset + 32000]
    if info is not None:
        info.update(mime=mime, charset=charset, bytes=len(data), extracted_chars=len(text),
                    offset=offset, excerpt_chars=len(excerpt), truncated=offset + len(excerpt) < len(text),
                    sha256=hashlib.sha256(data).hexdigest(),
                    excerpt_sha256=hashlib.sha256(excerpt.encode()).hexdigest())
    return excerpt


def verified_quote(answer, excerpt):
    """Require a single literal evidence line separate from the answer."""
    body, sep, quote = answer.rpartition("\nQUOTE: ")
    quote = quote.strip()
    if (not sep or not body.strip() or "\nQUOTE: " in body or "\n" in quote
            or not 12 <= len(quote) <= 500 or not re.search(r"\w", quote)):
        return ""
    normalized = " ".join(quote.split())
    return quote if len(normalized) >= 12 and any(
        normalized in " ".join(line.split()) for line in excerpt.splitlines()) else ""
