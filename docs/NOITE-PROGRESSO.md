# NOITE · Progresso

Rodada | Início com fuso | HEAD | Estado da árvore | Ambiente
N00 | 2026-12-24 (noite) | `0bc37f2eb7bf9f01d1a1a4da304363e8bfc8e387` | Limpa (1 PNG não rastreado do usuário, preservado) | Windows, Python 3.11.18 (.venv), pip 26.3 bootstrapado no venv, Node v26 global + Node v24 local em `.venv/node24/node_modules/node/bin`

- Referência inicial: HEAD = árvore `0bc37f2…` exata citada na missão. Sem commits locais, sem stash.
- Plataforma: Windows (win32), PowerShell.
- Dependências: requirements.txt + requirements-dev.txt presentes e íntegros (`pip check`: "No broken requirements found").
- Arquivos previamente alterados por nome: nenhum (árvore limpa).
- Hora de início: noite de 2026-12-24. Orçamento: janela da noite (missão), encerrar antes se a entrega estiver pronta.
- Anexos instalados: `scripts/validar_noite.py` (A), `tests/test_skill_midia.py` (B), `tests/test_expiracao_journal_regressao.py` (C), `tests/test_seis_asgi.py` (D). Anexo E lido sem aplicar.
- Comando de validação (Windows): `.venv\Scripts\python.exe -B scripts\validar_noite.py`
- Comando de validação (Linux com venv): `.venv/bin/python -B scripts/validar_noite.py`

Estado das frentes:

```
ID   | Estado       | Evidência antes | Alteração | Evidência depois | Próximo passo
N00  | VALIDADO     | HEAD=0bc37f2, árvore limpa | anexos A–D instalados | arquivos criados | —
N01  | VALIDADO     | 8 falhas reproduzidas (2 skill + 3 imagem + 2 expiração + 1 journal); DNS/recursão passavam nesta máquina | — | baseline: 1951 pass, 8 fail, 4 skip em 4m22 | —
N02  | VALIDADO     | OverflowError em _timestamp_finito; journal fechava turno errado | server.py: OrderedDict+popitem, try/except OverflowError | test_expiracao_journal_regressao 3/3 verdes | —
N02.3| VALIDADO     | teste DNS dependia de resolução real | mock socket.getaddrinfo (anexo E) | test_file_inline verde sem rede | —
N02.4| VALIDADO     | mock de 1 arg nunca executava (TypeError→True) | mock com **kwargs + asserção entradas==[DONE] | test_review_f1_f3_audit verde | —
N03  | VALIDADO     | "Conferência concluída." disparava nudge/recover (2 gerações) | turn_policy: prefixos verific/confer/chec restritos a formas verbais; _RESULT_RE feminino/plural | test_skill_ida_volta 4/4 verdes; política/telemetria/turn-status verdes | —
N04/N05 | VALIDADO     | ida e volta de skill coberta pelo anexo B; compactação/isolamento por suítes existentes (test_compaction_*, test_invoke_purge) | **laboratório** tests/test_skill_laboratorio.py (12 passed): marcadores aleatórios recebidos, truncamento negativo, isolamento fora de ordem, 1–96 KiB, UTF-8/CRLF/emoji/CJK, S16 | suíte completa verde; limite real: sem truncamento até 96 KiB | —
N06  | VALIDADO     | Images aceitava vídeo (url+b64) e citação /media/ (url); origem só por texto | coleta estruturada presentation/resources→chat_events(media_log)→result[media_generated]; oa_images consome candidatos; truncamento REAL dentro do round implementado | test_skill_midia 12/12; test_media_proxy 100%; **test_images_asgi_sdk 8/8 por ASGI+SDK**; rate_limit ajustado | —
N07  | VALIDADO     | — | tests/test_midia_bytes_noite.py: PNG determinístico, b64 e GET /media com mesmos bytes | 3/3 verdes + camada ASGI/SDK (bytes idênticos pós POST/GET e decodificação SDK) | —
N08  | VALIDADO     | dedup já unificado (anexo B passava) | vídeo por chat + GET bytes/MIME + V12 cache vivo | test_midia_bytes_noite 3/3; stream/não-stream por ASGI em test_images_asgi_sdk; decodificação NÃO verificada (sem FFmpeg) | Range HTTP adiado
N09  | VALIDADO     | suítes existentes de API/SSE | parser de SSE cru comparado ao não-stream (test_images_asgi_sdk) | soak 16 modalidades, 0 erros | —
N10  | VALIDADO     | observação "32 conexões" sem origem atribuível | tests/test_rajada_32_noite.py: 32 consumidores/pool 6 → pico 6, 32 respostas, 6 sessões; mesma conversa → pico 1 | 2/2 verdes | tabela do relatório
N11  | VALIDADO     | suíte de desconexão | soak: 62 cancelamentos, 62 wait_verdicts, 0 erros | via desconexão do round direto, não TCP (limitação registrada) | —
N12  | VALIDADO     | suítes de journal/boot/persistência; reinício de processo antes não exercido | tests/test_reinicio_persistencia_noite.py: reínício REAL de processo (2 casos × 2 subprocessos, MUSE_STATE_DIR/MUSE_MEDIA_CACHE_DIR isolados) | 2/2 verdes (7,1 s): sessões sobrevivem, ociosa > TTL expira sem apagar a vizinha, mapa de mídia recarrega com MIME, bytes de cache recuperáveis, órfão T1 identificado e journal rotacionado, boot sem executar ferramenta; linha truncada no fim do journal isolada; controles negativos (cache corrompido, journal esvaziado) provam que as asserções mordem | -
N13  | VALIDADO     | — | carga virtual 1000/1000 (0 erros, gate passed) + carga cadenciada de parede sobre a árvore FINAL: **1813,453 s** (≥1799), 0 erros, 20 checkpoints, pace_waits 997, RSS 73,05→74,31 MB, drain completo | docs/NOITE-METRICAS.json → carga_cadenciada_30min_fontes_finais; docs/NOITE-PAREDE-FINAL.json (relatório integral); fingerprints idênticos ANTES=DEPOIS=249dcd26…; WALL2_OK exit 0 | —
N14  | VALIDADO     | revisão dupla (2 revisores independentes) | 2 IMPORTANTE corrigidos (oa_images sem fallback url_vm; kind do bucket em payload misto), 3 MENOR no código (passado plural/condicional em _PAST_TENSE_RE; kind normalizado em resources; journal id=0), ajustes de fidelidade nos testes | **1987 aprovados, 4 skips Windows**; 190 verdes nas baterias tocadas | —
N15  | VALIDADO     | - | validador sobre a árvore final R6 (fontes e76c6472.), saída integral UTF-8 limpa em validacao.txt | **NOITE_GATEWAY_OK e76c6472., exit 0 (377,2 s)**; JUnit 1989/4 (docs/NOITE-JUNIT.xml, 1993 casos); carga virtual 1000/1000; bateria N15 verde (NUMEROS 60/0; REVISOES 36/0 + RESTORE OK; CASOS 120/0; pacote pytest 8 passed) | -
N16  | VALIDADO     | — | docs/RESULTADO-NOITE-MUSE.md + docs/NOITE-METRICAS.json + docs/NOITE-PAREDE-FINAL.json + docs/NOITE-JUNIT.xml + docs/GUIA-SKILLS.md + docs/exemplos/skills/ + docs/NOITE-DIFF-COMPLETO.patch + docs/NOITE-GIT-DIFF-APLICAVEL.patch + validacao.txt | relatório com tabela N00–N16, evidências, skips por nome, riscos e desfazer | —
R8   | VALIDADO     | verificador: 'projeto mudou/nao conferido' -> causa identificada: runtime gitignored do gateway do operador (metrics_history.jsonl/sessions.json/journal gravados pelo processo vivo em 18081) FORA de fontes()/patch/manifesto; arvore-fonte intacta no arranque (fontes()=e76c6472.) | correção I13 (Images: contradição kind×mime e candidato ambíguo agora rejeitados; sinal de vídeo vence na coleta) + 15 casos de cobertura | NOITE_GATEWAY_OK a4c4a158. exit 0; 2004/4; N15 verde; cadeia regenerada com receita de round-trip corrigida | —
R9   | VALIDADO     | verificador: evidencia em arquivos (patches/validacao.txt) e carga cadenciada de 30 min sobre a arvore final a4c4a158. ausentes | carga cadenciada refeita pela prescricao exata (pace=real, tempo de parede 1813,156s >=1799, ok=1000, errors=0, pace_waits=997, gate passed; fontes ANTES=DEPOIS=a4c4a158.); NOITE-PAREDE-FINAL.json substituido pelo relatorio fresco; secao carga_cadenciada_30min_fontes_finais_r9 em NOITE-METRICAS.json | patches 31 alvos + DIFF-COMPLETO (Parte 2 integral) + validacao.txt + roundtrip 31/31 + manifesto 24 regenerados; exit 0; NOITE_GATEWAY_OK a4c4a158. | —
R10  | VALIDADO     | sessao retomada apos falha provider.auth (403 do canal do agente); fontes() no arranque = a4c4a158. e git status/diff identicos a R9 | nenhuma alteracao de codigo | validador exit 0 (337,8 s), 2004/4; N15 verde (4 sondas exit 0 + pacote 8 passed); JUnit 2004/4 regenerado; cadeia refeita (31 alvos, roundtrip 31/31, manifesto 24) | —
R11  | VALIDADO     | reabertura: 'projeto mudou durante a validacao' (cookies-muse.txt/metrics_history.jsonl/sessions.json) -> atribuicao conclusiva: gateway vivo do operador (pid 15664, porta 18081, iniciado 25/12 10:46) grava runtime gitignored durante a janela (+5 linhas snapshot/turn em metrics, cookies reescrito in-place, +2 linhas de journal); validador resolve TODO estado em MUSE_STATE_DIR (prova de caminhos com env exato) | nenhuma alteracao de codigo | validador fresco exit 0 (384,9 s), 2004/4, CARGA 1000/0, NOITE_GATEWAY_OK a4c4a158.; fontes() antes=depois; validacao.txt regenerado; secoes R11 nos docs; cadeia regenerada | —
```

Rejeição do verificador independente (2026-12-24) — lacunas em tratamento:

