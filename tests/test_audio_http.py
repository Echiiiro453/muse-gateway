import asyncio
import json
from contextlib import asynccontextmanager

import httpx
import pytest

import server
from muse import audio_http
from muse.audio_input import validate_audio
from muse.client import _res_has_media
from test_audio_input import make_wav
from test_turn_policy_repro import gateway_env
from test_webvideo import post, APIS, _text_events


def call(path="speech", auth=True, **kw):
    async def send():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app),
                                     base_url="http://127.0.0.1") as client:
            headers = {"x-api-key": server.state["api_key"]} if auth else {}
            return await client.post("/v1/audio/" + path, headers=headers, **kw)
    return asyncio.run(send())


@pytest.mark.parametrize("fmt", ["mp3", "wav", "pcm", None])
def test_speech(gateway_env, monkeypatch, fmt):
    seen = []
    async def speak(client, text, send):
        seen.append(text)
        await send(bytes(24000))
        await send(bytes(24000))
    monkeypatch.setattr(audio_http, "_speak", speak)
    opts = {"response_format": fmt} if fmt else {}
    r = call(json={"model": "muse", "input": "Olá!", "voice": "default", **opts})
    assert r.status_code == 200
    assert seen == ["Olá!"]
    assert not server.state["pool"].entries
    assert r.headers["cache-control"] == "no-store"
    if fmt == "pcm":
        assert r.content == bytes(48000)
    else:
        validate_audio(r.content, "audio/wav" if fmt == "wav" else "audio/mpeg")


@pytest.mark.parametrize("extra", [{"input": ""}, {"voice": "unknown"}, {"input": "a"*4097},
                                   {"model": "other"}, {"response_format": "aac"}, {"speed": 2}])
def test_invalid_speech(gateway_env, extra):
    assert call(json={"input": "fala", **extra}).status_code == 400
    assert not server.state["pool"].entries


@pytest.mark.parametrize("path", ["speech", "transcriptions"])
def test_auth_audio(gateway_env, path):
    assert call(path, auth=False, json={}).status_code == 401
    assert "/v1/audio/" + path in server._RATE_LIMIT_PATHS


def test_incomplete_audio(gateway_env, monkeypatch):
    async def speak(client, text, send):
        await send(b"partial")
        raise ValueError("PRIVATE")
    monkeypatch.setattr(audio_http, "_speak", speak)
    r = call(json={"input": "fala"})
    assert r.status_code == 502 and "PRIVATE" not in r.text and "partial" not in r.text


@pytest.mark.parametrize("fmt", ["json", "text"])
def test_transcription(gateway_env, monkeypatch, fmt):
    seen = []
    async def chat(self, sid, prompt, *, items, _retries):
        seen.append((items, _retries))
        for event in _text_events("Olá, mundo!"):
            yield event
    monkeypatch.setattr(gateway_env, "chat", chat)
    r = call("transcriptions", files={"file": ("a.wav", make_wav(), "audio/wav")},
             data={"model": "muse", "response_format": fmt})
    assert r.status_code == 200
    assert (r.json()["text"] if fmt == "json" else r.text) == "Olá, mundo!"
    ((item,), retries), = seen
    assert item["mime_type"] == "audio/wav" and retries == 0
    assert not server.state["pool"].entries and not gateway_env.recorded_registrations


@pytest.mark.parametrize("kind", ["client.invoke", "delta.stream_truncated", "delta.error"])
def test_invalid_transcription(gateway_env, monkeypatch, kind):
    async def chat(self, *args, **kwargs):
        yield {"event": kind}
    monkeypatch.setattr(gateway_env, "chat", chat)
    r = call("transcriptions", files={"file": ("a.wav", make_wav(), "audio/wav")})
    assert r.status_code == 502


@pytest.mark.parametrize("mime,raw", [("audio/wav", b"bad"), ("audio/mpeg", make_wav()),
                                      ("video/mp4", make_wav())])
def test_invalid_file(gateway_env, mime, raw):
    assert call("transcriptions", files={"file": ("a.wav", raw, mime)}).status_code == 400
    assert not gateway_env.recorded_chats


def test_audio_presentation_and_fallback():
    url = "https://a.metaaivm.com/media/clip.mp3"
    data = {"label": "Fala", "mime": "audio/mpeg", "variants": {"original": url}}
    ev = {"payload": {"data": {"audio": {**data, "kind": "image"}}}}
    collected, seen = [], set()
    rewrite = lambda url, item: "/media/test"
    assert server._presentation_markdown(ev, seen, rewrite, collected) == "[Fala](/media/test)"
    assert collected[0]["kind"] == "audio"
    res = {"label": "Fala", "kind": "file", "mime_type": "audio/mpeg",
           "metadata": json.dumps(data)}
    assert _res_has_media([res])
    event = {"payload": {"resources": [res]}}
    assert server._resources_markdown(event, seen, rewrite, collected) == ""
    assert server._resources_markdown(event, set(), rewrite, collected) == "[Fala](/media/test)"
    assert collected[-1]["kind"] == "audio"
    for invalid in ({"missing": True}, {"mime": "image/png"},
                    {"variants": {"original": "javascript:alert(1)"}}):
        assert not server._presentation_markdown({"payload": {"data": {"audio": {**data, **invalid}}}})


@pytest.mark.parametrize("api", APIS)
def test_web_links(gateway_env, monkeypatch, api):
    monkeypatch.setattr(server, "_validated_target", lambda *args: {"ips": ["8.8.8.8"]})
    responses = iter([(302, {"location": "/page/index.html"}, b""),
                      (200, {"content-type": "text/html"},
                       b'<p>Catalogue</p><a href="book.html">Book</a><a href="/private/data">X</a>')])
    monkeypatch.setattr(server, "_fetch_once", lambda *args: next(responses))
    gateway_env.chat_script.append(_text_events("Catalogue"))
    r = post(api, web_url="https://example.org/source", web_links=True)
    assert r.status_code == 200
    assert r.json()["gateway_web"]["links"] == [{"text": "Book", "url": "https://example.org/page/book.html"}]
    assert "book.html" not in gateway_env.recorded_chats[0]["prompt"]
    assert post(api, web_links=True).status_code == 400
