# Auditoria P0 — revisão externa `9a1a4978af14be74f8f5f2f104545eb695db1ea473b03b3a6d0d1b0df3efc689`

Base local `git rev-parse HEAD`: `9be6e35cb6d830ea5475b9c4d58105113eb34324`. A referência externa identifica
a revisão fornecida pelo verificador, não um objeto Git local. O vínculo conferido
é com os arquivos efetivos do checkout desta auditoria. Os seis caminhos informados
na revisão constam no manifesto, inclusive os três patches que conservam o nome
da entrega anterior. `docs/COMPACTION.md` já inclui o link desta auditoria.

**Resultado:** 27/27 arquivos reconstruídos idênticos em bytes ao checkout.
O [manifesto de 139 arquivos](P0-9a1a4978.sha256) inclui todo o código Python
em `muse`, `scripts` e `tests`, arquivos auxiliares versionados dessas pastas,
servidor, inicializadores, requisitos, exemplos, patches e verificadores.
SHA-256 do manifesto em UTF-8/LF: `daf7d7087f666db092a81cc080fec89e758eba82fdc702f6bba7d21a9b372a17`.
O manifesto e este recibo são saídas, excluídos da própria medição.

## Como verificar

O [auditor](auditar_p0_9a1a4978.py) falha se o manifesto divergir do checkout.
Ele aplica os patches a `git archive` da base, restaura as quebras de linha e
compara os 25 arquivos originais e dois testes adicionais diretamente com o disco.
Somente os demais caminhos do manifesto são copiados do checkout. A comparação
dos 139 é repetida antes e depois dos testes corrigidos. Cada execução tem
diretório temporário, perfil e estado próprios. A reprodução anterior usa outro
`git archive` da base com somente `tests/test_compaction_urgente.py` adicionado.

No PowerShell, a partir da raiz (Node 24.24.0 local, PyInstaller 6.22.3 em
`.venv/p0-probe-deps-0411`; o PATH vale para o processo):

```powershell
.venv\Scripts\python.exe -B -X utf8 docs/auditar_p0_9a1a4978.py check
foreach ($mode in 'base','core','matrix','probe') {
    .venv\Scripts\python.exe -B -X utf8 docs/auditar_p0_9a1a4978.py $mode
    if ($LASTEXITCODE) { throw $mode }
}
$env:PATH = "$PWD\.venv\node24\node_modules\node\bin;$env:PATH"
.venv\Scripts\python.exe -B -X utf8 docs/auditar_p0_9a1a4978.py suite
```

## Desktop 2.6.6 — indisponível nos locais verificados

Consulta somente de metadados locais em 2026-12-27T12:47:23.212960+00:00. A instalação do Desktop
encontrada é 2.5.1. A CLI é outro executável. Não foram abertas sessões reais.
O teste de perfil sintético escolhe o alias e injeta o resumo no histórico por
conta própria. Não se observou seleção pelo Desktop, eventos de compactação
manual ou em segundo plano, nem aceite/aplicação real do resumo. Permanecem
como verificação de campo.

```powershell
Get-Process -Name OpenCode -ErrorAction SilentlyContinue | Select-Object ProcessName,ProductVersion,FileVersion -Unique | Format-Table -AutoSize
Get-ChildItem -Path "$env:LOCALAPPDATA\Programs\*opencode*\OpenCode.exe","$env:ProgramFiles\*opencode*\OpenCode.exe","${env:ProgramFiles(x86)}\*opencode*\OpenCode.exe" -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName.Replace($env:USERPROFILE,'<home>') + ' ' + $_.VersionInfo.ProductVersion }
Get-ChildItem -Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall','HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall','HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall' -ErrorAction SilentlyContinue | Where-Object {$_.GetValue('DisplayName') -like '*OpenCode*'} | ForEach-Object { 'Registro: ' + $_.GetValue('DisplayName') + ' ' + $_.GetValue('DisplayVersion') }
'PATH opencode*.exe: ' + @(Get-Command opencode*.exe -CommandType Application -ErrorAction SilentlyContinue).Count
```