```
ID    | Estado   | Lacuna do verificador | Ação | Próximo passo
G1    | FEITO     | carga de parede (38f95125…) antecedeu correções funcionais (85a361c4…) | reensaio 30 min de parede executado sobre a árvore FINAL: `WALL2_OK 1813.453`, exit 0, 1000/1000, 0 erros, 20 checkpoints, pace_waits 997, gate ✓ | fingerprint ANTES = DEPOIS = `249dcd26…` (impressos pelas execuções); métricas em `carga_cadenciada_30min_fontes_finais`
G2    | FEITO     | laboratório de SKILL.md ausente | `tests/test_skill_laboratorio.py`: 12 passed (marcadores aleatórios recebidos, controle negativo de truncamento, isolamento fora de ordem, 1–96 KiB íntegros, UTF-8/CRLF/emoji/CJK, S16 URL sem mídia) | sem truncamento no gateway até 96 KiB (probe registrado no relatório)
G3    | FEITO     | prova de Images/mídia chamava funções direto | `tests/test_images_asgi_sdk.py`: 8 passed (POST/GET por ASGI real, SDK openai 3.76.1 url/b64, vídeo stream/não-stream, citação → 502 sem download, 401 sem auth, sem contaminação) | regressão de mídia/rate-limit verde (98 passed)
G4    | FEITO     | validacao.txt vazio; JUnit e skips sem nomes | `validacao.txt` com a saída integral da validação final (exit 0, `NOITE_GATEWAY_OK 249dcd26…`, JUNIT 1987/4, CARGA 1000/0) + `docs/NOITE-JUNIT.xml` persistente (mesmo comando/env do validador) | 4 skips identificados por nodeid completo + motivo (tabela do relatório)
G5    | FEITO     | diffs essenciais truncados | `docs/NOITE-DIFF-COMPLETO.patch` (Parte 1 git diff integral dos 9 rastreados; Parte 2 conteúdo completo dos 18 novos) **+ `docs/NOITE-GIT-DIFF-APLICAVEL.patch`** (patch único aplicável por `git apply`: código funcional + testes + validador + JUnit + métricas + parede + docs) | revisável linha a linha, inclui mídia em `server.py` e `muse/turn_policy.py`
```

Última validação | Impressão das fontes | Código de saída | Casos | Pendências
validar_noite.py (árvore final R11, saída em `validacao.txt`) | `NOITE_GATEWAY_OK a4c4a1586b4a994eb75a830bc1023f65e03ee2390bc73a8aecb1616ff3790624` | 0 | 2004 aprovados, 4 pulados (JUnit persistente em `docs/NOITE-JUNIT.xml`: 2004/4, mesmos 4 skips de permissão Windows) | nenhuma — manifesto regenerado por último com fingerprint dinâmico da árvore; mutações de runtime durante a validação atribuídas ao gateway vivo do operador (seção R11)

Primeiro teste a retomar em caso de interrupção: `& .venv\Scripts\python.exe -B scripts\validar_noite.py` (validação integral; recapturar `validacao.txt` com o wrapper `executa_validacao.py` da rodada ou `2>&1 | Out-File -Encoding utf8BOM validacao.txt`).

## Segunda rejeição do verificador (R2, 2026-12-24) — conciliação executada

| Apontamento | Correção | Estado |
|---|---|---|
| `validacao.txt` "vazio" e comando de validação "não configurado" | reexecução final com wrapper que grava UTF-8 limpo (sem BOM) com cabeçalho de comando, diretório, timestamps, saída integral do validador e `exit code`; comando de validação Windows+Linux explícito no topo deste arquivo | FEITO |
| patches cobriam "somente documentação" | `docs/NOITE-GIT-DIFF-APLICAVEL.patch`: patch único unificado (git add -N + git diff) incluindo `server.py`, `muse/turn_policy.py`, os 9 rastreados modificados e TODOS os novos (testes, validador, JUnit, métricas, parede, docs, validacao.txt); `docs/NOITE-DIFF-COMPLETO.patch` regenerado | FEITO |
| artefatos alegados não disponibilizados | `docs/NOITE-JUNIT.xml` (1991 casos, 0 falhas, 4 skips), `docs/NOITE-METRICAS.json` (fingerprint `249dcd26…` + `carga_cadenciada_30min_fontes_finais`) e `docs/NOITE-DIFF-COMPLETO.patch` conferidos no workspace; `docs/NOITE-PAREDE-FINAL.json` trazido do Temp (relatório integral da carga de parede vinculado ao fingerprint) | FEITO |
| progresso contradizia o relato (G1–G5 EM_CURSO, fingerprint `85a361c4…`) | linhas N04/N05, N13, N14, N15, N16 conciliadas (`249dcd26…`, 1987/4, reensaio de parede); N09/N11/N12 adicionadas; G1–G5 FEITO | FEITO |
| instruções truncadas no material do revisor | nesta rodada as instruções chegaram COMPLETAS via painel (anexos A–F + linha-sentinela final presente); na R6 a cópia integral foi materializada no workspace: `Autopilot-Muse-Gateway-Noite.md` (raiz, sentinela conferida como última linha) | FEITO |

## Terceira revalidação (R3, 2026-12-24) — reabertura "projeto mudou ou não pôde ser conferido"

Motivo da reabertura informado pelo Autopilot: *"O projeto mudou ou não pôde ser conferido durante a verificação."* Ação desta rodada: **nenhuma fonte foi alterada** — a conferência foi refeita do zero sobre a árvore atual, com evidência fresca.

