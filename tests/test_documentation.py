"""Offline checks for the public guides. Historical reports describe older trees."""

import ast
import json
import re
import tomllib
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest


ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
GUIDES = sorted([*DOCS.glob("en/*.md"), *DOCS.glob("pt-BR/*.md")])
PAGES = [*ROOT.glob("README*.md"), ROOT / "CONTRIBUTING.md", ROOT / "SECURITY.md",
         ROOT / "CHANGELOG.md", *DOCS.glob("*.md"), DOCS / "archive/README.md", *GUIDES]


def _prose(page):
    return re.sub(r"^```[^\n]*\n.*?^```[ \t]*$", "", page.read_text("utf-8"),
                  flags=re.MULTILINE | re.DOTALL)


def test_local_markdown_links_and_images():
    errors = []
    for page in PAGES:
        for link in re.findall(r"\]\(([^)\s]+)\)", _prose(page)):
            url = urlsplit(link)
            if url.scheme or url.netloc:
                continue
            target = (page.parent / unquote(url.path)).resolve() if url.path else page
            if not target.is_relative_to(ROOT) or not target.exists():
                errors.append(f"{page.relative_to(ROOT)} -> {link}")
            elif url.fragment:
                headings = re.findall(r"^#{1,6} (.+)$", _prose(target), re.MULTILINE)
                anchors = {re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-")
                           for h in headings}
                if unquote(url.fragment) not in anchors:
                    errors.append(f"{page.relative_to(ROOT)} -> {link} (heading)")
    assert not errors, "\n".join(errors)


def test_bilingual_guides_are_indexed():
    index = (DOCS / "README.md").read_text("utf-8")
    assert GUIDES
    for page in GUIDES:
        assert f"]({page.relative_to(DOCS).as_posix()})" in index
        other = "en" if page.parent.name == "pt-BR" else "pt-BR"
        assert f"](../{other}/{page.name})" in page.read_text("utf-8")


def test_guide_snippet_syntax():
    parsers = {"python": ast.parse, "json": json.loads, "toml": tomllib.loads}
    for page in GUIDES:
        for language, body in re.findall(r"^```(python|json|toml)\n(.*?)^```", page.read_text("utf-8"),
                                         re.MULTILINE | re.DOTALL):
            try:
                parsers[language](body)
            except (SyntaxError, ValueError) as exc:
                pytest.fail(f"{page.relative_to(ROOT)} ({language}): {exc}")
