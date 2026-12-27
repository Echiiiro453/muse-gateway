# Restrições nulas: compatibilidade do chat e isolamento da compactação

Revisão anterior `0a0a9cf8949a93214ce49e3cdbbcf568cd5d11f06b6b187279a705d002b3b5e7`.
Para reproduzir a partir de `9be6e35cb6d830ea5475b9c4d58105113eb34324`, aplique os patches de
[assistente](COMPACTACAO-P0-3ff880ed-assistente.patch), [Gateway](COMPACTACAO-P0-3ff880ed-gateway.patch) e
[esta correção](COMPACTACAO-P0-0a0a9cf8.patch), nessa ordem, em cópia limpa.

## Comparação

Os mesmos 40 IDs de chat normal passaram no código de referência, falharam na
revisão anterior e passaram após a correção. São 9 palavras-chave e um caso
aninhado, Chat Completions e Responses, HTTP e SSE. Os pedidos têm o mesmo
esquema e mensagens do teste de rejeição, com `model=muse` e sem `request_kind`.
Cada controle exige uma chamada ao adaptador, HTTP 200, texto JSON esperado e
terminal de sucesso. Os 120 casos de compactação (incluindo Messages) exigem
HTTP 400 antes de SSE, sem abrir sessão, gerar ou armazenar. Há ainda três
controles de `null` literal válido. Os IDs foram comparados automaticamente.

Windows, Python 3.11.18, adaptador simulado, estado temporário por comando,
`PYTEST_ADDOPTS=--tb=line --show-capture=no -rs` na validação final.
Na referência foi copiado apenas `tests/test_compaction_http.py`. Na cópia
com patches foram executadas a matriz HTTP, a seleção detalhada e as sondas
(PyInstaller 6.22.3 no `PYTHONPATH` temporário). Núcleo e suíte completa
rodaram no workspace. Horários UTC, saídas combinadas, caminhos abreviados,
espaços finais e CRLF normalizados. O manifesto compara 22 arquivos antes e
depois de cada validação final: SHA-256 LF igual nas duas árvores, SHA-256
bruto local e caminho. Seguem os hashes dos patches. A confirmação no
Desktop 2.6.6 continua pendente.

## Referência

```text
2026-12-27T08:45:18.098670+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py -vv -k null_schema_keyword_normal_chat_compatibility
============================= test session starts =============================
platform win32 -- Python 3.11.18, pytest-9.2.0, pluggy-1.7.0 -- <workspace>\.venv\Scripts\python.exe
rootdir: <workspace>\.git\tmpu4470l6m
plugins: anyio-4.16.0
collecting ... collected 1115 items / 1075 deselected / 40 selected

tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[properties-http-chat] PASSED [  2%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[properties-http-responses] PASSED [  5%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[properties-sse-chat] PASSED [  7%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[properties-sse-responses] PASSED [ 10%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[required-http-chat] PASSED [ 12%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[required-http-responses] PASSED [ 15%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[required-sse-chat] PASSED [ 17%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[required-sse-responses] PASSED [ 20%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[type-http-chat] PASSED [ 22%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[type-http-responses] PASSED [ 25%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[type-sse-chat] PASSED [ 27%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[type-sse-responses] PASSED [ 30%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[enum-http-chat] PASSED [ 32%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[enum-http-responses] PASSED [ 35%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[enum-sse-chat] PASSED [ 37%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[enum-sse-responses] PASSED [ 40%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[additionalProperties-http-chat] PASSED [ 42%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[additionalProperties-http-responses] PASSED [ 45%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[additionalProperties-sse-chat] PASSED [ 47%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[additionalProperties-sse-responses] PASSED [ 50%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[items-http-chat] PASSED [ 52%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[items-http-responses] PASSED [ 55%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[items-sse-chat] PASSED [ 57%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[items-sse-responses] PASSED [ 60%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[allOf-http-chat] PASSED [ 62%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[allOf-http-responses] PASSED [ 65%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[allOf-sse-chat] PASSED [ 67%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[allOf-sse-responses] PASSED [ 70%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[anyOf-http-chat] PASSED [ 72%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[anyOf-http-responses] PASSED [ 75%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[anyOf-sse-chat] PASSED [ 77%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[anyOf-sse-responses] PASSED [ 80%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[oneOf-http-chat] PASSED [ 82%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[oneOf-http-responses] PASSED [ 85%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[oneOf-sse-chat] PASSED [ 87%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[oneOf-sse-responses] PASSED [ 90%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[nested-http-chat] PASSED [ 92%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[nested-http-responses] PASSED [ 95%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[nested-sse-chat] PASSED [ 97%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[nested-sse-responses] PASSED [100%]

===================== 40 passed, 1075 deselected in 3.62s =====================
exit = 0
2026-12-27T08:45:22.673531+00:00
```