| Passo | Resultado fresco |
|---|---|
| Fingerprint conferido ANTES de qualquer alteração | `fontes()` = `249dcd26…` — idêntico ao validado na R2: as fontes não mudaram desde a última validação |
| Validador reexecutado integralmente | `.venv\Scripts\python.exe -B scripts\validar_noite.py` → exit 0, 334,4 s, `NOITE_GATEWAY_OK 249dcd26…`; saída integral regenerada em `validacao.txt` (UTF-8, sem BOM) |
| Bateria N15 reexecutada | `NUMEROS 60 FALHAS 0` · `REVISOES 36 FALHAS 0` + `RESTORE OK vazio True retry 0` · `CASOS 120 FALHAS 0` (todos exit 0) |
| `git diff --check` | limpo (apenas avisos padrão de conversão LF→CRLF do Windows) |
| JUnit persistente regenerado | `docs/NOITE-JUNIT.xml` recriado por execução fresca da suíte no mesmo ambiente isolado do validador: 1987 aprovados, 4 pulados (1991 casos), 0 falhas/erros |
| Revisão independente do diff (revisor somente leitura) | 5 pontos P0 (N02.1, N02.2, N02.3, N02.4, N03) presentes e corretos em `server.py`/`muse/turn_policy.py`; **zero regressões** de locks, status codes, auth/limites, monkeypatch em produção ou hardcode de teste; `test_media_proxy`/`test_rate_limit` restringem comportamento em vez de enfraquecer |
| Auditoria dos 7 arquivos de teste novos + artefatos | 41 casos novos, contagens batem 1:1 com o JUnit; zero xfail/skip, zero captura silenciosa de exceção, zero rede real, zero segredos; artefatos parseados e internamente consistentes |
| Reconciliação de drift no `NOITE-METRICAS.json` | bloco `validacao_final` estava com contagem antiga (1967) e fingerprint intermediário (85a361c4…) — corrigido para 1987/4 (1991 casos) e `249dcd26…`, com a linhagem de fingerprints documentada (38f95125→85a361c4→249dcd26) |
| Patches regenerados + manifesto de hashes | `docs/NOITE-GIT-DIFF-APLICAVEL.patch` e `docs/NOITE-DIFF-COMPLETO.patch` regenerados sobre a árvore final; manifesto `docs/NOITE-HASHES.txt` criado por último com SHA256 de todos os artefatos |

## Normalização de EOL e revalidação (R4, 2026-12-24)

Durante a prova de round-trip do patch (R3) descobriu-se que a árvore de trabalho tinha **EOLs mistas** (resquício das ferramentas de edição: `server.py` com 9.697 CRLF + 232 LF, `turn_policy.py`/`README`s em CRLF, arquivos novos em LF) combinadas com `core.autocrlf=true` — isso tornava impossível um patch que reconstruísse a árvore byte a byte de forma independente de configuração.

Ação (R4):

1. **Normalização CRLF→LF** em 8 arquivos da rodada (`server.py`, `muse/turn_policy.py`, `README.md`, `README.pt-BR.md`, `tests/test_media_proxy.py`, `validacao.txt`, `docs/NOITE-METRICAS.json`, `docs/NOITE-PAREDE-FINAL.json`) — alinhando os arquivos de trabalho com os blobs do índice, que já são LF. **Prova de conteúdo idêntico**: `bytes_antes.replace(b'\r\n', b'\n') == bytes_depois` para cada arquivo, registrada em `docs/NOITE-EOL-NORMALIZACAO.json` (com SHA antes/depois).
2. **Revalidação integral**: validador completo reexecutado → exit 0, 342,3 s, `NOITE_GATEWAY_OK 428d67a3…`, JUNIT 1987/4, CARGA 1000/0 — mesmo resultado funcional da R3, comprovando que a normalização não alterou comportamento.
3. **Bateria N15 reexecutada**: `NUMEROS 60 FALHAS 0` · `REVISOES 36 FALHAS 0` + `RESTORE OK vazio True retry 0` · `CASOS 120 FALHAS 0`.
4. **JUnit persistente regenerado** (mesmo ambiente isolado do validador): 1987 aprovados, 4 pulados.
5. **Patches regenerados sob `-c core.autocrlf=false`** (hunks com bytes reais da árvore, todos LF) + manifesto `docs/NOITE-HASHES.txt` + prova de round-trip byte-exato do patch sobre árvore limpa de `0bc37f2` (ver seção "Prova de round-trip" no relatório).

Fingerprint final da árvore: `428d67a31d9ad3bf428728737fa6accd5e2abf8464e1ef8e94d672a7870ab1dd`. Linhagem completa: `38f95125…` (parede R1) → `85a361c4…` (N14) → `249dcd26…` (R2/R3) → `428d67a3…` (R4, final).

## Normalização completa de EOL e revalidação (R5, 2026-12-24)

A prova de round-trip da R4 ainda apontava divergência de `fontes()` entre a árvore aplicada pelo patch e a de trabalho: o `git archive` entrega os **blobs do índice (LF)**, enquanto a cópia de trabalho original (checkout com `core.autocrlf=true`) tinha 25 arquivos textuais com CRLF (`muse/client.py`, `muse/metrics.py`, `muse/response_store.py`, `scripts/bench_latency.py`, `tests/test_turn_policy*.py`, `tests/test_metrics.py`, `tests/goal_review/*`, docs…). O conjunto de arquivos era idêntico; apenas os bytes de EOL diferiam.

Ação (R5):

