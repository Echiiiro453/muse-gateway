import asyncio
import pytest

from muse import responses_bridge as rb
from muse.response_store import ResponseStore
from muse.test_receipt import parse_details
from test_sdk_contract import gateway_env, _make_openai, _text_events


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("model", ["muse", "muse-compaction"])
def test_no_store(gateway_env, stream, model):
    gateway_env.chat_script.append(_text_events("Current task: check the report. Next: verify."))
    async def run():
        async with _make_openai()[1] as client:
            r = await client.responses.create(model=model, input="Summarize current work.",
                                              stream=stream, store=False)
            if stream:
                r, = [e.response async for e in r if e.type == "response.completed"]
            assert r.store is False and r.gateway_history_available is False
            assert rb._lookup_response(r.id) is None
    asyncio.run(run())


@pytest.mark.parametrize("stream", [False, True])
def test_bound_history(gateway_env, monkeypatch, stream):
    monkeypatch.setenv("MUSE_API_KEYS", "synthetic-second-key")
    sdk, first = _make_openai()
    async def run():
        async with first, _make_openai("synthetic-second-key")[1] as second:
            r = await first.responses.create(model="muse", input="secret-A", user="alice",
                                             instructions="RULE-A", stream=stream)
            if stream:
                r, = [e.response async for e in r if e.type == "response.completed"]
            assert r.store and "RULE-A" not in str(rb._lookup_response(r.id))
            for client, user in [(first, "bob"), (first, None), (second, "alice")]:
                with pytest.raises(sdk.BadRequestError):
                    await client.responses.create(model="muse", user=user, input="continue",
                                                  previous_response_id=r.id)
            assert len(gateway_env.recorded_chats) == 1
            await first.responses.create(model="muse", user="alice", input="continue",
                                         previous_response_id=r.id, instructions="RULE-B")
            prompt = gateway_env.recorded_chats[-1]["prompt"]
            assert "RULE-A" not in prompt and "RULE-B" in prompt and "secret-A" in prompt
    asyncio.run(run())


def test_stable_anonymous_chain_and_item_alias(monkeypatch, tmp_path):
    store = ResponseStore(tmp_path / "db")
    monkeypatch.setattr(rb, "_STORE", store)
    def convert(**body):
        return rb.responses_request_to_openai(body, principal=b"demo")
    try:
        first = convert(input="work")
        meta = first["_responses_meta"]
        calls = [{"name": "read", "id": "tool1", "arguments": {"q": "a"}}]
        item, = rb.norm_output_to_response("", calls, meta)["output"]
        assert rb.save_history(meta, first["messages"], "", calls)
        del item["call_id"]
        replay = [{"role": "user", "content": "work"}, item,
                  {"type": "function_call_output", "call_id": "tool1", "output": "success"}]
        next_turn = convert(input=replay, previous_response_id=meta["response_id"])
        assert next_turn["user"] == first["user"] != convert(input="work")["user"]
        assert [m["role"] for m in next_turn["messages"]] == ["user", "assistant", "tool"]
        assert next_turn["messages"][1]["tool_calls"][0]["id"] == "tool1"
    finally:
        store.close()


def test_refresh_and_chain_eviction(tmp_path):
    store = ResponseStore(tmp_path / "db", max_entries=2, ttl_s=10)
    try:
        chain = "resp_" + "a"*24 + "_"
        for n, rid in enumerate(("other", chain+"b"*24, chain+"c"*24)):
            assert store.put(rid, [{"n": n}], now=n)
        assert store.get("other", now=3)
        assert not store.get(chain+"b"*24, now=3)
        store.touch("other", now=8)
        assert store.get("other", now=15)
        store.touch("other", now=19)
        assert not store.get("other", now=19)
    finally:
        store.close()


def test_conflicts():
    assert parse_details('{"passed":5,"exit_code":-1}') == (True, True, 5, None, 0)
    for text in ("12 passed, 1 error, 2 errors", "12 passed exit code 0 exit code 1"):
        assert parse_details(text) == (True, True, None, None, None)
