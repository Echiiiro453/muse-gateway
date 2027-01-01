import asyncio

import pytest

from test_pool_prewarm import (_fake_client_chat, _spy_waiter, _await_waiter,
                               _chunk, _invoke_line, _done_msg)
from test_recuperacao_estabilidade import TransportHarness, _text_ev, _chunk as frame, SID


@pytest.mark.parametrize("resume", [False, True])
def test_late_call_after_commentary(resume):
    async def scenario():
        c = _fake_client_chat()
        c._reg_commands = {"shell": {}}
        c.MEDIA_TAIL_GRACE_S = c.TAIL_QUIET_S = 0.02
        c.TOOL_TAIL_GRACE_S = 1
        c.INVOKE_GRACE_S = 0.01
        holder = _spy_waiter(c)
        events = c.continue_turn("sid-a", []) if resume else c.chat("sid-a", "oi")
        async def collect():
            return [ev async for ev in events]
        job = asyncio.create_task(collect())
        waiter = await _await_waiter(holder)
        await waiter.queue.put(_chunk(7, _done_msg("completed", "Gravando.", "commentary")))
        await asyncio.sleep(0.1)
        await waiter.queue.put(_chunk(7, _invoke_line("late", "shell")))
        got = await asyncio.wait_for(job, 2)
        assert [ev["event"] for ev in got] == ["media.commentary", "client.invoke"]
        assert got[-1]["payload"]["invoke_id"] == "late"
        assert c.send_calls.count("/chat/stream") == int(not resume)
    asyncio.run(scenario())


@pytest.mark.parametrize("resume", [False, True])
def test_early_buffer_wake_is_not_idle(monkeypatch, resume):
    monkeypatch.setenv("MUSE_COMMENTARY_HOLD_S", "2.5")
    monkeypatch.setenv("MUSE_DROP_COMMENTARY", "1")
    h = TransportHarness([[]])
    wait_for = asyncio.wait_for
    waits = []

    async def wake(awaitable, timeout):
        if getattr(awaitable, "__qualname__", "") == "Queue.get":
            waits.append(timeout)
            if len(waits) == 2:
                assert timeout <= 2.5
                awaitable.close()
                h.waiters[-1].queue.put_nowait(_chunk(1, _done_msg("completed", "Sample response.")))
                raise asyncio.TimeoutError
        return await wait_for(awaitable, timeout)

    async def scenario():
        monkeypatch.setattr(asyncio, "wait_for", wake)
        events = (h.client.continue_turn(SID, []) if resume
                  else h.client.chat_once(SID, "summary"))
        async def collect():
            return [ev async for ev in events]
        task = asyncio.create_task(collect())
        waiter = await h.wait_waiter()
        waiter.queue.put_nowait(frame(_text_ev("Sample response."))(1))
        result = await wait_for(task, 4)
        assert len(waits) == 3
        assert result[-1]["event"] == "delta.message_done"
        assert len(h.sends) == int(not resume)
    asyncio.run(scenario())