```text
ProcessName ProductVersion FileVersion
----------- -------------- -----------
OpenCode    2.5.1.0        2.5.1


<home>\AppData\Local\Programs\ai.opencode.desktop\OpenCode.exe 2.5.1.0
<home>\AppData\Local\Programs\opencode-cli\opencode.exe 1.4.4
Registro: OpenCode 2.5.1 2.5.1
PATH opencode*.exe: 0
```

## Comparação direta dos arquivos dos patches e dependências

```text
SHA256 reconstruído | SHA256 checkout | caminho
ed8a7fc0636ec031389e43a705ac20614349baf18bc7c8fdb9003e0ac6f043ae  ed8a7fc0636ec031389e43a705ac20614349baf18bc7c8fdb9003e0ac6f043ae  muse/__init__.py
0ab4ae964f0058cbc10cb147d47bcc96d6f5d17902eb359a30cc1258869d03ca  0ab4ae964f0058cbc10cb147d47bcc96d6f5d17902eb359a30cc1258869d03ca  muse/bridge.py
530df369ad57a20b904a80912c03336b6cb578855a1ea17f969374a92fba964a  530df369ad57a20b904a80912c03336b6cb578855a1ea17f969374a92fba964a  muse/client.py
259926192245c5c5d3eabae8061cfec0962f3e8a5391058059dcbcc6c00ae1bb  259926192245c5c5d3eabae8061cfec0962f3e8a5391058059dcbcc6c00ae1bb  muse/metrics.py
be354848f62d4da6a79840c99b9d2853facf29d9cae304620b70d988c33d2af6  be354848f62d4da6a79840c99b9d2853facf29d9cae304620b70d988c33d2af6  muse/noise.py
94008ba59387b8855748213414b4740401c3848c9da94c7b3476746628900a6b  94008ba59387b8855748213414b4740401c3848c9da94c7b3476746628900a6b  muse/presence.py
7651d68c00b028d0c7c4841e4b6a44964172964bf4a9fb5036c7b99a1bd00d64  7651d68c00b028d0c7c4841e4b6a44964172964bf4a9fb5036c7b99a1bd00d64  muse/proto.py
0123cc722ab9100bbd5738aa705616351d73d0e1437c5d9b69f69ce9d5c3d53d  0123cc722ab9100bbd5738aa705616351d73d0e1437c5d9b69f69ce9d5c3d53d  muse/response_store.py
10c1835443e3f2de783322e9610492d8b840757847d6c1e8e3d00f9e433fe209  10c1835443e3f2de783322e9610492d8b840757847d6c1e8e3d00f9e433fe209  muse/responses_bridge.py
c4a362397370fb5cf04e75b60d8ba6d11aceff76ca0df8876c00d56242eb8cd6  c4a362397370fb5cf04e75b60d8ba6d11aceff76ca0df8876c00d56242eb8cd6  muse/task_state.py
d5e5bbc7feb0a7bac5cf1683e53700d68dfe67824e961ab7008f512af15ba3f9  d5e5bbc7feb0a7bac5cf1683e53700d68dfe67824e961ab7008f512af15ba3f9  muse/transport.py
02004de7570c226003a22e4bac27fec30b90959d3a153f561d08566fb00ae277  02004de7570c226003a22e4bac27fec30b90959d3a153f561d08566fb00ae277  muse/turn_policy.py
1ed6b2ebc11651ebd8d245e2709058cfcd13065a68378c13cbd33cae41eb0d90  1ed6b2ebc11651ebd8d245e2709058cfcd13065a68378c13cbd33cae41eb0d90  opencode-v2.example.jsonc
6b61f6e6b7ca6f91f373e65beda4ae34f42380d2a39ceb2899d528128bea3a02  6b61f6e6b7ca6f91f373e65beda4ae34f42380d2a39ceb2899d528128bea3a02  scripts/muse_facil.py
604d70fa9cda81e054e3c09785bf09050bddf8b3c5a1f306e9bd89e75f3d2499  604d70fa9cda81e054e3c09785bf09050bddf8b3c5a1f306e9bd89e75f3d2499  scripts/start_gateway.cmd
43be1674a8e8549bfa0362f8bf8465045bffd1c3212a29f503ee3c48a5ebca1d  43be1674a8e8549bfa0362f8bf8465045bffd1c3212a29f503ee3c48a5ebca1d  server.py
cbc52caceab653c9c2d683ee43601e150217337b82fd40aeb0924f267422979a  cbc52caceab653c9c2d683ee43601e150217337b82fd40aeb0924f267422979a  tests/conftest.py
97516f9e39038a285eb6c7a135867caaa3632980cfe8c8ae49cc1a63a7dc250f  97516f9e39038a285eb6c7a135867caaa3632980cfe8c8ae49cc1a63a7dc250f  tests/probe_compaction_startup.py
0799e3ffc86137b1bb09109058a4e45f8f0e94a1a5df287e3e780cc6fd678ca5  0799e3ffc86137b1bb09109058a4e45f8f0e94a1a5df287e3e780cc6fd678ca5  tests/test_compaction_http.py
585ff3dea3a6951ab8e9d56319f2b4da38d5a7bbae19e3288461b5334a1a208d  585ff3dea3a6951ab8e9d56319f2b4da38d5a7bbae19e3288461b5334a1a208d  tests/test_compaction_isolation.py
5ec6be026d1d0d23deeb38f6b2244f5761dc68a67092ee046beb155a55fa6f73  5ec6be026d1d0d23deeb38f6b2244f5761dc68a67092ee046beb155a55fa6f73  tests/test_compaction_scenarios.py
2354b83d8718be04256d924585f254d1824b488747fcd9bc4abd7645894c5efa  2354b83d8718be04256d924585f254d1824b488747fcd9bc4abd7645894c5efa  tests/test_compaction_urgente.py
4c3a5bd151f0aef65e06f112a93eaf5b13f07c4e6603d1e58b0873e51f3da341  4c3a5bd151f0aef65e06f112a93eaf5b13f07c4e6603d1e58b0873e51f3da341  tests/test_muse_facil.py
991fcbc225235f61bc19a05ff9b4e10506f8b21bd416833a6b7c4186331bda12  991fcbc225235f61bc19a05ff9b4e10506f8b21bd416833a6b7c4186331bda12  tests/test_recuperacao_estabilidade.py
622aa471c338ad0c0b5e7ae33b80ee1e7f1fb12adc961689d57c7cad4762e8bd  622aa471c338ad0c0b5e7ae33b80ee1e7f1fb12adc961689d57c7cad4762e8bd  tests/test_response_store.py
04b50e829f027cd9830791314757a0a047e5ddf82c06d26986fee1268ac92806  04b50e829f027cd9830791314757a0a047e5ddf82c06d26986fee1268ac92806  tests/test_sessao_longa_ensaio.py
6a53aa970ac63dff081638ef6093ba91787673e237a2cb828a74c337b7afc123  6a53aa970ac63dff081638ef6093ba91787673e237a2cb828a74c337b7afc123  tests/test_turn_policy_repro.py
```

