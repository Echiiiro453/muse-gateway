import asyncio
import base64

import httpx
import pytest

import server
from test_turn_policy_repro import gateway_env, _text_events, _invoke_events
from test_video_input import mp4


APIS = ["chat/completions", "responses", "messages"]
ANSWER = "Current release: 1.2.3. Source: https://example.org/releases"
RAW = mp4()
B64 = base64.b64encode(RAW).decode()
DATA = "data:video/mp4;base64," + B64


def post(api, **kwargs):
    async def run():
        body = {"model": "muse-web", "max_tokens": 512, **kwargs}
        content = body.pop("content", "Latest version?")
        field = "input" if api == "responses" else "messages"
        body[field] = [{"role": "user", "content": content}]
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app),
                                     base_url="http://127.0.0.1") as client:
            return await client.post("/v1/" + api, json=body, headers={
                "Authorization": "Bearer " + server.state["api_key"]})
    return asyncio.run(run())


@pytest.mark.parametrize("api", APIS)
@pytest.mark.parametrize("stream", [False, True])
def test_native_web(gateway_env, api, stream):
    gateway_env.chat_script.append(_text_events(ANSWER))
    r = post(api, stream=stream, tools=[{"type": "web_search"}])
    assert r.status_code == 200 and ANSWER in r.text
    assert not gateway_env.recorded_registrations
    assert len(gateway_env.recorded_chats) == 1
    prompt = gateway_env.recorded_chats[0]["prompt"]
    assert server._WEB_GUIDE in prompt and server.AGENT_DISCIPLINE not in prompt
    assert not server.state["pending_invokes"] and not server.state["sessions"]


@pytest.mark.parametrize("api", APIS)
@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("events", [
    _text_events(""), _text_events("No sources"), _invoke_events(),
    _text_events(ANSWER, "failed"), _text_events(ANSWER)[:1],
    _text_events("Vou pesquisar em https://example.org"),
])
def test_web_fail_closed(gateway_env, api, stream, events):
    gateway_env.chat_script.append(events)
    r = post(api, stream=stream)
    assert r.status_code == 502 and ANSWER not in r.text
    assert len(gateway_env.recorded_chats) == 1
    assert not server.state["pending_invokes"]


@pytest.mark.parametrize("api", APIS)
@pytest.mark.parametrize("opts", [
    {"tools": [{"type": "function", "name": "write"}]},
    {"tools": [{"type": "web_search", "filters": {}}]},
    {"tool_choice": "none"}, {"gateway_task": {}}, {"request_kind": "compaction"},
])
def test_web_conflicts(gateway_env, api, opts):
    assert post(api, **opts).status_code == 400
    assert not gateway_env.recorded_chats


@pytest.mark.parametrize("api,part", [
    ("chat/completions", {"type": "video_url", "video_url": {"url": DATA}}),
    ("responses", {"type": "input_video", "video_url": DATA}),
    ("responses", {"type": "input_file", "file_data": DATA}),
    ("messages", {"type": "document", "source": {
        "type": "base64", "media_type": "video/mp4", "data": B64}}),
])
def test_video(gateway_env, api, part):
    r = post(api, model="muse", content=[part])
    assert r.status_code == 200
    chat = gateway_env.recorded_chats[0]
    item, = chat["items"]
    assert item["type"] == "file" and item["mime_type"] == "video/mp4"
    assert item["filename"].endswith(".mp4") and item["data_base64"] == B64
    assert B64 not in chat["prompt"]


@pytest.mark.parametrize("typ,raw,mime,ok", [
    ("video_url", RAW, "video/mp4", True),
    ("video_url", RAW, "application/octet-stream", True),
    ("image_url", RAW, "video/mp4", False),
    ("video_url", b"%PDF-1.5", "application/pdf", False),
    ("video_url", RAW[:36], "video/mp4", False),
])
def test_remote(monkeypatch, typ, raw, mime, ok):
    monkeypatch.setattr(server, "_fetch_image_limited", lambda *_: (raw, mime))
    part = {"type": typ, typ: {"url": "https://8.8.8.8/test.mp4"}}
    _, _, items = asyncio.run(server.build_prompt(
        {"messages": [{"role": "user", "content": [part]}]}, "openai"))
    assert bool(items) == ok
    if ok:
        assert set(items[0]) == {"type", "mime_type", "filename", "data_base64"}


