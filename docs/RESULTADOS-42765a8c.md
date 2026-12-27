# Validação de Responses — correção da revisão `42765a8cd689a63c1d14cf1f4ea6bb883e607fb9dd66c9853d717cedfbe0bf78`

O [relatório executado](P0-42765a8c.md) foi finalizado antes dos testes. SHA-256 de todos os seus 390764 bytes: `85515583d4144560d76e66748af4bbd238b309c2164cd451523ade7718d45ded`. Este recibo é separado para preservar exatamente o arquivo lido em cada execução.
Cada comando verificou os dois arquivos de entrada contra a cópia local preservada antes das edições e os anexos, e comparou a árvore corrigida com os 139 arquivos do checkout.
Para comparar com outra exportação da entrega corrigida, use `.venv\Scripts\python.exe -B docs/auditar_p0_42765a8c.py check --delivery CAMINHO_DA_EXPORTACAO`. Para a revisão de entrada, use `--submitted` com a raiz que contém os dois arquivos originais.

Controle de integridade: uma exportação ZIP local temporária dos cinco arquivos
foi extraída e conferida com `--delivery`: 5/5 idênticos. Após acrescentar um único
byte ao relatório da cópia temporária, o auditor rejeitou a comparação. O caminho
`.git/before4276` utilizado em `--submitted` é uma cópia do checkout local antes
das edições, não uma exportação baixada do verificador externo. A comparação com
uma exportação externa pode ser executada com os mesmos parâmetros.

SHA-256 dos arquivos da correção (antes de gerar este recibo):

```text
ffd50afd4a04dab37036bcc86249036b4a607613be592e9838c6578e63a2b66e  docs/COMPACTION.md
85515583d4144560d76e66748af4bbd238b309c2164cd451523ade7718d45ded  docs/P0-42765a8c.md
6847fba7747703d6fc9c7d106828c442f120b6a902894f35297ea632f7a2caf2  docs/auditar_p0_42765a8c.py
66d905ae0b3979c8ab01046c460af12c1d4046374867bfbd0473d563c24e1741  server.py
1cf3b47532c9d3ef1c0b3518f4f80d9ca3a4caf1d75ce320f5a973904cbb1c34  tests/test_compaction_http.py
```

## Novas execuções da correção

O 502 das três sondas é a rejeição esperada da frase de falha. `scheduler` roda o inicializador sem criar tarefa. O cliente ASGI é sintético. Seleção, terminal manual e aplicação em segundo plano no Desktop 2.6.6 continuam sem confirmação em campo.

### core

```text
42765a8cd689a63c1d14cf1f4ea6bb883e607fb9dd66c9853d717cedfbe0bf78 core 2026-12-27T13:20:48.442453+00:00
SHA-256 do relatório em leitura: 85515583d4144560d76e66748af4bbd238b309c2164cd451523ade7718d45ded
P0-0f584900.md 366575 bytes bfc1db0a114db762166fdacf373a9e7b725fa907758d7fe7aab3d7b6c8eb480f anexo == checkout == cópia recebida
auditar_p0_0f584900.py 4838 bytes eab4c8296b89ff4585e586682478dfb7b11b36336bc7e2f5f76bfe400d0398b4 anexo == checkout == cópia recebida
docs/COMPACTION.md 9bea4966bf12a25cf281014dfbf4629b43e09f86efddd53389d978f0370a9613 -> ffd50afd4a04dab37036bcc86249036b4a607613be592e9838c6578e63a2b66e
server.py 43be1674a8e8549bfa0362f8bf8465045bffd1c3212a29f503ee3c48a5ebca1d -> 66d905ae0b3979c8ab01046c460af12c1d4046374867bfbd0473d563c24e1741
tests/test_compaction_http.py 0799e3ffc86137b1bb09109058a4e45f8f0e94a1a5df287e3e780cc6fd678ca5 -> 1cf3b47532c9d3ef1c0b3518f4f80d9ca3a4caf1d75ce320f5a973904cbb1c34
P0-6373062f-assistente.patch OK
P0-6373062f-rota.patch OK
P0-6373062f-testes.patch OK
SHA-256 OK: 25 do manifesto + 2 testes adicionais
cópia == checkout 139 4696c6dce58b06490f71d689a1eb49da2bd14e9d2e05a0624b42ec078bdcea00
2026-12-27T13:20:51.686857+00:00 .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_compaction_urgente.py tests/test_compaction_isolation.py tests/test_compaction_scenarios.py tests/test_sessao_longa_ensaio.py tests/test_muse_facil.py
................................................................. [ 69%]
............................                         [100%]
93 passed, 27 subtests passed in 5.27s
2026-12-27T13:20:58.022467+00:00 exit = 0
cópia == checkout 139 4696c6dce58b06490f71d689a1eb49da2bd14e9d2e05a0624b42ec078bdcea00
P0-0f584900.md 366575 bytes bfc1db0a114db762166fdacf373a9e7b725fa907758d7fe7aab3d7b6c8eb480f anexo == checkout == cópia recebida
auditar_p0_0f584900.py 4838 bytes eab4c8296b89ff4585e586682478dfb7b11b36336bc7e2f5f76bfe400d0398b4 anexo == checkout == cópia recebida
```