## Antes da correção (testes novos no servidor anterior)

```text
$ python -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py -k null_schema_keyword --tb=no
FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF................................ [ 45%]
........................................................................ [ 90%]
................                                                         [100%]
=========================== short test summary info ===========================
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[properties-http-chat]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[properties-http-responses]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[properties-sse-chat]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[properties-sse-responses]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[required-http-chat]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[required-http-responses]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[required-sse-chat]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[required-sse-responses]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[type-http-chat]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[type-http-responses]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[type-sse-chat]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[type-sse-responses]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[enum-http-chat]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[enum-http-responses]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[enum-sse-chat]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[enum-sse-responses]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[additionalProperties-http-chat]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[additionalProperties-http-responses]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[additionalProperties-sse-chat]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[additionalProperties-sse-responses]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[items-http-chat]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[items-http-responses]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[items-sse-chat]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[items-sse-responses]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[allOf-http-chat]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[allOf-http-responses]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[allOf-sse-chat]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[allOf-sse-responses]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[anyOf-http-chat]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[anyOf-http-responses]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[anyOf-sse-chat]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[anyOf-sse-responses]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[oneOf-http-chat]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[oneOf-http-responses]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[oneOf-sse-chat]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[oneOf-sse-responses]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[nested-http-chat]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[nested-http-responses]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[nested-sse-chat]
FAILED tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[nested-sse-responses]
40 failed, 120 passed, 955 deselected in 2.83s
exit = 1
```


## Após a correção