@pytest.mark.parametrize("api", APIS)
@pytest.mark.parametrize("stream", [False, True])
def test_page(gateway_env, monkeypatch, api, stream):
    url = "https://example.org/news"
    target = {"ips": ["8.8.8.8"]}
    def validate(value, deadline):
        assert value == url
        return target
    def fetch(value, deadline):
        assert value is target
        return (200, {"content-type": "text/html; charset=utf-8"},
                b"<script>hidden</script><p>Random document 13579</p>")
    monkeypatch.setattr(server, "_validated_target", validate)
    monkeypatch.setattr(server, "_fetch_once", fetch)
    gateway_env.chat_script.append(_text_events("13579"))
    r = post(api, stream=stream, web_url=url)
    assert r.status_code == 200 and "13579" in r.text and url in r.text
    chat, = gateway_env.recorded_chats
    assert "Random document 13579" in chat["prompt"] and "hidden" not in chat["prompt"]
    assert not server.state["pool"].entries


@pytest.mark.parametrize("url", [
    "http://example.org", "https://localhost/", "https://127.0.0.1",
    "https://example.org:1234", "https://user@example.org", "file:///a", None,
])
def test_bad_source(gateway_env, url):
    assert post("responses", web_url=url).status_code == 400
    assert not gateway_env.recorded_chats


@pytest.mark.parametrize("response", [
    (302, {"location": "https://example.org"}, b""),
    (200, {"content-type": "image/png"}, b"PNG"),
    (200, {"content-type": "text/plain"}, b"x" * 1048577),
    (200, {"content-type": "text/html"}, b"<script>no</script>"),
])
def test_unavailable_page(gateway_env, monkeypatch, response):
    monkeypatch.setattr(server, "_validated_target", lambda *_: {"ips": ["8.8.8.8"]})
    monkeypatch.setattr(server, "_fetch_once", lambda *_: response)
    assert post("responses", web_url="https://example.org").status_code == 502
    assert not gateway_env.recorded_chats


def test_block_private_dns(gateway_env, monkeypatch):
    monkeypatch.setattr(server, "_getaddrinfo_deadline",
                        lambda *_: [(0, 0, 0, "", ("127.0.0.1", 443))])
    monkeypatch.setattr(server, "_fetch_once", lambda *_: pytest.fail("private IP"))
    assert post("responses", web_url="https://example.org").status_code == 502
    assert not gateway_env.recorded_chats


@pytest.mark.parametrize("extra", [
    {"previous_response_id": "resp_1"}, {"system": "private"},
    {"content": [{"type": "input_video", "video_url": DATA}]},
    {"content": [{"type": "input_text", "text": "x"}, {"type": "input_file"}]},
])
def test_private_context(gateway_env, extra):
    assert post("responses", **extra).status_code == 400
    assert not gateway_env.recorded_chats


def test_store():
    msg = {"role": "user", "content": [{"type": "input_video", "video_url": DATA}]}
    stored = server.responses_bridge.messages_for_store([msg], "ok", None)
    assert B64 not in str(stored) and B64 in str(msg)


def test_store_signed_file():
    url = "https://example.org/content/abc?sig=synthetic"
    msg = {"role": "user", "content": [{"type": "input_file", "file_url": url}]}
    stored = server.responses_bridge.messages_for_store([msg], "ok", None)
    assert url not in str(stored) and url in str(msg)


def test_cancel_during_cleanup(gateway_env, monkeypatch):
    pool = server.state["pool"]
    original = pool._drop

    async def run():
        began, release = asyncio.Event(), asyncio.Event()

        async def slow_drop(entry):
            began.set()
            await release.wait()
            await original(entry)

        async def query():
            async with server._web_connection():
                pass

        monkeypatch.setattr(pool, "_drop", slow_drop)
        task = asyncio.create_task(query())
        await asyncio.wait_for(began.wait(), 2)
        task.cancel()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert not pool.entries and not pool._init_locks
        assert len(pool._free_slots) == pool.max_conns

    asyncio.run(run())