### matrix

```text
42765a8cd689a63c1d14cf1f4ea6bb883e607fb9dd66c9853d717cedfbe0bf78 matrix 2026-12-27T13:20:48.466234+00:00
SHA-256 do relatório em leitura: 85515583d4144560d76e66748af4bbd238b309c2164cd451523ade7718d45ded
P0-0f584900.md 366575 bytes bfc1db0a114db762166fdacf373a9e7b725fa907758d7fe7aab3d7b6c8eb480f anexo == checkout == cópia recebida
auditar_p0_0f584900.py 4838 bytes eab4c8296b89ff4585e586682478dfb7b11b36336bc7e2f5f76bfe400d0398b4 anexo == checkout == cópia recebida
docs/COMPACTION.md 9bea4966bf12a25cf281014dfbf4629b43e09f86efddd53389d978f0370a9613 -> ffd50afd4a04dab37036bcc86249036b4a607613be592e9838c6578e63a2b66e
server.py 43be1674a8e8549bfa0362f8bf8465045bffd1c3212a29f503ee3c48a5ebca1d -> 66d905ae0b3979c8ab01046c460af12c1d4046374867bfbd0473d563c24e1741
tests/test_compaction_http.py 0799e3ffc86137b1bb09109058a4e45f8f0e94a1a5df287e3e780cc6fd678ca5 -> 1cf3b47532c9d3ef1c0b3518f4f80d9ca3a4caf1d75ce320f5a973904cbb1c34
P0-6373062f-assistente.patch OK
P0-6373062f-rota.patch OK
P0-6373062f-testes.patch OK
SHA-256 OK: 25 do manifesto + 2 testes adicionais
cópia == checkout 139 4696c6dce58b06490f71d689a1eb49da2bd14e9d2e05a0624b42ec078bdcea00
2026-12-27T13:20:51.729775+00:00 .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py
........................................................................ [  6%]
........................................................................ [ 12%]
........................................................................ [ 18%]
........................................................................ [ 24%]
........................................................................ [ 30%]
........................................................................ [ 36%]
........................................................................ [ 42%]
........................................................................ [ 48%]
........................................................................ [ 55%]
........................................................................ [ 61%]
........................................................................ [ 67%]
........................................................................ [ 73%]
........................................................................ [ 79%]
........................................................................ [ 85%]
........................................................................ [ 91%]
........................................................................ [ 97%]
........................                                                 [100%]
1176 passed in 12.85s
2026-12-27T13:21:05.656202+00:00 exit = 0
cópia == checkout 139 4696c6dce58b06490f71d689a1eb49da2bd14e9d2e05a0624b42ec078bdcea00
P0-0f584900.md 366575 bytes bfc1db0a114db762166fdacf373a9e7b725fa907758d7fe7aab3d7b6c8eb480f anexo == checkout == cópia recebida
auditar_p0_0f584900.py 4838 bytes eab4c8296b89ff4585e586682478dfb7b11b36336bc7e2f5f76bfe400d0398b4 anexo == checkout == cópia recebida
```

### suite

