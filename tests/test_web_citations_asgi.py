import pytest

from test_turn_policy_repro import gateway_env, _text_events
from test_webvideo import post, APIS


LINK = "https://example.org/official/article"


@pytest.fixture()
def scoped_fake(gateway_env, monkeypatch):
    original = gateway_env.chat

    async def chat(self, session_id, *args, **kwargs):
        async for event in original(self, session_id, *args, **kwargs):
            payload = {"session_id": session_id, **event.get("payload", {})}
            yield {**event, "payload": payload}
    monkeypatch.setattr(gateway_env, "chat", chat)


def test_missing_session(gateway_env):
    events = _text_events("Answer")
    events.insert(1, presentation())
    events[-1]["payload"]["resources"] = [{"kind": "citation", "uri": LINK}]
    gateway_env.chat_script.append(events)
    assert post("responses").status_code == 502


def test_foreign_context(gateway_env, scoped_fake):
    events = _text_events("Answer")
    card = presentation()
    card["payload"]["data"]["chat_context"] = {"chat_id": "unrelated"}
    events.insert(1, card)
    gateway_env.chat_script.append(events)
    assert post("responses").status_code == 502


def presentation(kind="citation", url=LINK):
    return {"type": "event", "event": "delta.presentation",
            "payload": {"kind": kind, "data": {"url": url}}}


@pytest.mark.parametrize("api", APIS)
@pytest.mark.parametrize("stream", [True, False])
@pytest.mark.parametrize("via", ["presentation", "resource"])
def test_structured_only(gateway_env, scoped_fake, api, stream, via):
    events = _text_events("Event: us12345678")
    if via == "presentation":
        events.insert(1, presentation())
    else:
        events[-1]["payload"]["resources"] = [{"kind": "citation", "uri": LINK}]
    gateway_env.chat_script.append(events)
    r = post(api, stream=stream)
    assert r.status_code == 200
    assert LINK in r.text and "us12345678" in r.text
    assert "citations" in r.text and "retrieval_verified" in r.text
    if not stream:
        info = r.json()["gateway_web"]
        assert info["retrieval_verified"] is False
        assert info["citations"] == [{"url": LINK, "via": via}]
    assert len(gateway_env.recorded_chats) == 1


@pytest.mark.parametrize("text,kind,url", [
    ("", "citation", LINK),
    ("Vou pesquisar.", "citation", LINK),
    ("WEB_UNAVAILABLE", "citation", LINK),
    ("Answer", "link_preview", LINK),
    ("Answer", "citation", "https://cdn.metaaivm.com/media/private"),
    ("Answer", "citation", LINK + "?sig=synthetic"),
    ("Answer", "citation", "https://127.0.0.1/example"),
    ("Answer", "citation", "https://metaaivm.com/media/private"),
    ("Answer", "citation", "https://host.lan/path"),
    ("Answer", "citation", "https://example.org/session/private-id"),
    ("Answer", "citation", "https://example.org/page#private-fragment"),
])
def test_citation_is_not_answer(gateway_env, scoped_fake, text, kind, url):
    events = _text_events(text)
    events.insert(1, presentation(kind, url))
    gateway_env.chat_script.append(events)
    r = post("responses", stream=True)
    assert r.status_code == 502
    assert url not in r.text


def test_avoid_duplicate_link(gateway_env, scoped_fake):
    events = _text_events("Source: " + LINK)
    events.insert(1, presentation())
    gateway_env.chat_script.append(events)
    r = post("chat/completions")
    assert r.status_code == 200
    assert r.json()["choices"][0]["message"]["content"].count(LINK) == 1


def test_plain_card_separate_from_citations(gateway_env, scoped_fake):
    events = _text_events("Result: 42")
    events.insert(1, presentation("link_preview"))
    cited = "https://example.org/dataset"
    events[-1]["payload"]["resources"] = [{"kind": "citation", "uri": cited}]
    gateway_env.chat_script.append(events)
    response = post("chat/completions").json()
    info = response["gateway_web"]
    assert info["presented_links"] == [LINK]
    assert info["citations"] == [{"url": cited, "via": "resource"}]
    assert LINK not in response["choices"][0]["message"]["content"]
    assert not info["retrieval_verified"]


@pytest.mark.parametrize("field", ["message_id", "session_id"])
def test_foreign_citation(gateway_env, scoped_fake, field):
    events = _text_events("Answer")
    card = presentation()
    card["payload"][field] = "other"
    events[-1]["payload"].update(message_id="current", resources=[
        {"kind": "citation", "uri": LINK, field: "other"}])
    events.insert(1, card)
    gateway_env.chat_script.append(events)
    assert post("responses").status_code == 502


def test_prefer_matching_card_without_fetch(gateway_env, scoped_fake, monkeypatch):
    import server
    monkeypatch.setattr(server, "_fetch_once", lambda *_: pytest.fail("unexpected HTTP"))
    events = _text_events("Release 12")
    events.insert(1, presentation("link_preview"))
    events[-1]["payload"]["resources"] = [
        {"kind": "citation", "uri": f"https://example.org/other-{i}"}
        for i in range(10)] + [{"kind": "citation", "uri": LINK}]
    gateway_env.chat_script.append(events)
    r = post("chat/completions").json()
    citations = r["gateway_web"]["citations"]
    assert len(citations) == 8 and citations[0]["url"] == LINK
    assert r["choices"][0]["message"]["content"].count("https://") == 3
