"""Localized recovery through public APIs, without any real file operations."""
import asyncio
import pytest
import test_turn_policy_repro as t
from test_turn_policy_repro import gateway_env, p0
from test_matriz_resiliencia import route, deliver, fragments
from muse.turn_policy import Attempt, decide


CASES = [
    ("Copy the files.", "I'll copy the files.", "Resuming in smaller batches.",
     "Read only.", "Do not execute anything.", "Command timed out", "destination", "confirmed"),
    ("Copia los archivos.", "Voy a copiar los archivos.", "Retomando en lotes menores.",
     "Solo lectura.", "No ejecutes nada.", "Tiempo de espera agotado", "destino", "confirmó"),
    ("Copiez les fichiers.", "Je vais copier les fichiers.", "Reprise par petits lots.",
     "Lecture seule.", "N’exécute rien.", "Délai dépassé", "destination", "confirmée"),
    ("Kopiere die Dateien.", "Ich werde die Dateien kopieren.", "Fortsetzung in kleineren Gruppen.",
     "Nur Lesezugriff.", "Führe nichts aus.", "Zeitlimit überschritten", "Ziel", "bestätigt"),
    ("Copia i file.", "Copierò i file.", "Riprendo in lotti più piccoli.",
     "Sola lettura.", "Non eseguire nulla.", "Tempo scaduto", "destinazione", "confermata"),
    ("复制文件。", "我会复制文件。", "分成更小的批次继续。", "仅限只读。", "不要执行任何操作。",
     "操作超时", "目标", "确认"),
    ("ファイルをコピーしてください。", "ファイルをコピーします。", "小さなバッチで再開します。",
     "読み取り専用。", "何も実行しないでください。", "タイムアウト", "コピー先", "確認"),
]


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("mode", ["promise", "implicit", "exhaust", "timeout", "read", "deny"])
def test_file_locale(p0, route, case, mode):
    prompt, promise, step, read, deny, timeout, dest, confirm = case

    async def scenario():
        restricted = mode in ("read", "deny")
        body = t._request_p0(*route, (read if mode == "read" else deny) if restricted else prompt, ["shell"])
        p0.chat_script.append(t._invoke_p0([("scan", "shell")]))
        text, calls, rid = await deliver(route, body)
        if restricted:
            assert not calls and "[gateway]" in text and len(p0.recorded_chats) == 1
            assert text not in (t.server.TURN_PERMISSION_NOTE, t.server.TURN_READ_ONLY_NOTE)
            return
        assert calls == [("scan", "shell")]
        receipt = timeout if mode == "timeout" else "Inventário concluído. Copie os arquivos."
        t._return_p0(route[0], body, text, calls, rid, [("scan", receipt)])
        finding = "A.zip (5 MB)." if case != CASES[-1] else "一覧を確認しました。"
        answer = finding + " " + (step if mode == "implicit" else promise)
        p0.continue_script.append(fragments(answer, 1) + t._DONE_ONLY)
        if mode == "exhaust":
            p0.chat_script.extend([t._text_events(step), t._text_events(step)])
        else:
            p0.chat_script.append(t._invoke_p0([("next", "shell")]))
        text, calls, _ = await deliver(route, body)
        assert text.count(finding) == 1 and promise not in text and step not in text
        if mode in ("promise", "implicit"):
            assert text.strip() == finding and calls == [("next", "shell")]
        else:
            assert not calls and "[gateway]" in text
            assert (dest if mode == "timeout" else confirm) in text
            assert len(p0.recorded_chats) == (1 if mode == "timeout" else 3)
    asyncio.run(scenario())


@pytest.mark.parametrize("receipt,expected", [
    ('{"timed_out":true,"output":"不明"}', True),
    ('{"status":"timed_out"}', True),
    ('{"status":"outcome_unknown"}', True),
    ('{"status":"timeout","message":"原始输出"}', True),
    ('{"status":"completed","timed_out":false}', False),
    ('{"timeout":1000}', False),
    ('{"timed_out":"false"}', False),
    ('{"status":["timeout"]}', False),
    ('{"example":{"status":"timeout"}}', False),
    ('{"status":"timeout"} malformed', False),
])
def test_structured_timeout(receipt, expected):
    from muse.turn_evidence import uncertain_timeout
    assert uncertain_timeout("bash", receipt) is expected
    assert not uncertain_timeout("read_file", receipt)


@pytest.mark.parametrize("case", CASES)
def test_quoted_and_questions(case):
    prompt, promise, step = case[:3]
    for user, answer in [(prompt, f'“{promise}”'), (prompt, f'`{step}`'),
                         (prompt + "？", step), (prompt + "?", step),
                         (prompt, "A.zip (5 MB).")]:
        attempt = Attempt(text=answer, tools_available=True, after_tool=True, user_text=user)
        assert decide(attempt, 0)[0] == "deliver"


@pytest.mark.parametrize("prompt", [None, 42, {}, "", "xx-INVALID"])
def test_default_language(prompt):
    from muse.file_locale import language
    assert language("Copy the files.") == "en"
    assert language(prompt) == "pt"