@pytest.mark.parametrize("api", APIS)
@pytest.mark.parametrize("stream", [True, False])
def test_verified_excerpt(gateway_env, monkeypatch, api, stream):
    import hashlib
    query = "https://example.org/news"
    checked = []
    def validate(url, deadline):
        checked.append(url)
        return {"url": url}
    raw = b"y" * 32000 + b"Only 13579 results reported."
    def fetch(target, deadline):
        if target["url"] == query:
            return 301, {"location": "/new?sig=synthetic"}, b""
        return 200, {"content-type": "text/plain"}, raw
    monkeypatch.setattr(server, "_validated_target", validate)
    monkeypatch.setattr(server, "_fetch_once", fetch)
    gateway_env.chat_script.append(_text_events("13579\nQUOTE: Only 13579 results reported."))
    r = post(api, stream=stream, web_url=query, web_offset=32000, web_quote=True)
    assert r.status_code == 200 and "gateway_web" in r.text
    assert checked == [query, "https://example.org/new?sig=synthetic"]
    assert "sig=synthetic" not in r.text and "yyyyy" not in gateway_env.recorded_chats[0]["prompt"]
    assert hashlib.sha256(raw).hexdigest() in r.text
    if not stream:
        info = r.json()["gateway_web"]
        assert info["quote_verified"] and info["offset"] == 32000
        assert not info["truncated"] and info["redirects"] == 1


@pytest.mark.parametrize("quote", ["No evidence", "13579\nQUOTE: Only 13578 results reported.",
                                    "13579\nQUOTE: 13579", "13579\nQUOTE: Only 13579 results reported.\nmore"])
def test_quote_mismatch(gateway_env, monkeypatch, quote):
    monkeypatch.setattr(server, "_validated_target", lambda *_: {"ips": ["8.8.8.8"]})
    monkeypatch.setattr(server, "_fetch_once", lambda *_: (
        200, {"content-type": "text/plain"}, b"Only 13579 results reported."))
    gateway_env.chat_script.append(_text_events(quote))
    r = post("responses", web_url="https://example.org", web_quote=True)
    assert r.status_code == 502 and len(gateway_env.recorded_chats) == 1


@pytest.mark.parametrize("location", [
    "http://example.org/news", "https://user@example.org/news", "https://127.0.0.1/",
    "https://example.org/", "/hidden\nvalue", "https://local.example.org/",
])
def test_invalid_redirect(gateway_env, monkeypatch, location):
    calls = []
    def fetch(*args):
        calls.append(1)
        return 302, {"location": location}, b""
    def dns(host, *_):
        ip = "127.0.0.1" if host.startswith("local.") else "8.8.8.8"
        return [(0, 0, 0, "", (ip, 443))]
    monkeypatch.setattr(server, "_getaddrinfo_deadline", dns)
    monkeypatch.setattr(server, "_fetch_once", fetch)
    r = post("chat/completions", web_url="https://example.org/")
    assert r.status_code == 502 and calls == [1] and not gateway_env.recorded_chats


@pytest.mark.parametrize("mime,charset,prefix", [
    ("text/html; charset=windows-1252", "cp1252", b""),
    ("text/html", "latin1", b'<meta charset="iso-8859-1">'),
    ("text/html; charset=windows-1252", "utf-8", b"\xef\xbb\xbf"),
])
def test_charset(mime, charset, prefix):
    data = prefix + "<p>São João</p>".encode(charset)
    assert server.web_input.page_text((200, {"content-type": mime}, data)) == "São João"


@pytest.mark.parametrize("extra", [
    {"web_offset": -1}, {"web_quote": "true"}, {"web_offset": True},
    {"web_offset": 1.5}, {"web_quote": None},
])
def test_bad_options(gateway_env, extra):
    assert post("messages", web_url="https://example.org/", **extra).status_code == 400
    assert not gateway_env.recorded_chats


def test_hidden_with_implicit_end_tag_and_alt():
    html = b'<nav>menu</nav><div hidden><p>hidden</div><img alt="diagram"><p>visible</p>'
    assert server.web_input.page_text((200, {"content-type": "text/html"}, html)) == "diagram\nvisible"


def test_quote_cannot_join_unrelated_blocks():
    assert not server.web_input.verified_quote("Answer\nQUOTE: Beginning end", "Beginning\nend")


def test_long_page_boundaries():
    data = b"a" * 32000 + b"last"
    response = (200, {"content-type": "text/markdown"}, data)
    info = {}
    assert server.web_input.page_text(response, info=info) == "a" * 32000
    assert info["truncated"] and info["extracted_chars"] == 32004
    assert server.web_input.page_text(response, offset=32000, info=info) == "last"
    assert not info["truncated"]