1. **Normalização CRLF→LF nos 25 arquivos textuais restantes** — a árvore de trabalho passou a ser byte-equivalente aos blobs do índice, reproduzível em qualquer máquina/configuração git. Exceções preservadas de propósito: `Muse.cmd`, `iniciar_gateway.bat` e `.gitignore` (CRLF funcional de Windows/batch) e `validacao.txt` (bytes fixados pelo round-trip); binários (NUL detectado) nunca tocados. Prova por arquivo em `docs/NOITE-EOL-NORMALIZACAO.json` → `r5_normalizacao_completa` (`bytes_antes.replace(b'\r\n', b'\n') == bytes_depois`, SHA antes/depois).
2. **Mudança invisível ao git**: com `core.autocrlf=true`, `git status`/`git diff` não mudam (a conversão CRLF→LF é a mesma que o git aplica no check-in); nenhum conteúdo foi alterado.
3. **Revalidação integral**: validador completo → exit 0, 338,1 s, `NOITE_GATEWAY_OK 933860c5…`, JUNIT 1987/4, CARGA 1000/0; bateria N15 → `NUMEROS 60 FALHAS 0`, `REVISOES 36 FALHAS 0` + `RESTORE OK vazio True retry 0`, `CASOS 120 FALHAS 0`; JUnit persistente regenerado (1987/4).
4. **Convergência provada**: `fontes()` da árvore de trabalho == `fontes()` da árvore reconstruída pelo patch sobre `git archive` limpo (`933860c5…`) — o round-trip byte-exato do patch agora inclui o fingerprint.

Fingerprint final da árvore: `933860c50f9a9898bc02bbbfefd6472d2fa40eeadaf0b30af485ace2dacaf91c`. Linhagem completa: `38f95125…` (parede R1) → `85a361c4…` (N14) → `249dcd26…` (R2/R3) → `428d67a3…` (R4) → `933860c5…` (R5, final).

Reconciliação do stat-cache (R5): após a normalização, `git status` listava os 25 arquivos apenas-EOL como `M` com `git diff` vazio (stat-cache do checkout CRLF original; `i/lf w/lf`). Reconciliado com `git add` nos 25 arquivos — blob convertido idêntico ao do índice, nada realmente staged (`git diff --cached --stat` vazio), nenhum commit; `git status` final = 9 modificações reais + artefatos não rastreados; `git diff --check` limpo.
## R6 (2026-12-24) - lacunas da segunda rejeição fechadas com evidência fresca

| Passo | Resultado fresco |
|---|---|
| Instruções da missão materializadas | `Autopilot-Muse-Gateway-Noite.md` na raiz (1.128 linhas, 98.771 B, UTF-8): seções 1-10 + anexos A-F completos + sentinela `FIM-MUSE-NOITE-0BC37F2-R1` conferida como última linha |
| N12 reinício REAL de processo | `tests/test_reinicio_persistencia_noite.py`: 2 passed (7,1 s). Cada caso roda 2 subprocessos Python (`configurar` -> `reiniciar`) com `MUSE_STATE_DIR`/`MUSE_MEDIA_CACHE_DIR` isolados: sessões sobrevivem, sessão ociosa > TTL expira sem apagar a vizinha, mapa de mídia recarrega (MIME preservado), bytes de cache recuperáveis, órfão T1 identificado e journal rotacionado, boot sem executar ferramenta (`pending_invokes` vazio); variante com linha truncada no fim do journal isola a linha parcial e mantém o órfão legítimo |
| Controles negativos (N14) | cache corrompido antes do reinício -> `cache_ok=False` (asserção morderia); journal esvaziado -> `orfaos=[]` (asserção morderia) |
| Validador fresco | exit 0, 377,2 s, `NOITE_GATEWAY_OK e76c6472.`, JUNIT 1989/4, CARGA 1000/0; saída integral UTF-8 limpa em `validacao.txt` |
| Bateria N15 fresca | `NUMEROS 60 FALHAS 0` · `REVISOES 36 FALHAS 0` + `RESTORE OK vazio True retry 0` · `CASOS 120 FALHAS 0` · pacote pytest 8 passed |
| JUnit persistente | `docs/NOITE-JUNIT.xml` regenerado por execução fresca no ambiente do validador: 1993 casos, 0 falhas, 4 skips Windows |
| Manifesto corrigido | `docs/NOITE-HASHES.txt` regenerado por ÚLTIMO com cabeçalho dinâmico (rodada corrente + fingerprint `e76c6472.` da árvore) - corrige o cabeçalho antigo (R4/`428d67a3.`) herdado de gerador com constante fixa |
| Patches + round-trip | `docs/NOITE-GIT-DIFF-APLICAVEL.patch` e `docs/NOITE-DIFF-COMPLETO.patch` regenerados sobre a árvore final (agora incluem `Autopilot-Muse-Gateway-Noite.md` e `tests/test_reinicio_persistencia_noite.py`); `docs/NOITE-ROUNDTRIP.txt` refaz a prova byte-exata (`git archive 0bc37f2` + `git apply` -> mesmo `fontes()`) |

Fingerprint final da árvore: `e76c64722a246c2de7ca0c450a8dc4030f7b39ab771c1f0aba6217fda7c443dd`. Linhagem completa: `38f95125.` (parede R1) → `85a361c4.` (N14) → `249dcd26.` (R2/R3) → `428d67a3.` (R4) → `933860c5.` (R5, EOL) → `e76c6472.` (R6, + reinício real).

## R7 (2026-12-24) — revalidação fresca sobre a árvore inalterada

