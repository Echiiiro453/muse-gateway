import json

import pytest

from muse.client import load_cookies, write_cookies_atomic


@pytest.mark.parametrize("wrapped", [True, False])
def test_browser_export_round_trip(tmp_path, wrapped):
    path = tmp_path / "cookies.JSON"
    rows = [
        dict(domain=".muse.ai", name="sid", value="old", httpOnly=True),
        dict(domain="muse.ai.example.org", name="sid", value="unrelated"),
        dict(domain="hatch.metaaivm.com", name="other", value="a=b"),
    ]
    doc = {"cookies": rows, "version": 1} if wrapped else rows
    path.write_text(json.dumps(doc), encoding="utf-8-sig")
    assert load_cookies(path) == {"sid": "old", "other": "a=b"}
    before = path.read_bytes()
    assert not write_cookies_atomic(path, {"sid": "old"})
    assert path.read_bytes() == before
    assert write_cookies_atomic(path, {"sid": "new", "added": "ok"})
    assert load_cookies(path) == {"sid": "new", "other": "a=b", "added": "ok"}
    saved = json.loads(path.read_text(encoding="utf-8"))
    if wrapped:
        assert saved["version"] == 1
        saved = saved["cookies"]
    assert saved[0] == dict(rows[0], value="new")
    assert saved[1:3] == rows[1:]


@pytest.mark.parametrize("raw", [
    "{", "{}", "[]", "[null]", '[{"domain":"example.org"}]',
    '[{"domain":"muse.ai","name":"x","value":null}]',
])
def test_invalid_export_not_overwritten(tmp_path, raw):
    path = tmp_path / "cookies.json"
    path.write_text(raw, encoding="utf-8")
    with pytest.raises(ValueError):
        load_cookies(path)
    with pytest.raises(ValueError):
        write_cookies_atomic(path, {"sid": "new"})
    assert path.read_text(encoding="utf-8") == raw