```text
2026-12-27T08:46:33.587105+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py -vv -k null_schema
============================= test session starts =============================
platform win32 -- Python 3.11.18, pytest-9.2.0, pluggy-1.7.0 -- <workspace>\.venv\Scripts\python.exe
rootdir: <applied>
plugins: anyio-4.16.0
collecting ... collected 1115 items / 952 deselected / 163 selected

tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[properties-http-chat] PASSED [  0%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[properties-http-responses] PASSED [  1%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[properties-sse-chat] PASSED [  1%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[properties-sse-responses] PASSED [  2%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[required-http-chat] PASSED [  3%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[required-http-responses] PASSED [  3%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[required-sse-chat] PASSED [  4%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[required-sse-responses] PASSED [  4%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[type-http-chat] PASSED [  5%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[type-http-responses] PASSED [  6%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[type-sse-chat] PASSED [  6%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[type-sse-responses] PASSED [  7%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[enum-http-chat] PASSED [  7%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[enum-http-responses] PASSED [  8%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[enum-sse-chat] PASSED [  9%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[enum-sse-responses] PASSED [  9%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[additionalProperties-http-chat] PASSED [ 10%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[additionalProperties-http-responses] PASSED [ 11%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[additionalProperties-sse-chat] PASSED [ 11%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[additionalProperties-sse-responses] PASSED [ 12%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[items-http-chat] PASSED [ 12%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[items-http-responses] PASSED [ 13%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[items-sse-chat] PASSED [ 14%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[items-sse-responses] PASSED [ 14%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[allOf-http-chat] PASSED [ 15%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[allOf-http-responses] PASSED [ 15%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[allOf-sse-chat] PASSED [ 16%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[allOf-sse-responses] PASSED [ 17%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[anyOf-http-chat] PASSED [ 17%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[anyOf-http-responses] PASSED [ 18%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[anyOf-sse-chat] PASSED [ 19%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[anyOf-sse-responses] PASSED [ 19%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[oneOf-http-chat] PASSED [ 20%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[oneOf-http-responses] PASSED [ 20%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[oneOf-sse-chat] PASSED [ 21%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[oneOf-sse-responses] PASSED [ 22%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[nested-http-chat] PASSED [ 22%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[nested-http-responses] PASSED [ 23%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[nested-sse-chat] PASSED [ 23%]
tests/test_compaction_http.py::test_null_schema_keyword_normal_chat_compatibility[nested-sse-responses] PASSED [ 24%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[properties-legacy-http-chat] PASSED [ 25%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[properties-legacy-http-responses] PASSED [ 25%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[properties-legacy-http-anthropic] PASSED [ 26%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[properties-legacy-sse-chat] PASSED [ 26%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[properties-legacy-sse-responses] PASSED [ 27%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[properties-legacy-sse-anthropic] PASSED [ 28%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[properties-alias-http-chat] PASSED [ 28%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[properties-alias-http-responses] PASSED [ 29%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[properties-alias-http-anthropic] PASSED [ 30%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[properties-alias-sse-chat] PASSED [ 30%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[properties-alias-sse-responses] PASSED [ 31%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[properties-alias-sse-anthropic] PASSED [ 31%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[required-legacy-http-chat] PASSED [ 32%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[required-legacy-http-responses] PASSED [ 33%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[required-legacy-http-anthropic] PASSED [ 33%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[required-legacy-sse-chat] PASSED [ 34%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[required-legacy-sse-responses] PASSED [ 34%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[required-legacy-sse-anthropic] PASSED [ 35%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[required-alias-http-chat] PASSED [ 36%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[required-alias-http-responses] PASSED [ 36%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[required-alias-http-anthropic] PASSED [ 37%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[required-alias-sse-chat] PASSED [ 38%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[required-alias-sse-responses] PASSED [ 38%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[required-alias-sse-anthropic] PASSED [ 39%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[type-legacy-http-chat] PASSED [ 39%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[type-legacy-http-responses] PASSED [ 40%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[type-legacy-http-anthropic] PASSED [ 41%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[type-legacy-sse-chat] PASSED [ 41%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[type-legacy-sse-responses] PASSED [ 42%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[type-legacy-sse-anthropic] PASSED [ 42%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[type-alias-http-chat] PASSED [ 43%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[type-alias-http-responses] PASSED [ 44%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[type-alias-http-anthropic] PASSED [ 44%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[type-alias-sse-chat] PASSED [ 45%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[type-alias-sse-responses] PASSED [ 46%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[type-alias-sse-anthropic] PASSED [ 46%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[enum-legacy-http-chat] PASSED [ 47%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[enum-legacy-http-responses] PASSED [ 47%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[enum-legacy-http-anthropic] PASSED [ 48%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[enum-legacy-sse-chat] PASSED [ 49%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[enum-legacy-sse-responses] PASSED [ 49%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[enum-legacy-sse-anthropic] PASSED [ 50%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[enum-alias-http-chat] PASSED [ 50%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[enum-alias-http-responses] PASSED [ 51%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[enum-alias-http-anthropic] PASSED [ 52%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[enum-alias-sse-chat] PASSED [ 52%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[enum-alias-sse-responses] PASSED [ 53%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[enum-alias-sse-anthropic] PASSED [ 53%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[additionalProperties-legacy-http-chat] PASSED [ 54%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[additionalProperties-legacy-http-responses] PASSED [ 55%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[additionalProperties-legacy-http-anthropic] PASSED [ 55%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[additionalProperties-legacy-sse-chat] PASSED [ 56%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[additionalProperties-legacy-sse-responses] PASSED [ 57%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[additionalProperties-legacy-sse-anthropic] PASSED [ 57%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[additionalProperties-alias-http-chat] PASSED [ 58%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[additionalProperties-alias-http-responses] PASSED [ 58%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[additionalProperties-alias-http-anthropic] PASSED [ 59%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[additionalProperties-alias-sse-chat] PASSED [ 60%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[additionalProperties-alias-sse-responses] PASSED [ 60%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[additionalProperties-alias-sse-anthropic] PASSED [ 61%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[items-legacy-http-chat] PASSED [ 61%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[items-legacy-http-responses] PASSED [ 62%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[items-legacy-http-anthropic] PASSED [ 63%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[items-legacy-sse-chat] PASSED [ 63%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[items-legacy-sse-responses] PASSED [ 64%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[items-legacy-sse-anthropic] PASSED [ 65%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[items-alias-http-chat] PASSED [ 65%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[items-alias-http-responses] PASSED [ 66%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[items-alias-http-anthropic] PASSED [ 66%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[items-alias-sse-chat] PASSED [ 67%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[items-alias-sse-responses] PASSED [ 68%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[items-alias-sse-anthropic] PASSED [ 68%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[allOf-legacy-http-chat] PASSED [ 69%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[allOf-legacy-http-responses] PASSED [ 69%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[allOf-legacy-http-anthropic] PASSED [ 70%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[allOf-legacy-sse-chat] PASSED [ 71%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[allOf-legacy-sse-responses] PASSED [ 71%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[allOf-legacy-sse-anthropic] PASSED [ 72%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[allOf-alias-http-chat] PASSED [ 73%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[allOf-alias-http-responses] PASSED [ 73%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[allOf-alias-http-anthropic] PASSED [ 74%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[allOf-alias-sse-chat] PASSED [ 74%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[allOf-alias-sse-responses] PASSED [ 75%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[allOf-alias-sse-anthropic] PASSED [ 76%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[anyOf-legacy-http-chat] PASSED [ 76%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[anyOf-legacy-http-responses] PASSED [ 77%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[anyOf-legacy-http-anthropic] PASSED [ 77%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[anyOf-legacy-sse-chat] PASSED [ 78%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[anyOf-legacy-sse-responses] PASSED [ 79%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[anyOf-legacy-sse-anthropic] PASSED [ 79%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[anyOf-alias-http-chat] PASSED [ 80%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[anyOf-alias-http-responses] PASSED [ 80%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[anyOf-alias-http-anthropic] PASSED [ 81%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[anyOf-alias-sse-chat] PASSED [ 82%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[anyOf-alias-sse-responses] PASSED [ 82%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[anyOf-alias-sse-anthropic] PASSED [ 83%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[oneOf-legacy-http-chat] PASSED [ 84%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[oneOf-legacy-http-responses] PASSED [ 84%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[oneOf-legacy-http-anthropic] PASSED [ 85%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[oneOf-legacy-sse-chat] PASSED [ 85%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[oneOf-legacy-sse-responses] PASSED [ 86%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[oneOf-legacy-sse-anthropic] PASSED [ 87%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[oneOf-alias-http-chat] PASSED [ 87%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[oneOf-alias-http-responses] PASSED [ 88%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[oneOf-alias-http-anthropic] PASSED [ 88%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[oneOf-alias-sse-chat] PASSED [ 89%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[oneOf-alias-sse-responses] PASSED [ 90%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[oneOf-alias-sse-anthropic] PASSED [ 90%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[nested-legacy-http-chat] PASSED [ 91%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[nested-legacy-http-responses] PASSED [ 92%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[nested-legacy-http-anthropic] PASSED [ 92%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[nested-legacy-sse-chat] PASSED [ 93%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[nested-legacy-sse-responses] PASSED [ 93%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[nested-legacy-sse-anthropic] PASSED [ 94%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[nested-alias-http-chat] PASSED [ 95%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[nested-alias-http-responses] PASSED [ 95%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[nested-alias-http-anthropic] PASSED [ 96%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[nested-alias-sse-chat] PASSED [ 96%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[nested-alias-sse-responses] PASSED [ 97%]
tests/test_compaction_http.py::test_null_schema_keyword_rejected_before_generation[nested-alias-sse-anthropic] PASSED [ 98%]
tests/test_compaction_http.py::test_null_schema_data_is_valid[chat] PASSED [ 98%]
tests/test_compaction_http.py::test_null_schema_data_is_valid[responses] PASSED [ 99%]
tests/test_compaction_http.py::test_null_schema_data_is_valid[anthropic] PASSED [100%]

===================== 163 passed, 952 deselected in 2.85s =====================
exit = 0
2026-12-27T08:46:37.440201+00:00
```