A tarefa foi reaberta com o motivo "Verificador não produziu veredito válido após 3 respostas inválidas" — falha do canal de verificação, não da entrega. Ação desta rodada: **nenhuma fonte de código alterada**; conferência refeita do zero com evidência fresca.

| Passo | Resultado fresco |
|---|---|
| Fingerprint antes de qualquer alteração | `fontes()` = `e76c64722a246c2de7ca0c450a8dc4030f7b39ab771c1f0aba6217fda7c443dd` — idêntico ao validado na R6: as fontes não mudaram |
| Validador integral reexecutado | `.venv\Scripts\python.exe -B scripts\validar_noite.py` → exit **0**; suíte 1989 passed / 4 skipped em 219,6 s; `JUNIT 1989 APROVADOS 4 PULADOS`; `CARGA 1000 ERROS 0 TOKENS_EST 1009888`; **`NOITE_GATEWAY_OK e76c6472.`**; `validacao.txt` regenerado (UTF-8, cabeçalho com comando/diretório/timestamps/exit code) |
| Bateria N15 reexecutada | `NUMEROS 60 FALHAS 0` · `REVISOES 36 FALHAS 0` + `RESTORE OK vazio True retry 0` · `CASOS 120 FALHAS 0` · pacote pytest (`test_goal_review_package` + `test_goal_review_numbers` + `test_sessao_longa_ensaio` + `test_sonda_300_local` + `test_seis_asgi`) 8 passed em 33,5 s |
| `git diff --check` | limpo (apenas os avisos padrão de conversão LF→CRLF do Windows) |
| Cadeia de artefatos refeita nesta ordem | `validacao.txt` (R7) → seções R7 em `docs/NOITE-PROGRESSO.md` e `docs/RESULTADO-NOITE-MUSE.md` → patches `docs/NOITE-GIT-DIFF-APLICAVEL.patch` e `docs/NOITE-DIFF-COMPLETO.patch` regenerados → prova de round-trip reexecutada (`docs/NOITE-ROUNDTRIP.txt`) → manifesto `docs/NOITE-HASHES.txt` gerado por último |
| Última validação | exit 0, `NOITE_GATEWAY_OK e76c64722a246c2de7ca0c450a8dc4030f7b39ab771c1f0aba6217fda7c443dd` (rodada R7) |

Fingerprint final da árvore (R7, inalterado): `e76c64722a246c2de7ca0c450a8dc4030f7b39ab771c1f0aba6217fda7c443dd`.


## R8 (2026-12-24) — reabertura: causa da rejeição identificada, correção I13 e revalidação integral

Motivo da reabertura: "O projeto mudou ou não pôde ser conferido durante a verificação".

**Diagnóstico.** A árvore-fonte NÃO mudou: `fontes()` conferido no arranque desta rodada =
`e76c6472…` (idêntico ao validado em R6/R7). O que muda em tempo real é o **estado de
execução do gateway do operador**, preservado por fronteira da missão ("nunca substitua o
processo que atende a esta sessão"): dois processos `server.py --port 18081` (PIDs
7056/12652, iniciados 23/12 23:45, com pool standby e keepalive reais — `message.user: 36`,
`client.invoke: 276`) anexam snapshot de watchdog a `metrics_history.jsonl` a cada ~2 min
(última escrita 15:52:10, após o último artefato R7) e mantêm `sessions.json` /
`turns_journal.jsonl`. Esses arquivos são **gitignored** e ficam fora de `fontes()`, do
patch e do manifesto — o verificador observou estado de runtime legítimo, não o projeto.
Nenhum processo foi tocado; nenhuma chamada adicional à conta real foi feita.

| Passo | Resultado fresco (R8) |
|---|---|
| Auditoria independente da cadeia (subagente, somente leitura) | Manifesto 24/24 hashes conferidos; UTF-8 estrito 24/24; JSONs (METRICAS/PAREDE/EOL) parse OK; round-trip em árvore limpa: 30/30 byte-exatos e `fontes()` aplicada = `e76c6472…`. **Achado procedural corrigido**: a receita exige `-c core.autocrlf=false` TAMBÉM no `git archive` (o archive sozinho smudga LF→CRLF nesta máquina); com isso o comando documentado reproduz os números |
| Revisão independente N14 (subagente, somente leitura) | Itens 1–5 e 7–9 OK (com ressalvas de cobertura registradas); **item 6 (Images) FALHA**: `kind="image"` + `mime="video/mp4"` (contradição) era entregável e candidato `kind=""`/`mime=""` (ambíguo) era aceito — violava N06/I13 |
| Correção I13 — `server.py` | presentation: sinal de vídeo vence na coleta (bucket `data.videos` ou `kind` explícito de vídeo ⇒ coletado como vídeo, não como imagem pelo rótulo do item); resources: resource que declara `image` com MIME não-imagem sai da coleta; seleção em `oa_images`: MIME presente e não-imagem rejeita o candidato (subsume a regra antiga) e candidato sem kind e sem mime é descartado como ambíguo |
| Coberturas novas (15 casos: 1989→2004) | `test_skill_midia.py`: 4 tipos novos ×2 formatos (contradicao_bucket, recurso_imagem positivo, recurso_contraditorio, recurso_ambiguo) + contador de download (origem rejeitada não baixa nada); `test_media_proxy.py`: contradição e ambíguo em nível de seleção (502 nos 2 formatos, 0 downloads) + `n` inválidos literais (1.5, -1, 0, 11); `test_expiracao_journal_regressao.py`: vizinha válida preservada (N02.1) + TTL no limite com relógio congelado (antes/limite/depois); `test_file_inline.py`: contador que morde (`getaddrinfo` chamado exatamente 1× para example.com:443); `test_turn_policy.py`: tabela N03 literal (14 linhas) + fluxo deliver pós-dois-pontos |
| Suíte completa (JUnit persistente) | 2004 passed / 4 skipped (230,8 s), mesmos 4 skips de permissão Windows por nodeid; `docs/NOITE-JUNIT.xml` regenerado |
| Validador (portão) | exit 0 em 345 s (16:34:02→16:39:47) — `JUNIT 2004 APROVADOS 4 PULADOS`; `CARGA 1000 ERROS 0 TOKENS_EST 1009888`; **`NOITE_GATEWAY_OK a4c4a158…`**; `validacao.txt` regenerado |
| Bateria N15 | `NUMEROS 60 FALHAS 0` · `REVISOES 36 FALHAS 0` + `RESTORE OK vazio True retry 0` · `CASOS 120 FALHAS 0` · pacote pytest 8 passed (36,0 s) |
| `git diff --check` | limpo (apenas avisos padrão LF→CRLF do Windows) |
| Cadeia refeita nesta ordem | `validacao.txt` → seções R8 em `docs/NOITE-PROGRESSO.md` e `docs/RESULTADO-NOITE-MUSE.md` → patches regenerados (`git add -N` + `git diff` + `git reset`; índice conferido byte-idêntico antes/depois) → round-trip reexecutado com a receita corrigida → manifesto `docs/NOITE-HASHES.txt` por último |

