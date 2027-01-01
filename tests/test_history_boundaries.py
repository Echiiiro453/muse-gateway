"""Regression checks for the second pass of the 0.10.4 audit."""
import asyncio
import json

import pytest

import server
import test_turn_policy_repro as t
from test_turn_policy_repro import gateway_env, p0
from test_matriz_resiliencia import deliver, fragments, route
from muse import bridge, responses_bridge as rb


@pytest.mark.parametrize("announcement", [
    "Perfeito, vou rodar os testes.", "Got it, I will check the file.",
    "I will check the file. One moment please.",
    "I am checking the file now.", "Executarei os testes agora.",
    "Estoy revisando el archivo.", "Je vais vérifier le fichier.",
    "Je vérifie le fichier.", "Ich werde die Datei prüfen.", "Ich prüfe die Datei.",
    "Verificherò il file.", "Sto verificando il file.", "我来检查文件。", "ファイルを確認します。",
])
def test_multilingual_progress(p0, route, announcement):
    body = t._request_p0(*route, "Verifique o arquivo e rode os testes.", ["run_tests"])
    p0.chat_script.extend([fragments(announcement, 1) + t._DONE_ONLY,
                           t._invoke_p0([("check", "run_tests")])])
    text, calls, _ = asyncio.run(deliver(route, body))
    assert calls == [("check", "run_tests")] and not text.strip()
    assert len(p0.recorded_chats) == 2


@pytest.mark.parametrize("answer", [
    "Perfeito, conferi o arquivo.", "Got it, I checked the file.",
    "Estoy revisando el archivo si lo apruebas.", "Je ne vérifie pas le fichier.",
    "Ich prüfe die Datei nicht.", "Non sto verificando il file.",
    "我已检查文件。", "ファイルを確認しました。", "“Je vais vérifier le fichier.”",
])
def test_protect_finished_or_conditional_answers(answer):
    assert not server.detect_promise(answer)
    assert not server._announcement(answer)


def test_lowercase_after_diagnosis(p0, route):
    body = t._request_p0(*route, "Verifique o arquivo.", ["read_file"])
    p0.chat_script.extend([fragments("Resultado parcial pronto. vou verificar o arquivo.", 1)
                           + t._DONE_ONLY, t._invoke_p0([("read", "read_file")])])
    text, calls, _ = asyncio.run(deliver(route, body))
    assert calls == [("read", "read_file")]
    assert text.strip() == "Resultado parcial pronto."


@pytest.mark.parametrize("role,block,token", [
    ("user", {"type": "tool_result", "tool_use_id": "x", "content": "RESULT",
              "is_error": True}, "error=true"),
    ("assistant", {"type": "tool_use", "id": "x", "name": "example", "input": {}},
     "example("),
])
def test_anthropic_tool_position(role, block, token):
    parts = [{"type": "text", "text": "BEFORE"}, block, {"type": "text", "text": "AFTER"}]
    norm = bridge.anthropic_messages_to_norm(None, [{"role": role, "content": parts}])
    prompt = bridge.flatten(norm)
    assert prompt.index("BEFORE") < prompt.index(token) < prompt.index("AFTER")
    assert all(prompt.count(s) == 1 for s in ("BEFORE", token, "AFTER"))


def test_truncated_parts_are_visible():
    parts = [{"type": "text", "text": f"part-{i}"} for i in range(205)]
    for output in (rb._message_content("user", parts),
                   bridge.anthropic_messages_to_norm(None, [{"role": "user", "content": parts}])[0]["text"],
                   bridge._anthropic_inner_to_text(parts)):
        assert "part-198\npart-199" in output
        assert "part-200" not in output and "content truncated" in output


def test_mixed_responses_output_redacts_and_preserves_order():
    assert json.loads(rb.normalize_tool_output([{"count": 3, "data": "PRIVATE"}])) == [
        {"count": 3, "data": "[redacted]"}]
    value = [{"type": "text", "text": "A"}, {"type": "unknown", "data": "PRIVATE"}, "B"]
    output = rb.normalize_tool_output(value)
    assert output.startswith("A") and output.endswith("B")
    assert "redacted" in output and "PRIVATE" not in output
    value[1] = {"type": "input_image", "image_url": "https://example.org/PRIVATE"}
    value[2] = {"type": "text", "text": "B"}
    assert rb._message_content("assistant", value) == "A\n[image unavailable]\nB"


def test_oversize_intermediate_retains_opening():
    history = [{"role": "user", "text": "OPENING"}, {"role": "tool", "text": "x"*5000},
               {"role": "user", "text": "RECENT"}]
    prompt = bridge.flatten(history, max_chars=1000)
    assert len(prompt) <= 1000
    assert prompt.index("OPENING") < prompt.index("omitted") < prompt.index("RECENT")


def test_fragment_resumes_without_losing_older_request(monkeypatch):
    stored = [{"role": "user", "content": "goal"}, {"role": "assistant", "content": "plan"},
              {"role": "user", "content": "next"}, {"role": "assistant", "content": "working"}]
    monkeypatch.setattr(rb, "_lookup_response", lambda _: stored)
    for replay in [stored, stored[2:], stored[-1:], []]:
        request = {"previous_response_id": "resp_test", "input": replay + [stored[0]]}
        assert rb.responses_request_to_openai(request)["messages"] == stored + [stored[0]]
    assert rb._merge_history(stored, [stored[0], stored[0]], False) == stored + [stored[0]]*2


def test_empty_next_step_equivalent_but_real_differences_still_conflict():
    verdict = {"verdict": "continue", "reason": "evidence missing"}
    raw = json.dumps(verdict)
    both = raw + "\n" + json.dumps(dict(verdict, next_step=""))
    assert server._review_verdict_calc(both)[1] == "valid"
    assert server._review_verdict_calc(both + "\n" + json.dumps(
        dict(verdict, next_step="inspect")))[1] == "ambiguous"