## Execuções da revisão 9a1a4978

Saídas combinadas, UTC, caminhos locais abreviados e LF normalizado.
Em `base` a saída 1 do pytest é esperada. Na sonda, HTTP 502 é a rejeição
esperada da frase de falha sintética; `scheduler` executa o script do Agendador
sem registrar tarefa. A primeira suíte não encontrou Node 24 dentro da cópia;
a repetição usou o PATH acima, sem alterar o manifesto nem pular as duas sondas.
SHA-256 de node.exe: `48d1892809ac34d21aed7b21b3fbf6d6a4273b34a6637215e02f2d8fcefcb38e`.

### Antes da correção

```text
2026-12-27T12:28:43.011862+00:00 referencia externa 9a1a4978af14be74f8f5f2f104545eb695db1ea473b03b3a6d0d1b0df3efc689
checkout 139 SHA-256 daf7d7087f666db092a81cc080fec89e758eba82fdc702f6bba7d21a9b372a17
P0-6373062f-assistente.patch OK
P0-6373062f-rota.patch OK
P0-6373062f-testes.patch OK
SHA-256 OK: 25 do manifesto + 2 testes adicionais
patch == checkout (bytes): 27
base + tests/test_compaction_urgente.py 2354b83d8718be04256d924585f254d1824b488747fcd9bc4abd7645894c5efa
Python 3.11.18 pytest 9.2.0
$ .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_compaction_urgente.py tests/test_compaction_isolation.py tests/test_compaction_scenarios.py tests/test_sessao_longa_ensaio.py tests/test_muse_facil.py
F.FFF................................................................... [ 91%]
.......                                                                  [100%]
================================== FAILURES ===================================
________________ test_c01_config_v2_publica_e_seleciona_alias _________________
tests\test_compaction_urgente.py:20: in test_c01_config_v2_publica_e_seleciona_alias
    assert "muse-compaction" in models
E   AssertionError: assert 'muse-compaction' in {'muse': {'name': 'Muse', 'limit': {'context': 200000, 'output': 32768}}}
____________________ test_c03_sem_segundo_formato_no_alias ____________________
tests\test_compaction_urgente.py:50: in test_c03_sem_segundo_formato_no_alias
    assert "Estruture o resumo com, nesta ordem" not in prompt
E   AssertionError: assert 'Estruture o... nesta ordem' not in '[system ins...so pendente.'
E
E     'Estruture o resumo com, nesta ordem' is contained here:
E       o resumo]
E       Estruture o resumo com, nesta ordem:
E       1) Objetivo da tarefa.
E       2) Restricoes e formato combinados (nomes de arquivos, campos, protocolo de conferencia).
E       3) Estado REAL verificado ate agora, com contagens exatas: so conste como pronto o que foi escrito e conferido de fato....
E
E     ...Full output truncated, use '-vv' to show
_________________ test_c04_erro_nao_vira_resumo[False-False] __________________
tests\test_compaction_urgente.py:66: in test_c04_erro_nao_vira_resumo
    assert response.status_code == 502
E   assert 200 == 502
E    +  where 200 = <Response [200 OK]>.status_code
__________________ test_c04_erro_nao_vira_resumo[True-True] ___________________
tests\test_compaction_urgente.py:61: in test_c04_erro_nao_vira_resumo
    assert any(f.get("error") for f in frames)
E   assert False
E    +  where False = any(<generator object test_c04_erro_nao_vira_resumo.<locals>.<genexpr> at 0x0000016267F850E0>)
=========================== short test summary info ===========================
FAILED tests/test_compaction_urgente.py::test_c01_config_v2_publica_e_seleciona_alias
FAILED tests/test_compaction_urgente.py::test_c03_sem_segundo_formato_no_alias
FAILED tests/test_compaction_urgente.py::test_c04_erro_nao_vira_resumo[False-False]
FAILED tests/test_compaction_urgente.py::test_c04_erro_nao_vira_resumo[True-True]
4 failed, 75 passed in 5.28s

exit = 1
2026-12-27T12:28:51.570779+00:00
checkout OK 139
```