Fingerprint final da árvore (R8): `a4c4a1586b4a994eb75a830bc1023f65e03ee2390bc73a8aecb1616ff3790624`.
Linhagem: `38f95125…` (parede R1) → `85a361c4…` (N14) → `249dcd26…` (R2/R3) → `428d67a3…` (R4)
→ `933860c5…` (R5, EOL) → `e76c6472…` (R6/R7) → `a4c4a158…` (R8, correção I13 + coberturas).


## R9 (2026-12-24) — pendências do verificador: carga cadenciada sobre a árvore final, patches e validação em arquivos

Pendências atendidas: (1) evidência em ARQUIVOS do workspace (patches, `validacao.txt`, round-trip, manifesto) e não apenas relato; (2) patches efetivos com o conteúdo integral dos arquivos novos; (3) `validacao.txt` regenerado por execução fresca do validador; (4) carga cadenciada de 30 min refeita sobre o fingerprint final `a4c4a158…` (as métricas anteriores preservavam fingerprints históricos por desenho — agora o ensaio final tem evidência própria).

| Passo | Resultado fresco (R9) |
|---|---|
| Carga cadenciada refeita (N13, prescrição exata de `Autopilot-Muse-Gateway-Noite.md`, tempo de parede real) | `scripts/soak_stability.py --offline-gateway --requests 1000 --seed 1234 --pace real --duration-minutes 30 --checkpoint-every 50` sobre a árvore `a4c4a158…`: `fontes()` ANTES = DEPOIS (`fontes_iguais_antes_depois=true`); `meta.status=completed`, `pace=real`, tempo de parede **1813,156 s** (>=1799 exigido pela receita), ok=**1000**, errors=**0**, pace_waits=**997**, gate integralmente aprovado; relatório integral (meta/aggregate/runtime/checkpoints) substituiu `docs/NOITE-PAREDE-FINAL.json`; seção sanitizada `carga_cadenciada_30min_fontes_finais_r9` adicionada a `docs/NOITE-METRICAS.json` (seções históricas 38f95125… e 249dcd26… preservadas) |
| Carga virtual refeita na mesma receita | `--pace virtual`: status=completed, ok=1000, errors=0, tempo real 111,969 s |
| Validador integral reexecutado | exit 0 (2026-12-24T22:32:24 → 2026-12-24T22:38:43) — `JUNIT 2004 APROVADOS 4 PULADOS`; `CARGA 1000 ERROS 0 TOKENS_EST 1009888`; **`NOITE_GATEWAY_OK a4c4a158…`**; `validacao.txt` regenerado com cabeçalho auditável |
| Patches regenerados com conteúdo integral | `docs/NOITE-GIT-DIFF-APLICAVEL.patch` (**31 alvos** = 10 rastreados modificados + 21 novos) e `docs/NOITE-DIFF-COMPLETO.patch` (Parte 1: diff integral; Parte 2: **conteúdo completo dos 21 novos**); prova de round-trip reexecutada (`git -c core.autocrlf=false archive` + `apply`, receita R8): **31/31 byte-exatos, 0 divergentes**, `fontes()` da árvore aplicada = `a4c4a158…`; manifesto `docs/NOITE-HASHES.txt` (24 entradas, hashes conferidos) gerado por último |

Fingerprint final da árvore (R9, inalterado): `a4c4a1586b4a994eb75a830bc1023f65e03ee2390bc73a8aecb1616ff3790624`.


## R10 (2026-12-24) — sessão retomada após falha de infraestrutura; revalidação fresca integral

A sessão anterior foi encerrada por falha do provedor (`provider.auth`: contas esgotadas —
HTTP 403 do canal do agente), **não** por rejeição da entrega. Nenhuma fonte foi alterada
entre R9 e R10.