## Núcleo

```text
2026-12-27T08:46:33.583031+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests/test_compaction_urgente.py tests/test_compaction_isolation.py tests/test_compaction_scenarios.py tests/test_sessao_longa_ensaio.py tests/test_muse_facil.py
................................................................. [ 69%]
............................                         [100%]
93 passed, 27 subtests passed in 4.85s
exit = 0
2026-12-27T08:46:39.435375+00:00
```

## Matriz HTTP e SSE

```text
2026-12-27T08:46:33.590126+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py
........................................................................ [  6%]
........................................................................ [ 12%]
........................................................................ [ 19%]
........................................................................ [ 25%]
........................................................................ [ 32%]
........................................................................ [ 38%]
........................................................................ [ 45%]
........................................................................ [ 51%]
........................................................................ [ 58%]
........................................................................ [ 64%]
........................................................................ [ 71%]
........................................................................ [ 77%]
........................................................................ [ 83%]
........................................................................ [ 90%]
........................................................................ [ 96%]
...................................                                      [100%]
1115 passed in 12.13s
exit = 0
2026-12-27T08:46:46.734409+00:00
```

## Suíte completa

```text
2026-12-27T08:46:33.591640+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B -m pytest -q -p no:cacheprovider tests
........................................................................ [  2%]
.........................s.............................................. [  4%]
........................................................................ [  6%]
........................................................................ [  9%]
........................................................................ [ 11%]
........................................................................ [ 13%]
........................................................................ [ 15%]
........................................................................ [ 18%]
........................................................................ [ 20%]
........................................................................ [ 22%]
........................................................................ [ 25%]
........................................................................ [ 27%]
........................................................................ [ 29%]
........................................................................ [ 31%]
........................................................................ [ 34%]
........................................................................ [ 36%]
........................................................................ [ 38%]
........................................................................ [ 41%]
........................................................................ [ 43%]
........................................................................ [ 45%]
........................................................................ [ 47%]
........................................................................ [ 50%]
........................................................................ [ 52%]
........................................................................ [ 54%]
............s........................................................... [ 57%]
........................................................................ [ 59%]
............................................... [ 60%]
...................................................................... [ 63%]
.....................................................s.................. [ 65%]
.................................s...................................... [ 67%]
........................................................................ [ 69%]
........................................................................ [ 72%]
........................................................................ [ 74%]
........................................................................ [ 76%]
........................................................................ [ 78%]
........................................................................ [ 81%]
........................................................................ [ 83%]
........................................................................ [ 85%]
........................................................................ [ 88%]
........................................................................ [ 90%]
........................................................................ [ 92%]
........................................................................ [ 94%]
........................................................................ [ 97%]
........................................................................ [ 99%]
................                                                         [100%]
=========================== short test summary info ===========================
SKIPPED [1] tests\test_backup_security.py:234: sem permissao para criar symlink/schar neste Windows
SKIPPED [1] tests\test_keepalive.py:751: ACL do Windows, sem modo POSIX
SKIPPED [1] tests\test_presence.py:117: sem permissao para symlink neste ambiente
SKIPPED [1] tests\test_probe_attachment_acceptance.py:384: sem permissao para symlink neste ambiente
3153 passed, 4 skipped, 27 subtests passed in 485.17s (0:08:05)
exit = 0
2026-12-27T08:54:40.747793+00:00
```