### Núcleo obrigatório

```text
2026-12-27T12:28:42.979507+00:00 referencia externa 9a1a4978af14be74f8f5f2f104545eb695db1ea473b03b3a6d0d1b0df3efc689
checkout 139 SHA-256 daf7d7087f666db092a81cc080fec89e758eba82fdc702f6bba7d21a9b372a17
P0-6373062f-assistente.patch OK
P0-6373062f-rota.patch OK
P0-6373062f-testes.patch OK
SHA-256 OK: 25 do manifesto + 2 testes adicionais
patch == checkout (bytes): 27
Python 3.11.18 pytest 9.2.0
$ .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_compaction_urgente.py tests/test_compaction_isolation.py tests/test_compaction_scenarios.py tests/test_sessao_longa_ensaio.py tests/test_muse_facil.py
................................................................. [ 69%]
............................                         [100%]
93 passed, 27 subtests passed in 4.79s

exit = 0
2026-12-27T12:28:51.577750+00:00
patch == checkout (bytes): 27
checkout OK 139
```

### Matriz HTTP/SSE

```text
2026-12-27T12:28:32.859581+00:00 referencia externa 9a1a4978af14be74f8f5f2f104545eb695db1ea473b03b3a6d0d1b0df3efc689
checkout 139 SHA-256 daf7d7087f666db092a81cc080fec89e758eba82fdc702f6bba7d21a9b372a17
P0-6373062f-assistente.patch OK
P0-6373062f-rota.patch OK
P0-6373062f-testes.patch OK
SHA-256 OK: 25 do manifesto + 2 testes adicionais
patch == checkout (bytes): 27
Python 3.11.18 pytest 9.2.0
$ .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests/test_compaction_http.py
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
1176 passed in 13.04s

exit = 0
2026-12-27T12:28:50.607118+00:00
patch == checkout (bytes): 27
checkout OK 139
```