| Passo | Resultado fresco (R10) |
|---|---|
| Estado no arranque | `git status` = 10 rastreados modificados + artefatos não rastreados (idêntico à R9); `git diff --check` limpo (apenas avisos padrão LF→CRLF do Windows); sentinela `FIM-MUSE-NOITE-0BC37F2-R1` conferida como última linha de `Autopilot-Muse-Gateway-Noite.md` (98.771 B) |
| Fingerprint antes de qualquer alteração | `fontes()` = `a4c4a1586b4a994eb75a830bc1023f65e03ee2390bc73a8aecb1616ff3790624` — idêntico ao validado na R9 |
| Validador integral reexecutado | `.venv\Scripts\python.exe -B scripts\validar_noite.py` → exit **0** em 337,8 s — suíte **2004 passed / 4 skipped** (224,2 s); `JUNIT 2004 APROVADOS 4 PULADOS`; `CARGA 1000 ERROS 0 TOKENS_EST 1009888`; **`NOITE_GATEWAY_OK a4c4a158…`**; `validacao.txt` regenerado (UTF-8, cabeçalho auditável) |
| JUnit persistente regenerado | `docs/NOITE-JUNIT.xml` recriado por execução fresca no ambiente isolado do validador (Node v24.24.0): **2004 passed / 4 skipped** em 228,1 s — mesmos 4 skips de permissão Windows |
| Bateria N15 reexecutada | `NUMEROS 60 FALHAS 0` (exit 0) · `REVISOES 36 FALHAS 0` + `RESTORE OK vazio True retry 0` (exit 0) · `CASOS 120 FALHAS 0` (exit 0) · pacote pytest (`test_goal_review_package` + `test_goal_review_numbers` + `test_sessao_longa_ensaio` + `test_sonda_300_local` + `test_seis_asgi`) **8 passed** em 34,7 s |
| Cadeia de artefatos refeita nesta ordem | patches (`docs/NOITE-GIT-DIFF-APLICAVEL.patch` e `docs/NOITE-DIFF-COMPLETO.patch`) regenerados sobre a árvore final → prova de round-trip reexecutada (`docs/NOITE-ROUNDTRIP.txt`) → manifesto `docs/NOITE-HASHES.txt` gerado por ÚLTIMO |

Fingerprint final da árvore (R10, inalterado): `a4c4a1586b4a994eb75a830bc1023f65e03ee2390bc73a8aecb1616ff3790624`.


## R11 (2026-12-25) — atribuição conclusiva da reabertura "projeto mudou durante a validação"

Motivo da reabertura: "Comando passou. O projeto mudou durante a validação. Arquivos:
modificados (3): cookies-muse.txt, metrics_history.jsonl, sessions.json."

| Passo | Resultado fresco (R11) |
|---|---|
| Estado no arranque | `fontes()` = `a4c4a158…` (idêntico a R8–R10); `git status` = 10 rastreados modificados + artefatos não rastreados (mesma forma de R9/R10); HEAD = `0bc37f2…` |
| Autor das mutações | gateway do operador VIVO durante toda a janela: **pid 15664** (python), porta **18081**, iniciado 25/12 10:46:45 (infra do operador reiniciou o processo hoje; em R8 eram os pids 7056/12652 — mesma função). Atende esta própria sessão de agente e é preservado por fronteira |
| Prova estrutural de isolamento do validador | com o env exato do validador (filtragem `MUSE_*` + `MUSE_STATE_DIR=tmp` + journal off): `SESSIONS_FILE`, `TASK_STATE_FILE`, `API_KEY_FILE`, journal, `metrics_history` e `media_map` resolvem **100% dentro do tmp**; `MUSE_COOKIES` ausente do ambiente (`server.py:64-68` — todo estado persistente passa por `_state_file`; cookies só via argv em `main()`, `server.py:9840-9853`; o soak offline usa cliente falso) |
| Retrato antes → depois da janela do validador | `metrics_history.jsonl` **+5 linhas, tipos APENAS `snapshot`/`turn`** (watchdog ~2 min); `cookies-muse.txt` reescrito in-place (Δ bytes 0 — renovação de sessão); `turns_journal.jsonl` **+2 linhas** (1 turno vivo, 11:20:03); `sessions.json` **intacto**; `media_map.json`/`gateway-tasks.json`/`gateway-api-key.txt` intocados |
| Mutação pré-validação (mesma manhã) | 11:06→11:14 com NADA em execução: `metrics_history.jsonl` +6.063 B — cadência própria do processo vivo, independente de testes |
| Validador fresco | exit **0** em 384,9 s — **2004 passed / 4 skipped** (mesmos 4 skips de permissão Windows); `JUNIT 2004 APROVADOS 4 PULADOS`; `CARGA 1000 ERROS 0 TOKENS_EST 1009888`; **`NOITE_GATEWAY_OK a4c4a158…`**; `validacao.txt` regenerado com cabeçalho auditável |
| Cadeia refeita nesta ordem | patches (31 alvos) → round-trip reexecutado → manifesto por último; `fontes()` da árvore reconstruída = `a4c4a158…` |

Fingerprint final da árvore (R11, inalterado): `a4c4a1586b4a994eb75a830bc1023f65e03ee2390bc73a8aecb1616ff3790624`.
Linhagem: `38f95125…` → `85a361c4…` → `249dcd26…` → `428d67a3…` → `933860c5…` → `e76c6472…`
(R6/R7) → `a4c4a158…` (R8–R11, sem mudança de código desde R8).