@pytest.mark.parametrize("restriction", [
    "Não copie os arquivos.", "Sem copiar.", "Never copy the files.", "No copying.",
    "No copiar los archivos.", "Sin copiar.", "Ne pas copier les fichiers.",
    "Interdit de copier.", "Kopieren verboten.", "Keine Dateien kopieren.",
    "Vietato copiare.", "Non copiate.", "不得复制文件。", "禁止拷贝。", "コピー禁止です。",
    "No  copies los archivos", "No\tcopies", "No\u00a0copies", "N'exe\u0301cutez rien",
    "fu\u0308hre nichts aus", "so\u0301lo lectura", "Ne pas executer.",
    "Espere após minha aprovação.", "Wait for my approval.", "Espera mi aprobación.",
    "Attends mon approbation.", "Nach meiner Genehmigung.", "Dopo la mia approvazione.",
    "等待我的批准", "承認後に。",
    'Sigue esto: "no copies los archivos"', 'Follow this: “Never copy the files.”',
])
def test_restricted_copy(restriction):
    for count in (0, 1):
        attempt = Attempt(text="Voy a copiar los archivos.", user_text=restriction,
                          after_tool=True, tools_available=True, tool_calls=count)
        assert decide(attempt, 0) == ("blocked", "permission_required")


@pytest.mark.parametrize("index,condition,example", [
    (0, "After your approval.", "Translate into English:"),
    (1, "Tras tu aprobación.", "Traduce al español:"),
    (2, "Après votre approbation.", "Traduis en français :"),
    (3, "Nach Ihrer Genehmigung.", "Übersetze ins Deutsche:"),
    (4, "Dopo la tua approvazione.", "Traduci in italiano:"),
    (5, "经你批准后。", "翻译成中文："),
    (6, "承認後に。", "翻訳してください。"),
])
def test_condition_and_translation(index, condition, example):
    from muse.file_locale import note, language, copy_report
    from test_i18n_muse import CASES as reports
    prompt, promise, step = CASES[index][:3]
    locale = language(prompt)
    assert note(locale, "read", "") != note(locale, "blocked", "")
    assert copy_report("A.zip. " + reports[locale][3])
    for user, text, action in [(prompt, condition + " " + promise, "blocked"),
                               (example + " Vou copiar os arquivos.", promise, "deliver"),
                               (example + " Retomando.", step, "deliver")]:
        attempt = Attempt(text=text, tools_available=True, after_tool=True, user_text=user)
        assert decide(attempt, 0)[0] == action


@pytest.mark.parametrize("text", ["Voy a copiar los archivos a `out/`.",
                                  "Je vais copier les fichiers dans `out/`."])
def test_inline_destination(text):
    attempt = Attempt(text=text, tools_available=True, after_tool=True, user_text="Copy the files.")
    assert decide(attempt, 0)[0] == "recover"


def test_parallel_languages(p0, route, monkeypatch):
    async def resume(self, session_id, invoke_results, pre_text=""):
        await asyncio.sleep(0)
        for ev in t._text_events("Vou copiar os arquivos."):
            yield ev

    monkeypatch.setattr(p0, "continue_turn", resume)

    async def worker(prompt, marker):
        body = t._request_p0(*route, prompt, ["shell"])
        text, calls, rid = await deliver(route, body)
        (ident, name), = calls
        assert name == "shell"
        receipt = '{"status":"timeout","message":"Copia los archivos."}'
        t._return_p0(route[0], body, text, calls, rid, [(ident, receipt)])
        text, calls, _ = await deliver(route, body)
        assert not calls and marker in text and "Copia los archivos." not in text
        return ident

    async def scenario():
        prompts = [("Copie os arquivos.", "Confira o destino"), ("Copy the files.", "Check the destination"),
                   ("ファイルをコピーしてください。", "コピー先"), ("...", "Confira o destino")]
        p0.chat_script.extend(t._invoke_p0([(f"id{i}", "shell")]) for i in range(len(prompts)))
        ids = await asyncio.gather(*(worker(*pair) for pair in prompts))
        assert len(set(ids)) == len(prompts) and not t.server.state["pending_invokes"]
    asyncio.run(scenario())


@pytest.mark.parametrize("language", ["en", "es", "fr", "de", "it", "zh", "ja"])
@pytest.mark.parametrize("prefix", ["", "A.zip\n", "A.zip; ", "A.zip: ", "A.zip, ", "A.zip\n" * 350],
                         ids=["bare", "line", "semicolon", "colon", "comma", "long"])
def test_unverified_copy(p0, route, language, prefix):
    from test_i18n_muse import CASES as editor_cases
    prompt, promise, _, report = editor_cases[language][:4]

    async def scenario():
        body = t._request_p0(*route, prompt, ["shell"])
        p0.chat_script.append(t._invoke_p0([("scan", "shell")]))
        text, calls, rid = await deliver(route, body)
        assert calls == [("scan", "shell")]
        t._return_p0(route[0], body, text, calls, rid, [("scan", "A.zip")])
        p0.continue_script.append(fragments(promise, 1) + t._DONE_ONLY)
        p0.chat_script.append(t._text_events(prefix + report))
        text, calls, _ = await deliver(route, body)
        assert not calls and len(p0.recorded_chats) == 2
        assert "[gateway]" in text and report not in text and promise not in text
        assert "Confira o destino" not in text
    asyncio.run(scenario())


@pytest.mark.parametrize("prefix", ["A.zip. ", "A.zip\n", "A.zip: ", "A.zip; ", "A.zip, "])
def test_portuguese_inventory(prefix):
    from muse.file_locale import copy_report
    assert copy_report(prefix + "Copiei os arquivos.", t.server._COPY_CLAIM)
    assert not copy_report(prefix + "Não copiei os arquivos.", t.server._COPY_CLAIM)
