import asyncio
import time
import statistics
import tracemalloc
import gc
import pytest
import test_turn_policy_repro as t
from test_turn_policy_repro import gateway_env, p0
from test_matriz_resiliencia import body_for, deliver, route
from muse.turn_evidence import Evidence


def test_long(p0, route, monkeypatch):
    clock = [1000.]
    check = t.server._rate_limit_check
    def tick(state, token):
        return check(state, token, now=clock[0])
    monkeypatch.setattr(t.server, "_rate_limit_check", tick)
    monkeypatch.setitem(t.server.state, "rate_limit_buckets", {})
    assert t.server._rate_limit_config() == (60, 60)
    async def scenario():
        body = body_for(route, "Leia os arquivos e rode os testes.")
        p0.chat_script.append(t._invoke_p0([("i0", "run_tests")]))
        for i in range(64):
            if i == 60:
                app = t.server.app
                statuses = []
                async def intercept(scope, receive, send):
                    async def capture(msg):
                        if msg["type"] == "http.response.start":
                            statuses.append(msg["status"])
                        await send(msg)
                    await app(scope, receive, capture)
                with monkeypatch.context() as patch:
                    patch.setattr(t.server, "app", intercept)
                    with pytest.raises(AssertionError):
                        await deliver(route, body)
                assert statuses == [429]
                assert set(t.server.state["pending_invokes"]) == {"i59"}
                assert len(p0.recorded_continues) == 59
                clock[0] += 10
            text, calls, rid = await deliver(route, body)
            ident = f"i{i}"
            assert calls == [(ident, "run_tests")]
            assert set(t.server.state["pending_invokes"]) == {ident}
            receipt = "Erro: temporário" if i % 2 == 0 else "12 passed"
            t._return_p0(route[0], body, text, calls, rid, [(ident, receipt)])
            p0.continue_script.append(t._invoke_p0([(f"i{i+1}", "run_tests")])
                                      if i < 63 else t._text_events("12 testes passaram."))
        text, calls, _ = await deliver(route, body)
        assert text == "12 testes passaram." and not calls
        assert len(p0.recorded_continues) == 64
        assert not t.server.state["pending_invokes"]
    asyncio.run(scenario())


@pytest.mark.parametrize("duplicate", [None, "read_file", "edit_file"])
def test_slow_rejection(p0, route, monkeypatch, duplicate):
    rejected = []
    async def slow(client, ident, reason):
        rejected.append(ident)
        if duplicate is None:
            await asyncio.Event().wait()
    monkeypatch.setattr(t.server, "_send_expired_error", slow)
    async def scenario():
        body = body_for(route, "Leia e rode os testes.")
        p0.chat_script.append(t._invoke_p0([("a","read_file")]))
        p0.continue_script.append(t._invoke_p0([("b","read_file")]))
        for ident in ("a","b"):
            text, calls, rid = await deliver(route, body)
            assert calls == [(ident, "read_file")]
            t._return_p0(route[0], body, text, calls, rid, [(ident, "Erro: indisponível")])
        repeated = [("c", duplicate)] if duplicate else []
        p0.continue_script.append(t._invoke_p0([("c","read_file"), *repeated, ("d","run_tests")]))
        text, calls, rid = await deliver(route, body)
        assert calls == [("d","run_tests")] and rejected == ["c"]
        assert set(t.server.state["pending_invokes"]) == {"d"}
        t._return_p0(route[0], body, text, calls, rid, [("d", "12 passed")])
        p0.continue_script.append(t._text_events("12 testes passaram."))
        assert (await deliver(route, body))[0] == "12 testes passaram."
        assert not t.server.state["pending_invokes"]
    asyncio.run(scenario())


def test_concurrent(p0, route, monkeypatch):
    async def resume(self, session_id, invoke_results, pre_text=""):
        await asyncio.sleep(0)
        for event in t._text_events("12 testes passaram."):
            yield event

    monkeypatch.setattr(p0, "continue_turn", resume)
    async def worker(i):
        body = body_for(route, f"Rode os testes do projeto {i}.")
        text, calls, rid = await deliver(route, body)
        (ident, tool), = calls
        assert tool == "run_tests"
        ok = i % 2 == 0
        t._return_p0(route[0], body, text, calls, rid, [(ident, "12 passed" if ok else "timeout")])
        await asyncio.sleep(0)
        text, calls, _ = await deliver(route, body)
        assert not calls
        assert text == ("12 testes passaram." if ok else t.server._TEST_UNVERIFIED)
        return ident

    async def scenario():
        p0.chat_script.extend(t._invoke_p0([(f"id{i}", "run_tests")]) for i in range(6))
        ids = await asyncio.gather(*(worker(i) for i in range(6)))
        assert len(set(ids)) == 6 and not t.server.state["pending_invokes"]
    asyncio.run(scenario())


def test_profile(p0, monkeypatch):
    body = body_for(("chat", True), "Rode os testes.")
    chunk = "O módulo usa UTF-8. " * 16
    async def feed():
        for i in range(64):
            yield "text", chunk

    async def measure():
        size = 0
        async for _, value in t.server._public_delivery(feed(), {"_check_test_claims": Evidence()}, body, "openai"):
            size += len(value)
        assert size == len(chunk)*64
    async def scenario():
        for mode in ("legacy", "on"):
            monkeypatch.setenv("MUSE_TURN_POLICY", mode)
            await measure()
            times = []
            for i in range(100):
                start = time.perf_counter()
                await measure()
                times.append((time.perf_counter()-start)*1000)
            tracemalloc.start()
            for i in range(100):
                await measure()
            gc.collect()
            retained, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            print("PROFILE",mode,len(chunk)*64,statistics.median(times),sorted(times)[94],retained,peak)
    asyncio.run(scenario())