```text
42765a8cd689a63c1d14cf1f4ea6bb883e607fb9dd66c9853d717cedfbe0bf78 suite 2026-12-27T13:20:46.431069+00:00
SHA-256 do relatório em leitura: 85515583d4144560d76e66748af4bbd238b309c2164cd451523ade7718d45ded
P0-0f584900.md 366575 bytes bfc1db0a114db762166fdacf373a9e7b725fa907758d7fe7aab3d7b6c8eb480f anexo == checkout == cópia recebida
auditar_p0_0f584900.py 4838 bytes eab4c8296b89ff4585e586682478dfb7b11b36336bc7e2f5f76bfe400d0398b4 anexo == checkout == cópia recebida
docs/COMPACTION.md 9bea4966bf12a25cf281014dfbf4629b43e09f86efddd53389d978f0370a9613 -> ffd50afd4a04dab37036bcc86249036b4a607613be592e9838c6578e63a2b66e
server.py 43be1674a8e8549bfa0362f8bf8465045bffd1c3212a29f503ee3c48a5ebca1d -> 66d905ae0b3979c8ab01046c460af12c1d4046374867bfbd0473d563c24e1741
tests/test_compaction_http.py 0799e3ffc86137b1bb09109058a4e45f8f0e94a1a5df287e3e780cc6fd678ca5 -> 1cf3b47532c9d3ef1c0b3518f4f80d9ca3a4caf1d75ce320f5a973904cbb1c34
P0-6373062f-assistente.patch OK
P0-6373062f-rota.patch OK
P0-6373062f-testes.patch OK
SHA-256 OK: 25 do manifesto + 2 testes adicionais
cópia == checkout 139 4696c6dce58b06490f71d689a1eb49da2bd14e9d2e05a0624b42ec078bdcea00
2026-12-27T13:20:50.003016+00:00 .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests
........................................................................ [  2%]
.........................s.............................................. [  4%]
........................................................................ [  6%]
........................................................................ [  8%]
........................................................................ [ 11%]
........................................................................ [ 13%]
........................................................................ [ 15%]
........................................................................ [ 17%]
........................................................................ [ 20%]
........................................................................ [ 22%]
........................................................................ [ 24%]
........................................................................ [ 26%]
........................................................................ [ 29%]
........................................................................ [ 31%]
........................................................................ [ 33%]
........................................................................ [ 35%]
........................................................................ [ 38%]
........................................................................ [ 40%]
........................................................................ [ 42%]
........................................................................ [ 44%]
........................................................................ [ 46%]
........................................................................ [ 49%]
........................................................................ [ 51%]
........................................................................ [ 53%]
........................................................................ [ 55%]
.s...................................................................... [ 58%]
........................................................................ [ 60%]
..................................................................................................................... [ 64%]
..........................................s............................. [ 66%]
......................s................................................. [ 68%]
........................................................................ [ 70%]
........................................................................ [ 72%]
........................................................................ [ 75%]
........................................................................ [ 77%]
........................................................................ [ 79%]
........................................................................ [ 81%]
........................................................................ [ 84%]
........................................................................ [ 86%]
........................................................................ [ 88%]
........................................................................ [ 90%]
........................................................................ [ 93%]
........................................................................ [ 95%]
........................................................................ [ 97%]
........................................................................ [ 99%]
.....                                                                    [100%]
=========================== short test summary info ===========================
SKIPPED [1] tests\test_backup_security.py:234: sem permissao para criar symlink/schar neste Windows
SKIPPED [1] tests\test_keepalive.py:751: ACL do Windows, sem modo POSIX
SKIPPED [1] tests\test_presence.py:117: sem permissao para symlink neste ambiente
SKIPPED [1] tests\test_probe_attachment_acceptance.py:384: sem permissao para symlink neste ambiente
3214 passed, 4 skipped, 27 subtests passed in 466.67s (0:07:46)
2026-12-27T13:28:38.768891+00:00 exit = 0
cópia == checkout 139 4696c6dce58b06490f71d689a1eb49da2bd14e9d2e05a0624b42ec078bdcea00
P0-0f584900.md 366575 bytes bfc1db0a114db762166fdacf373a9e7b725fa907758d7fe7aab3d7b6c8eb480f anexo == checkout == cópia recebida
auditar_p0_0f584900.py 4838 bytes eab4c8296b89ff4585e586682478dfb7b11b36336bc7e2f5f76bfe400d0398b4 anexo == checkout == cópia recebida
```

### probe

