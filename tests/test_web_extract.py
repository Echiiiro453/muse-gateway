"""Synthetic offline tests for muse.web_extract.extract_links."""
import unittest

from muse.web_extract import extract_links

BASE = "https://example.com/catalogue/page-7.html"


def links(html, base=BASE):
    return extract_links(html, base)


class ResolutionTests(unittest.TestCase):
    def test_relative_absolute_and_protocol_relative(self):
        html = """
        <a href="item_1/index.html">Relative</a>
        <a href="/about">Root</a>
        <a href="../index.html">Up</a>
        <a href="https://example.com:443/explicit">Default port</a>
        <a href="//EXAMPLE.com/proto">Protocol relative</a>
        <nav><a href="/menu">Visible nav</a></nav>
        """
        self.assertEqual(links(html), [
            {"text": "Relative", "url": "https://example.com/catalogue/item_1/index.html"},
            {"text": "Root", "url": "https://example.com/about"},
            {"text": "Up", "url": "https://example.com/index.html"},
            {"text": "Default port", "url": "https://example.com/explicit"},
            {"text": "Protocol relative", "url": "https://example.com/proto"},
            {"text": "Visible nav", "url": "https://example.com/menu"},
        ])

    def test_base_tag_is_ignored(self):
        html = ('<base href="https://evil.example.net/">'
                '<a href="item.html">Item</a>')
        self.assertEqual(links(html), [
            {"text": "Item", "url": "https://example.com/catalogue/item.html"}])

    def test_long_public_slug_kept(self):
        slug = "algorithms-to-live-by-the-computer-science-of-human-decisions_880"
        html = f'<a href="{slug}/index.html">Algorithms</a>'
        self.assertEqual(links(html), [{"text": "Algorithms", "url":
            f"https://example.com/catalogue/{slug}/index.html"}])

    def test_entities_preserved_as_characters(self):
        html = '<a href="/fish&amp;chips">Fish &amp; Chips &eacute; &#8212; ok</a>'
        self.assertEqual(links(html), [
            {"text": "Fish & Chips \u00e9 \u2014 ok",
             "url": "https://example.com/fish&chips"}])

    def test_uppercase_base_host_canonicalized(self):
        self.assertEqual(links('<a href="/x">X</a>', "https://EXAMPLE.com/dir/"),
                         [{"text": "X", "url": "https://example.com/x"}])


class RejectionTests(unittest.TestCase):
    def test_unsafe_or_foreign_hrefs_rejected(self):
        hrefs = [
            "http://example.com/plain", "https://other.example.net/x",
            "https://sub.example.com/x", "//other.example.net/x",
            "https://user:pass@example.com/x", "https://example.com:8443/x",
            "/ok?next=/home", "/ok#section", "#section", "?page=2",
            "javascript:alert(1)", "data:text/html,hi", "mailto:a@example.com",
            "tel:+123", r"\\other.example.net\x", "/with space",
            "/auth/callback", "/login", "/login.html", "/account/settings",
            "/%61dmin/panel", "/.env", "/.git/config", "/a/%2e%2e/b",
            "/a//b", "/share/" + "a" * 48, "", "   ",
        ]
        html = "".join(f'<a href="{href}">L{i}</a>' for i, href in enumerate(hrefs))
        html += '<a>No href</a><a href="/kept">Kept</a>'
        self.assertEqual(links(html),
                         [{"text": "Kept", "url": "https://example.com/kept"}])

    def test_invalid_bases_yield_nothing(self):
        html = '<a href="/x">X</a>'
        for base in ("http://example.com/", "https://user@example.com/",
                     "https://example.com:8443/", "https://127.0.0.1/",
                     "https://host.local/", "https://example.com/#frag",
                     "", None):
            self.assertEqual(links(html, base), [], base)
        self.assertEqual(extract_links(None, BASE), [])


class VisibilityTests(unittest.TestCase):
    def test_hidden_and_script_like_subtrees_excluded(self):
        html = """
        <head><a href="/head">Head</a></head>
        <script>var s = '<a href="/script">Script</a>';</script>
        <template><a href="/template">Template</a></template>
        <noscript><a href="/noscript">Noscript</a></noscript>
        <svg><a href="/svg">Svg</a></svg>
        <div hidden><a href="/hidden-attr">Hidden attr</a></div>
        <div aria-hidden="true"><a href="/aria">Aria</a></div>
        <div style="display: none"><a href="/display">Display</a></div>
        <div style="visibility:hidden"><a href="/visibility">Visibility</a></div>
        <div style="opacity: 0"><a href="/opacity">Opacity</a></div>
        <div class="sr-only"><a href="/sr">Sr only</a></div>
        <a href="/self-hidden" hidden>Self hidden</a>
        <a href="/kept">Kept <span style="display:none">secret</span> text</a>
        """
        self.assertEqual(links(html), [
            {"text": "Kept text", "url": "https://example.com/kept"}])

    def test_text_normalization_alt_and_fallback(self):
        html = """
        <a href="/a">  Many\n   <b> spaced </b>\t words </a>
        <a href="/b"><img alt="Cover art"></a>
        <a href="/c" aria-label="Icon link"></a>
        <a href="/d"></a>
        <a href="/e">""" + "x" * 300 + "</a>"
        result = links(html)
        self.assertEqual([item["text"] for item in result[:3]],
                         ["Many spaced words", "Cover art", "Icon link"])
        self.assertEqual(len(result), 4)
        self.assertEqual(len(result[3]["text"]), 200)

    def test_nested_and_unclosed_anchors(self):
        html = ('<a href="/outer">Outer <a href="/inner">Inner</a>'
                '<a href="/unclosed">Unclosed')
        self.assertEqual([item["url"] for item in links(html)], [
            "https://example.com/outer", "https://example.com/inner",
            "https://example.com/unclosed"])


class LimitTests(unittest.TestCase):
    def test_dedupe_keeps_longer_text_in_first_position(self):
        html = ('<a href="/item"><img alt="Cover"></a>'
                '<a href="/other">Other</a>'
                '<a href="/item">Full item title</a>')
        self.assertEqual(links(html), [
            {"text": "Full item title", "url": "https://example.com/item"},
            {"text": "Other", "url": "https://example.com/other"}])

    def test_at_most_100_links(self):
        html = "".join(f'<a href="/p{i}">P{i}</a>' for i in range(150))
        result = links(html)
        self.assertEqual(len(result), 100)
        self.assertEqual(result[-1]["url"], "https://example.com/p99")

    def test_oversized_input_is_bounded(self):
        html = "<p>" + "x" * 1_100_000 + '</p><a href="/late">Late</a>'
        self.assertEqual(links(html), [])


if __name__ == "__main__":
    unittest.main()