## Inicializadores

```text
2026-12-27T08:46:31.567159+00:00
$ "<workspace>\.venv\Scripts\python.exe" -B tests/probe_compaction_startup.py
436 INFO: PyInstaller: 6.22.3, contrib hooks: 2026.11
436 INFO: Python: 3.11.18
457 INFO: Platform: Windows-10-10.0.26200-SP0
458 INFO: Python environment: <workspace>\.venv
469 INFO: wrote <applied>\.venv\p0-probe-3f8jwsnm\MuseGateway.spec
MuseGateway.exe SHA256 5434aa1d7150ace4d7fd6c36078cc1ea356e2ac146815cea921e8c3cd59316e3
python frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798361235.9499605, "turn_id": "ee2505e8534c4a1c", "dur_ms": 31, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
portable frozen=True HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798361238.9403026, "turn_id": "c596afc9fb4545d9", "dur_ms": 16, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
scheduler frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798361240.6084945, "turn_id": "9c1c81d05af74801", "dur_ms": 31, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
exit = 0
2026-12-27T08:47:21.047999+00:00
```

## Manifesto

```text
b5d4cd3315cd87ea5712aab24eabec5a3e3b74cf845b6be61c1324a5505bb8fd  b5d4cd3315cd87ea5712aab24eabec5a3e3b74cf845b6be61c1324a5505bb8fd  README.md
d69ee782d3323d76cf21067e9228d36b9d7e5e15d3624f9c92a80f22ba81cc30  d69ee782d3323d76cf21067e9228d36b9d7e5e15d3624f9c92a80f22ba81cc30  README.pt-BR.md
a8ffdbd052aa808059298381149ddfca99be18f54bd4a10f291f4bc334dc7c7e  a8ffdbd052aa808059298381149ddfca99be18f54bd4a10f291f4bc334dc7c7e  docs/COMPACTION.md
ed2362fff0c6be8951a1e0a24f0d22b5860808a37c622f8f25669a764a5c10dc  ed2362fff0c6be8951a1e0a24f0d22b5860808a37c622f8f25669a764a5c10dc  docs/muse-facil.md
0ab4ae964f0058cbc10cb147d47bcc96d6f5d17902eb359a30cc1258869d03ca  0ab4ae964f0058cbc10cb147d47bcc96d6f5d17902eb359a30cc1258869d03ca  muse/bridge.py
530df369ad57a20b904a80912c03336b6cb578855a1ea17f969374a92fba964a  530df369ad57a20b904a80912c03336b6cb578855a1ea17f969374a92fba964a  muse/client.py
10c1835443e3f2de783322e9610492d8b840757847d6c1e8e3d00f9e433fe209  10c1835443e3f2de783322e9610492d8b840757847d6c1e8e3d00f9e433fe209  muse/responses_bridge.py
4e95bcab4752e3d94b3dd463e3d94526c0344bb4ae5f92c0ea1881e393d97417  6b61f6e6b7ca6f91f373e65beda4ae34f42380d2a39ceb2899d528128bea3a02  scripts/muse_facil.py
fc4a3bc5261f6e46c1a31a764e4b3b66447c386ccfa3302555f62924672c1be4  635e52c09d8289b782e190da595600728ff6b50ebc44e872479d1243cd72ed5f  server.py
585ff3dea3a6951ab8e9d56319f2b4da38d5a7bbae19e3288461b5334a1a208d  585ff3dea3a6951ab8e9d56319f2b4da38d5a7bbae19e3288461b5334a1a208d  tests/test_compaction_isolation.py
4c3a5bd151f0aef65e06f112a93eaf5b13f07c4e6603d1e58b0873e51f3da341  4c3a5bd151f0aef65e06f112a93eaf5b13f07c4e6603d1e58b0873e51f3da341  tests/test_muse_facil.py
991fcbc225235f61bc19a05ff9b4e10506f8b21bd416833a6b7c4186331bda12  991fcbc225235f61bc19a05ff9b4e10506f8b21bd416833a6b7c4186331bda12  tests/test_recuperacao_estabilidade.py
622aa471c338ad0c0b5e7ae33b80ee1e7f1fb12adc961689d57c7cad4762e8bd  622aa471c338ad0c0b5e7ae33b80ee1e7f1fb12adc961689d57c7cad4762e8bd  tests/test_response_store.py
04b50e829f027cd9830791314757a0a047e5ddf82c06d26986fee1268ac92806  04b50e829f027cd9830791314757a0a047e5ddf82c06d26986fee1268ac92806  tests/test_sessao_longa_ensaio.py
1ed6b2ebc11651ebd8d245e2709058cfcd13065a68378c13cbd33cae41eb0d90  1ed6b2ebc11651ebd8d245e2709058cfcd13065a68378c13cbd33cae41eb0d90  opencode-v2.example.jsonc
c23feb3dc67e4a0a2ebc7b5f639a907df1261f7d1d63e1ee2746eab12daac6b5  c23feb3dc67e4a0a2ebc7b5f639a907df1261f7d1d63e1ee2746eab12daac6b5  tests/test_compaction_http.py
2354b83d8718be04256d924585f254d1824b488747fcd9bc4abd7645894c5efa  2354b83d8718be04256d924585f254d1824b488747fcd9bc4abd7645894c5efa  tests/test_compaction_urgente.py
97516f9e39038a285eb6c7a135867caaa3632980cfe8c8ae49cc1a63a7dc250f  97516f9e39038a285eb6c7a135867caaa3632980cfe8c8ae49cc1a63a7dc250f  tests/probe_compaction_startup.py
604d70fa9cda81e054e3c09785bf09050bddf8b3c5a1f306e9bd89e75f3d2499  604d70fa9cda81e054e3c09785bf09050bddf8b3c5a1f306e9bd89e75f3d2499  scripts/start_gateway.cmd
5ec6be026d1d0d23deeb38f6b2244f5761dc68a67092ee046beb155a55fa6f73  5ec6be026d1d0d23deeb38f6b2244f5761dc68a67092ee046beb155a55fa6f73  tests/test_compaction_scenarios.py
6a53aa970ac63dff081638ef6093ba91787673e237a2cb828a74c337b7afc123  6a53aa970ac63dff081638ef6093ba91787673e237a2cb828a74c337b7afc123  tests/test_turn_policy_repro.py
cbc52caceab653c9c2d683ee43601e150217337b82fd40aeb0924f267422979a  cbc52caceab653c9c2d683ee43601e150217337b82fd40aeb0924f267422979a  tests/conftest.py
13f5eaa60aaa3a9d0e180774ae0126dced2f74c6a5a46300a928bbbc5047022b  COMPACTACAO-P0-3ff880ed-assistente.patch
fd49a3766edcbf1ac37eb0d65f1608f5d10a7081378caabc30bb74b63678b4a6  COMPACTACAO-P0-3ff880ed-gateway.patch
7134bf3048b9043fcd8687ce6f83548dffa6a4e66e4ddf372fdd57838d5442f6  COMPACTACAO-P0-0a0a9cf8.patch
```