### Sondas Python, EXE e Agendador

```text
2026-12-27T12:28:42.975967+00:00 referencia externa 9a1a4978af14be74f8f5f2f104545eb695db1ea473b03b3a6d0d1b0df3efc689
checkout 139 SHA-256 daf7d7087f666db092a81cc080fec89e758eba82fdc702f6bba7d21a9b372a17
P0-6373062f-assistente.patch OK
P0-6373062f-rota.patch OK
P0-6373062f-testes.patch OK
SHA-256 OK: 25 do manifesto + 2 testes adicionais
patch == checkout (bytes): 27
Python 3.11.18 pytest 9.2.0
$ .venv\Scripts\python.exe -B tests/probe_compaction_startup.py
404 INFO: PyInstaller: 6.22.3, contrib hooks: 2026.11
404 INFO: Python: 3.11.18
422 INFO: Platform: Windows-10-10.0.26200-SP0
422 INFO: Python environment: <workspace>\.venv
424 INFO: wrote <copy>\.venv\p0-probe-n8i94f_3\MuseGateway.spec
MuseGateway.exe SHA256 8ad221dcfc7695097022e2433fff19f30dea2c2551cf6e3e7244c0865b16613c
python frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798374569.7618496, "turn_id": "45470c5860184377", "dur_ms": 47, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
portable frozen=True HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798374572.557369, "turn_id": "11f57ac01480430b", "dur_ms": 15, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}
scheduler frozen=False HTTP=502 exit=0 rotation=ok journal=ok private_markers=absent
{"ts": 1798374574.2266576, "turn_id": "024dc6d255d041a2", "dur_ms": 47, "route": "compaction", "signal": "model=muse-compaction", "api": "openai", "stream": false, "chunks": 2, "chars": 52, "terminal": "completed", "outcome": "failure", "reason": "provider_failure_text", "ok": false, "client_acceptance": "unknown"}

exit = 0
2026-12-27T12:29:34.695177+00:00
patch == checkout (bytes): 27
checkout OK 139
```

### Suíte — primeira tentativa

