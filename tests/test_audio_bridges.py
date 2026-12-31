import asyncio
import base64

import pytest

import server
from muse import bridge, responses_bridge
from test_audio_input import SYNTHETIC
from test_turn_policy_repro import gateway_env
from test_webvideo import post, APIS


@pytest.mark.parametrize("mime", SYNTHETIC)
@pytest.mark.parametrize("api", APIS)
def test_public_audio(gateway_env, mime, api):
    data = base64.b64encode(SYNTHETIC[mime]).decode()
    fmt = {"audio/mpeg": "mp3", "audio/mp4": "m4a"}.get(mime, mime.split("/")[1])
    if api == "messages":
        part = {"type": "document", "source": {"type": "base64", "media_type": mime, "data": data}}
    else:
        part = {"type": "input_audio", "input_audio": {"format": fmt, "data": data}}
    response = post(api, model="muse", content=[part, {"type": "text", "text": "Listen"}])
    assert response.status_code == 200
    chat, = gateway_env.recorded_chats
    item, = chat["items"]
    assert item["type"] == "file" and item["data_base64"] == data
    assert item["filename"].endswith("." + fmt)
    assert item["mime_type"] == mime
    assert data not in chat["prompt"] and "Listen" in chat["prompt"]


@pytest.mark.parametrize("mime", SYNTHETIC)
def test_history(mime):
    data = base64.b64encode(SYNTHETIC[mime]).decode()
    parts = [{"type": "input_audio", "input_audio": {"data": data, "format": "wav"}},
             {"type": "input_file", "file_data": f"data:{mime};base64,{data}"},
             {"type": "audio_url", "audio_url": {"url": "https://example.org/?PRIVATE"}}]
    stored = responses_bridge.messages_for_store([{"role": "user", "content": parts}], "OK", None)
    assert data not in str(stored) and "PRIVATE" not in str(stored)
    assert len(stored[0]["content"]) == 3


@pytest.mark.parametrize("raw,mime,ok", [
    (SYNTHETIC["audio/wav"], "audio/wav", True),
    (SYNTHETIC["audio/wav"], "application/octet-stream", True),
    (b"%PDF-1.4", "application/pdf", False),
    (SYNTHETIC["audio/wav"][:-4], "audio/wav", False),
])
def test_resolve_remote_audio(monkeypatch, raw, mime, ok):
    monkeypatch.setattr(server, "_fetch_image_limited", lambda *_: (raw, mime))
    part = {"type": "audio_url", "audio_url": {"url": "https://8.8.8.8/a.wav"}}
    _, _, items = asyncio.run(server.build_prompt(
        {"messages": [{"role": "user", "content": [part]}]}, "openai"))
    assert bool(items) == ok
    if ok:
        assert set(items[0]) == {"type", "filename", "data_base64", "mime_type"}


def test_false_mime_and_bad_url():
    data = base64.b64encode(SYNTHETIC["audio/wav"]).decode()
    for part in ({"format": "mp3", "data": data},
                 {"format": "wav", "mime_type": "image/png", "data": data},
                 {"audio_url": "https://[invalid"}):
        item, _ = bridge._openai_audio_part(part, 1)
        assert item is None