## Aplicação

```text
2026-12-27T08:45:59.504969+00:00
$ git apply --no-index "<workspace>\docs\COMPACTACAO-P0-3ff880ed-assistente.patch"
exit = 0
2026-12-27T08:45:59.625345+00:00
2026-12-27T08:45:59.625345+00:00
$ git apply --no-index "<workspace>\docs\COMPACTACAO-P0-3ff880ed-gateway.patch"
exit = 0
2026-12-27T08:45:59.972694+00:00
2026-12-27T08:45:59.972694+00:00
$ git apply --no-index "<workspace>\docs\COMPACTACAO-P0-0a0a9cf8.patch"
exit = 0
2026-12-27T08:46:00.108710+00:00
2026-12-27T08:46:00.108710+00:00
$ git apply --stat "<workspace>\docs\COMPACTACAO-P0-0a0a9cf8.patch"
 docs/COMPACTION.md            |    6 ++--
 server.py                     |   69 +++++++++++++++++++++++------------------
 tests/test_compaction_http.py |   40 ++++++++++++++++++------
 3 files changed, 72 insertions(+), 43 deletions(-)
exit = 0
2026-12-27T08:46:00.202385+00:00
2026-12-27T08:46:00.202385+00:00
$ git apply --reverse --check "<workspace>\docs\COMPACTACAO-P0-0a0a9cf8.patch"
exit = 0
2026-12-27T08:46:00.280989+00:00
```