```text
2026-12-27T12:28:35.896818+00:00 referencia externa 9a1a4978af14be74f8f5f2f104545eb695db1ea473b03b3a6d0d1b0df3efc689
checkout 139 SHA-256 daf7d7087f666db092a81cc080fec89e758eba82fdc702f6bba7d21a9b372a17
P0-6373062f-assistente.patch OK
P0-6373062f-rota.patch OK
P0-6373062f-testes.patch OK
SHA-256 OK: 25 do manifesto + 2 testes adicionais
patch == checkout (bytes): 27
Python 3.11.18 pytest 9.2.0
$ .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests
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
..FF.................................................................... [ 53%]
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
================================== FAILURES ===================================
___________________ test_sonda_numeros_60_casos_zero_falhas ___________________
tests\test_goal_review_numbers.py:132: in test_sonda_numeros_60_casos_zero_falhas
    proc = _rodar(SONDA, tmp_path, PRAZO_S)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests\test_goal_review_numbers.py:102: in _rodar
    node = _exigir_node24()
           ^^^^^^^^^^^^^^^^
tests\test_goal_review_numbers.py:86: in _exigir_node24
    pytest.fail(msg)
E   Failed: Node 24 nao encontrado (.venv/node24 local nem PATH): a sonda de numeros e obrigatoria (CI instala Node 24). Em desenvolvimento local, pule explicitamente com ALLOW_GOAL_BATTERY_SKIP=1.
___________ test_equivalencia_sse_e_nao_stream_direta_e_recuperacao ___________
tests\test_goal_review_numbers.py:291: in test_equivalencia_sse_e_nao_stream_direta_e_recuperacao
    proc = _rodar(sonda, tmp_path, PRAZO_EQUIV_S)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests\test_goal_review_numbers.py:102: in _rodar
    node = _exigir_node24()
           ^^^^^^^^^^^^^^^^
tests\test_goal_review_numbers.py:86: in _exigir_node24
    pytest.fail(msg)
E   Failed: Node 24 nao encontrado (.venv/node24 local nem PATH): a sonda de numeros e obrigatoria (CI instala Node 24). Em desenvolvimento local, pule explicitamente com ALLOW_GOAL_BATTERY_SKIP=1.
=========================== short test summary info ===========================
SKIPPED [1] tests\test_backup_security.py:234: sem permissao para criar symlink/schar neste Windows
SKIPPED [1] tests\test_keepalive.py:751: ACL do Windows, sem modo POSIX
SKIPPED [1] tests\test_presence.py:117: sem permissao para symlink neste ambiente
SKIPPED [1] tests\test_probe_attachment_acceptance.py:384: sem permissao para symlink neste ambiente
FAILED tests/test_goal_review_numbers.py::test_sonda_numeros_60_casos_zero_falhas
FAILED tests/test_goal_review_numbers.py::test_equivalencia_sse_e_nao_stream_direta_e_recuperacao
2 failed, 3212 passed, 4 skipped, 27 subtests passed in 484.51s (0:08:04)

exit = 1
2026-12-27T12:36:45.649083+00:00
patch == checkout (bytes): 27
checkout OK 139
```

### Suíte completa — com Node 24

```text
2026-12-27T12:37:53.819876+00:00 referencia externa 9a1a4978af14be74f8f5f2f104545eb695db1ea473b03b3a6d0d1b0df3efc689
checkout 139 SHA-256 daf7d7087f666db092a81cc080fec89e758eba82fdc702f6bba7d21a9b372a17
P0-6373062f-assistente.patch OK
P0-6373062f-rota.patch OK
P0-6373062f-testes.patch OK
SHA-256 OK: 25 do manifesto + 2 testes adicionais
patch == checkout (bytes): 27
Python 3.11.18 pytest 9.2.0
$ .venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider tests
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
3214 passed, 4 skipped, 27 subtests passed in 488.84s (0:08:08)

exit = 0
2026-12-27T12:46:07.955555+00:00
patch == checkout (bytes): 27
checkout OK 139
```

## Estado final do checkout

Saída padrão e códigos de retorno. Git também emitiu avisos LF/CRLF em stderr.

```text
2026-12-27T12:47:23.299552+00:00
$ git rev-parse HEAD
9be6e35cb6d830ea5475b9c4d58105113eb34324
exit = 0
2026-12-27T12:47:23.458395+00:00
$ git diff --check
exit = 0
2026-12-27T12:47:23.565811+00:00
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
?? docs/P0-6373062f-assistente.patch
?? docs/P0-6373062f-rota.patch
?? docs/P0-6373062f-testes.patch
?? docs/P0-6373062f.md
?? docs/P0-9a1a4978.sha256
?? docs/PROVA-P0-f2afc797.md
?? docs/VALIDACAO-COMPACTACAO-P0.md
?? docs/VALIDACAO-P0-0a0a9cf8.md
?? docs/VALIDACAO-P0-3ff880ed.md
?? docs/VALIDACAO-P0-6dab342d.md
?? docs/VALIDACAO-P0-ATUAL.md
?? docs/VALIDACAO-P0-b292c5d3.md
?? docs/VALIDACAO-P0-be790dbe.md
?? docs/VALIDACAO-P0-e9acb506.md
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