```text
42765a8cd689a63c1d14cf1f4ea6bb883e607fb9dd66c9853d717cedfbe0bf78 probe 2026-12-27T13:20:49.399848+00:00
SHA-256 do relatório em leitura: 85515583d4144560d76e66748af4bbd238b309c2164cd451523ade7718d45ded
P0-0f584900.md 366575 bytes bfc1db0a114db762166fdacf373a9e7b725fa907758d7fe7aab3d7b6c8eb480f anexo == checkout == cópia recebida
auditar_p0_0f584900.py 4838 bytes eab4c8296b89ff4585e586682478dfb7b11b36336bc7e2f5f76bfe400d0398b4 anexo == checkout == cópia recebida
docs/COMPACTION.md 9bea4966bf12a25cf281014dfbf4629b43e09f86efddd53389d978f0370a9613 -> ffd50afd4a04dab37036bcc86249036b4a607613be592e9838c6578e63a2b66e
server.py 43be1674a8e8549bfa0362f8bf8465045bffd1c3212a29f503ee3c48a5ebca1d -> 66d905ae0b3979c8ab01046c460af12c1d4046374867bfbd0473d563c24e1741
tests/test_compaction_http.py 0799e3ffc86137b1bb09109058a4e45f8f0e94a1a5df287e3e780cc6fd678ca5 -> 1cf3b47532c9d3ef1c0b3518f4f80d9ca3a4caf1d75ce320f5a973904cbb1c34
P0-6373062f-assistente.patch OK
P0-6373062f-rota.patch OK
P0-6373062f-testes.patch OK
SHA-256 OK: 25 do manifesto + 2 testes adicionais
cópia == checkout 139 4696c6dce58b06490f71d689a1eb49da2bd14e9d2e05a0624b42ec078bdcea00
2026-12-27T13:20:52.665799+00:00 .venv\Scripts\python.exe -B tests/probe_compaction_startup.py
441 INFO: PyInstaller: 6.22.3, contrib hooks: 2026.11
442 INFO: Python: 3.11.18
462 INFO: Platform: Windows-10-10.0.26200-SP0
462 INFO: Python environment: <workspace>\.venv
470 INFO: wrote <copy>\.venv\p0-probe-fe569qok\MuseGateway.spec
MuseGateway.exe SHA256 20c2b9397bf9523874f5b80dda3fb4923f45de0fa40fecd1beb98780779d19d5
python frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798377696.9226928, "turn_id": "7f3b641b330247c7", "dur_ms": 62, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
portable frozen=True HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798377699.955104, "turn_id": "b0fd501b362a4ce6", "dur_ms": 16, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
scheduler frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798377701.5611658, "turn_id": "2bc8d1379c874d8f", "dur_ms": 62, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
2026-12-27T13:21:41.996890+00:00 exit = 0
cópia == checkout 139 4696c6dce58b06490f71d689a1eb49da2bd14e9d2e05a0624b42ec078bdcea00
P0-0f584900.md 366575 bytes bfc1db0a114db762166fdacf373a9e7b725fa907758d7fe7aab3d7b6c8eb480f anexo == checkout == cópia recebida
auditar_p0_0f584900.py 4838 bytes eab4c8296b89ff4585e586682478dfb7b11b36336bc7e2f5f76bfe400d0398b4 anexo == checkout == cópia recebida
```

## Git final (stdout)

```text
$ git rev-parse HEAD
9be6e35cb6d830ea5475b9c4d58105113eb34324
exit = 0
$ git diff --check
exit = 0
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
?? docs/AUDITORIA-P0-9a1a4978.md
?? docs/COMPACTACAO-P0-0a0a9cf8.patch
?? docs/COMPACTACAO-P0-3ff880ed-assistente.patch
?? docs/COMPACTACAO-P0-3ff880ed-gateway.patch
?? docs/COMPACTACAO-P0-6dab342d.patch
?? docs/COMPACTACAO-P0-b292c5d3.patch
?? docs/COMPACTACAO-P0-be790dbe.patch
?? docs/COMPACTACAO-P0-f2afc797.patch
?? docs/COMPACTACAO-P0.patch
?? docs/ESTADO-GIT-COMPACTACAO-P0.md
?? docs/P0-0f584900.md
?? docs/P0-42765a8c.md
?? docs/P0-6373062f-assistente.patch
?? docs/P0-6373062f-rota.patch
?? docs/P0-6373062f-testes.patch
?? docs/P0-6373062f.md
?? docs/P0-88d03e3c.md
?? docs/P0-9a1a4978.sha256
?? docs/PROVA-P0-f2afc797.md
?? docs/RESULTADOS-42765a8c.md
?? docs/VALIDACAO-COMPACTACAO-P0.md
?? docs/VALIDACAO-P0-0a0a9cf8.md
?? docs/VALIDACAO-P0-3ff880ed.md
?? docs/VALIDACAO-P0-6dab342d.md
?? docs/VALIDACAO-P0-ATUAL.md
?? docs/VALIDACAO-P0-b292c5d3.md
?? docs/VALIDACAO-P0-be790dbe.md
?? docs/VALIDACAO-P0-e9acb506.md
?? docs/auditar_p0_0f584900.py
?? docs/auditar_p0_42765a8c.py
?? docs/auditar_p0_88d03e3c.py
?? docs/auditar_p0_9a1a4978.py
?? docs/estado-externo.md
?? docs/verificar_p0_6373062f.py
?? opencode-v2.example.jsonc
?? scripts/estado_externo.py
?? tests/probe_compaction_startup.py
?? tests/test_compaction_http.py
?? tests/test_compaction_urgente.py
?? tests/test_estado_externo.py
exit = 0
```