## Git final

```text
2026-12-27T08:55:15.560471+00:00
$ git rev-parse HEAD
9be6e35cb6d830ea5475b9c4d58105113eb34324
exit = 0
2026-12-27T08:55:15.644674+00:00
2026-12-27T08:55:15.644674+00:00
$ git diff --check
warning: in the working copy of 'README.md', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'README.pt-BR.md', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'docs/COMPACTION.md', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'docs/muse-facil.md', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'muse/bridge.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'muse/client.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'muse/responses_bridge.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'scripts/muse_facil.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'server.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'tests/test_compaction_isolation.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'tests/test_muse_facil.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'tests/test_recuperacao_estabilidade.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'tests/test_response_store.py', LF will be replaced by CRLF the next time Git touches it
warning: in the working copy of 'tests/test_sessao_longa_ensaio.py', LF will be replaced by CRLF the next time Git touches it
exit = 0
2026-12-27T08:55:15.787174+00:00
2026-12-27T08:55:15.787174+00:00
$ git status --short
 M README.md
 M README.pt-BR.md
 M docs/COMPACTION.md
 M docs/muse-facil.md
 M iniciar_gateway.bat
 M muse/bridge.py
 M muse/client.py
 M muse/responses_bridge.py
 M scripts/bench_latency.py
 M scripts/muse_facil.py
 M server.py
 M tests/test_compaction_isolation.py
 M tests/test_muse_facil.py
 M tests/test_recuperacao_estabilidade.py
 M tests/test_response_store.py
 M tests/test_sessao_longa_ensaio.py
?? "Captura de tela 2026-12-16 002439.png"
?? docs/COMPACTACAO-P0-0a0a9cf8.patch
?? docs/COMPACTACAO-P0-3ff880ed-assistente.patch
?? docs/COMPACTACAO-P0-3ff880ed-gateway.patch
?? docs/COMPACTACAO-P0-6dab342d.patch
?? docs/COMPACTACAO-P0-be790dbe.patch
?? docs/COMPACTACAO-P0-f2afc797.patch
?? docs/COMPACTACAO-P0.patch
?? docs/ESTADO-GIT-COMPACTACAO-P0.md
?? docs/PROVA-P0-f2afc797.md
?? docs/VALIDACAO-COMPACTACAO-P0.md
?? docs/VALIDACAO-P0-0a0a9cf8.md
?? docs/VALIDACAO-P0-3ff880ed.md
?? docs/VALIDACAO-P0-6dab342d.md
?? docs/VALIDACAO-P0-be790dbe.md
?? docs/VALIDACAO-P0-e9acb506.md
?? docs/estado-externo.md
?? opencode-v2.example.jsonc
?? scripts/estado_externo.py
?? tests/probe_compaction_startup.py
?? tests/test_compaction_http.py
?? tests/test_compaction_urgente.py
?? tests/test_estado_externo.py
exit = 0
2026-12-27T08:55:15.884459+00:00
```
