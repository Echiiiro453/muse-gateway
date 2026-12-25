# RESULTADO · Noite Muse Gateway

Missão: **Muse Gateway · missão de uma noite** · Data: 2026-12-24 (noite) · Workspace: `C:\Users\andrey\Documents\Projeto Padrão\muse-gateway`

## Decisão inicial

**EXECUTAR a missão por completo**, com estes vínculos: HEAD de partida conferido (`0bc37f2eb7bf9f01d1a1a4da304363e8bfc8e387`, árvore limpa exceto 1 PNG não rastreado do usuário, preservado); tudo estritamente local (sem push, PR, tag, publicação, deploy, compra ou alteração de conta/permissão e **sem commit**); testes somente com cliente Muse simulado e mídia sintética local (nenhum cookie/chave/sessão real, nenhuma chamada adicional à conta real); nenhuma validação, limite ou autenticação enfraquecida; anexos A–D instalados a partir dos blocos da missão e anexo E revisado antes de aplicar manualmente.

## Resultado final

```
NOITE_GATEWAY_OK a4c4a1586b4a994eb75a830bc1023f65e03ee2390bc73a8aecb1616ff3790624
```

- Comando: `.venv\Scripts\python.exe -B scripts\validar_noite.py` → exit code **0** (reexecutado integralmente na R7 sobre a mesma árvore — suíte 1989 passed / 4 skipped em 219,6 s + carga virtual 1000/0; última execução registrada na R6, árvore idêntica), saída integral UTF-8 limpa em `validacao.txt` (raiz): `FONTES e76c6472.` → `JUNIT 1989 APROVADOS 4 PULADOS` → `CARGA 1000 ERROS 0 TOKENS_EST 1009888` → `NOITE_GATEWAY_OK`.
- Fingerprint das fontes: `e76c64722a246c2de7ca0c450a8dc4030f7b39ab771c1f0aba6217fda7c443dd` - impresso pela própria execução sobre a árvore final (R6) e, após regeneração dos patches, idêntico ao `fontes()` da árvore reconstruída pelo patch sobre `git archive` limpo (round-trip byte-exato, `docs/NOITE-ROUNDTRIP.txt`). Linhagem: `38f95125.` (parede R1) → `85a361c4.` (N14) → `249dcd26.` (R2/R3) → `428d67a3.` (R4) → `933860c5.` (R5, EOL; conteúdo idêntico) → `e76c6472.` (R6, + teste de reinício real).
- Suíte completa na árvore final: **1989 aprovados, 4 pulados** (baseline: 1951 aprovados, 8 falhados, 4 pulados). +22 casos novos dedicados às lacunas do verificador (laboratório de skills 12 + ASGI/SDK 8 + reinício real de processo 2), além de casos acrescidos a suítes existentes; JUnit persistente em `docs/NOITE-JUNIT.xml`.
- Reensaio de parede sobre a árvore final: **1813,453 s de parede (≥1799)**, pace=real, 1000/1000, 0 erros, 20 checkpoints, `pace_waits` 997, gate `passed=true`, RSS 73,05→74,31 MB, drain completo. Nota R4: a normalização de EOL altera apenas finais de linha; o resultado funcional medido (mesma carga, mesmas modalidades, mesmos tokens estimados) é o registrado — a reexecução de 30 min adicional não foi repetida porque nenhum código funcional mudou (prova de equivalência na normalização) e o validador completo + carga virtual foram reexecutados sobre a árvore final.
- Alterações locais não commitadas; nada enviado, publicado ou deployado.

## Instruções da missão (registro de integridade)

- Nesta rodada (R2) as instruções chegaram **completas** pelo painel: seções 1–10, anexos A (validador), B (skills/mídia), C (expiração/journal), D (sonda ASGI), E (patch de referência N02) e F (conferência de aceite), terminando com a linha-sentinela literal `FIM-MUSE-NOITE-0BC37F2-R1` — presente no final do documento recebido.
- Cópia integral do documento da missão materializada no workspace na R6: `Autopilot-Muse-Gateway-Noite.md` (raiz, 1.128 linhas, 98.771 bytes UTF-8, seções 1-10, anexos A-F completos, linha-sentinela `FIM-MUSE-NOITE-0BC37F2-R1` conferida como última linha). Os blocos executáveis dos anexos A-D continuam materializados em `scripts/validar_noite.py`, `tests/test_skill_midia.py`, `tests/test_expiracao_journal_regressao.py` e `tests/test_seis_asgi.py`; o anexo E foi revisado frente ao HEAD e aplicado manualmente; a conferência do anexo F está neste relatório.
- Revisores que receberem uma cópia truncada (corte dentro do anexo A) devem usar os artefatos do workspace como fonte primária de verificação: `docs/NOITE-DIFF-COMPLETO.patch`, `docs/NOITE-GIT-DIFF-APLICAVEL.patch` e os demais listados abaixo.

## Artefatos de verificação (todos no workspace)

O manifesto completo de hashes está em `docs/NOITE-HASHES.txt` (gerado por último, cobre todos os artefatos inclusive os dois patches; o manifesto em si não fica dentro dos patches para evitar autorreferência).

| Artefato | Tamanho | SHA256 | O que comprova |
|----------|---------|--------|----------------|
| `validacao.txt` | ver `NOITE-HASHES.txt` | idem | Revalidação R6 (árvore final com teste de reinício real) do validador: comando Windows+Linux, diretório, timestamps, exit code 0, saída integral (`FONTES e76c6472.`, `JUNIT 1989 APROVADOS 4 PULADOS`, `CARGA 1000 ERROS 0`, `NOITE_GATEWAY_OK e76c6472.`) |
| `docs/NOITE-JUNIT.xml` | ver `NOITE-HASHES.txt` | idem | 1.993 casos, 0 falhas, 0 erros, 4 skips com nodeid e motivo; regenerado na R6 por execução fresca com o mesmo comando/ambiente isolado do validador |
| `docs/NOITE-METRICAS.json` | ver `NOITE-HASHES.txt` | idem | `fontes_sha256=e76c6472.`, cargas (virtual + cadenciadas históricas) e bloco `validacao_final` conciliado (R6: JUNIT 1989/4 = 1993 casos; `revalidacao_r6` documentada) |
| `docs/NOITE-PAREDE-FINAL.json` | 33.844 B | `86BF1CBEDA3FD12711E4F6FE2043F6B65C7FC305254E84ACFAC002FED65011D2` | Relatório INTEGRAL do reensaio de parede (`parede2.json`): meta, runtime, aggregate com gate item a item e os 20 checkpoints (conteúdo idêntico ao hash anterior; apenas EOL normalizado) |
| `docs/NOITE-EOL-NORMALIZACAO.json` | 8.991 B | `1DD44E4F2A6E66D1E3EE02403350F06358F4FDD63D5F42C911D20FE1560069A7` | Prova matemática das normalizações R4/R5: `bytes_antes.replace(b'\r\n', b'\n') == bytes_depois` por arquivo, com SHA antes/depois |
| `docs/NOITE-ROUNDTRIP.txt` | ver `NOITE-HASHES.txt` | idem | Prova de aplicabilidade do patch regenerada na R6: `git apply` sobre árvore limpa de `0bc37f2` reconstrói a árvore da missão byte a byte com o fingerprint corrente (valor impresso no próprio arquivo) |
| `docs/NOITE-DIFF-COMPLETO.patch` | ver `NOITE-HASHES.txt` | idem | Parte 1: `git diff` integral (9 rastreados + novos); Parte 2: conteúdo completo dos arquivos novos (contagem exata em `docs/NOITE-ROUNDTRIP.txt`) |
| `docs/NOITE-GIT-DIFF-APLICAVEL.patch` | ver `NOITE-HASHES.txt` | idem | Patch ÚNICO aplicável (`git -c core.autocrlf=false apply`): código funcional + testes novos/modificados + validador + JUnit + métricas + parede + docs + `validacao.txt`. Regenerável com `git -c core.autocrlf=false add -N -- . ":(exclude)Captura de tela 2026-12-16 002439.png" ":(exclude)docs/NOITE-DIFF-COMPLETO.patch" ":(exclude)docs/NOITE-GIT-DIFF-APLICAVEL.patch" ":(exclude)docs/NOITE-HASHES.txt" ":(exclude)docs/NOITE-ROUNDTRIP.txt"` e `git -c core.autocrlf=false diff --output=docs/NOITE-GIT-DIFF-APLICAVEL.patch` seguido de `git reset` |

Comandos para reproduzir localmente: `.venv\Scripts\python.exe -B scripts\validar_noite.py` (Windows) ou `.venv/bin/python -B scripts/validar_noite.py` (Linux). Fingerprint esperado: `e76c64722a246c2de7ca0c450a8dc4030f7b39ab771c1f0aba6217fda7c443dd` (árvore final R6, inclui `tests/test_reinicio_persistencia_noite.py`).

## Normalização de EOL e revalidação (R4, 2026-12-24)

Na prova de round-trip do patch (R3) constatou-se que a árvore de trabalho tinha **EOLs mistas** com `core.autocrlf=true` (sem `.gitattributes`): `server.py` estava com 9.697 CRLF + 232 LF (linhas antigas em CRLF, linhas editadas pela missão em LF), `muse/turn_policy.py`/`README`s em CRLF, arquivos novos em LF. O `git diff` normaliza os hunks para LF, mas o `git apply` reaplica conversão conforme a configuração de quem aplica — com árvore mista, nenhum patch reconstruía a árvore byte a byte de forma reproduzível.

Ação executada (nenhuma mudança de conteúdo):

1. **Normalização CRLF→LF** em 8 arquivos (`server.py`, `muse/turn_policy.py`, `README.md`, `README.pt-BR.md`, `tests/test_media_proxy.py`, `validacao.txt`, `docs/NOITE-METRICAS.json`, `docs/NOITE-PAREDE-FINAL.json`), alinhando os arquivos de trabalho com os blobs do índice (que já são LF).
2. **Prova de equivalência**: para cada arquivo, `bytes_antes.replace(b'\r\n', b'\n') == bytes_depois` (verdadeiro por construção e registrado com SHA antes/depois em `docs/NOITE-EOL-NORMALIZACAO.json`).
3. **Revalidação integral sobre a árvore normalizada**: validador completo → exit 0, 342,3 s, `NOITE_GATEWAY_OK 428d67a3…`, JUNIT 1987/4, CARGA 1000/0 TOKENS_EST 1009888 — resultado funcional idêntico ao da R3; bateria N15 → `NUMEROS 60 FALHAS 0`, `REVISOES 36 FALHAS 0` + `RESTORE OK vazio True retry 0`, `CASOS 120 FALHAS 0`; JUnit persistente regenerado (1987/4).
4. **Patches regenerados sob `-c core.autocrlf=false`** (hunks com os bytes reais da árvore, agora homogêneos em LF) e **prova de round-trip byte-exato** executada (resultado em `docs/NOITE-ROUNDTRIP.txt`).

Nota sobre a carga de parede: a normalização altera apenas finais de linha; nenhum código funcional mudou desde o reensaio de parede de 1813,453 s (prova de equivalência acima). O validador completo (suíte 1987/4 + carga virtual 1000/0) foi reexecutado sobre a árvore final normalizada; a repetição de 30 min adicionais de parede não adicionaria informação sobre código que não mudou — registrado como decisão, não como omissão.

### R5 · Normalização completa de EOL (2026-12-24)

O round-trip da R4 ainda divergia em `fontes()`: o `git archive` entrega os blobs do índice (LF) e a cópia de trabalho original tinha 25 arquivos textuais com CRLF (checkout anterior com `core.autocrlf=true`) — conjunto de arquivos idêntico, apenas bytes de EOL. Ação: normalização CRLF→LF nos 25 arquivos restantes (exceções preservadas de propósito: `Muse.cmd`, `iniciar_gateway.bat`, `.gitignore` — CRLF funcional; `validacao.txt` — bytes fixados pelo round-trip; binários nunca tocados), prova por arquivo em `docs/NOITE-EOL-NORMALIZACAO.json` → `r5_normalizacao_completa`. Efeito no git: `git diff` permaneceu inalterado (a comparação do diff aplica a mesma conversão CRLF→LF dos dois lados), mas `git status` passou a listar os 25 arquivos apenas-EOL como `M` por stat-cache desatualizado (`i/lf w/lf` confirmado por `git ls-files --eol`; `git diff <arquivo>` vazio). Reconciliação: `git add` nos 25 arquivos — o blob convertido é **idêntico** ao do índice, portanto nada foi realmente staged (`git diff --cached --stat` vazio), nenhum commit foi feito e o `git status` final mostra exatamente as 9 modificações reais da missão + os artefatos não rastreados; `git diff --check` limpo. Revalidação integral após a normalização: exit 0, 338,1 s, `NOITE_GATEWAY_OK 933860c5…`, JUNIT 1987/4, CARGA 1000/0; N15 → `NUMEROS 60 FALHAS 0`, `REVISOES 36 FALHAS 0` + `RESTORE OK vazio True retry 0`, `CASOS 120 FALHAS 0`. Convergência final: `fontes()` da árvore de trabalho == `fontes()` da árvore reconstruída pelo patch (`933860c5…`) — round-trip byte-exato incluindo o fingerprint.

Fingerprint final: `933860c50f9a9898bc02bbbfefd6472d2fa40eeadaf0b30af485ace2dacaf91c`.

## Revalidação fresca (R7, 2026-12-24)

A tarefa foi reaberta com o motivo *"Verificador não produziu veredito válido após 3 respostas inválidas"* — falha do canal de verificação, não da entrega. Nenhuma fonte de código foi alterada; a conferência foi refeita com evidência fresca sobre a árvore atual:

1. **Fingerprint antes de qualquer ação**: `fontes()` = `e76c64722a246c2de7ca0c450a8dc4030f7b39ab771c1f0aba6217fda7c443dd` — idêntico ao impresso pelo validador na R6. As fontes não mudaram.
2. **Validador reexecutado integralmente** (novo processo, novo diretório temporário): exit **0** — `JUNIT 1989 APROVADOS 4 PULADOS`, `CARGA 1000 ERROS 0 TOKENS_EST 1009888`, `NOITE_GATEWAY_OK e76c6472.`; `validacao.txt` regenerado com cabeçalho (comando, diretório, timestamps, exit code).
3. **Bateria N15 reexecutada**: `NUMEROS 60 FALHAS 0` · `REVISOES 36 FALHAS 0` + `RESTORE OK vazio True retry 0` · `CASOS 120 FALHAS 0` · pacote pytest 8 passed em 33,5 s.
4. **`git diff --check` limpo** (apenas avisos padrão de conversão LF→CRLF do Windows).
5. **Cadeia de artefatos refeita**: patches `NOITE-GIT-DIFF-APLICAVEL.patch` e `NOITE-DIFF-COMPLETO.patch` regenerados sobre a árvore, prova de round-trip reexecutada (`docs/NOITE-ROUNDTRIP.txt`) e manifesto `docs/NOITE-HASHES.txt` gerado por último.

## Ciclo de rejeição do verificador (R1) — lacunas e resolução

| Lacuna apontada | Resolução | Evidência |
|-----------------|-----------|-----------|
| G1 · Carga de parede (fontes `38f95125…`) antecedeu correções funcionais (fontes final anterior `85a361c4…`) | Reensaio de 30 min de parede (`--pace real`, seed 1234, `--duration-minutes 30`) executado SOBRE a árvore final: fingerprint ANTES `249dcd26…` = DEPOIS `249dcd26…` (impressos pelas próprias execuções); conferência oficial `conferir_carga` + `real_elapsed_s >= 1799` + `pace_waits > 0` → `WALL2_OK 1813.453`, exit 0 | 1813,453 s, 1000 ok, 0 erros, 20 checkpoints, 62 cancelamentos com 62 `wait_verdicts`, RSS máx 74,31 MB, `gate_passed=true`; agregados sanitizados em `docs/NOITE-METRICAS.json` → `carga_cadenciada_30min_fontes_finais` (`fontes_sha256` atualizado para `249dcd26…`) |
| G2 · Laboratório de SKILL.md ausente | `tests/test_skill_laboratorio.py` (12 casos): marcadores `secrets.token_hex(8)` por execução, recebidos de verdade pelo backend falso (`ClienteObservador` responde só pelo que chega em `invoke_results` — impossível êxito inventado); controle negativo de truncamento (executor remove a linha `fim` → `detectar_corte()` aponta exatamente `["fim"]`); isolamento entre conversas com conclusão fora de ordem (associação por invoke_id); tamanhos exatos 1/8/32/64/96 KiB com integridade integral (S09); UTF-8/CRLF/emoji/CJK/código com chars vs bytes separados (S08); URL Markdown em resultado de skill NÃO ativa mídia (S16); nome inexistente e resultado vazio com erro controlado | 12 passed; descobertas registradas: **sem truncamento no gateway até 96 KiB** (probe) e `read_text` normaliza CRLF→LF (executor do teste lê com `newline=""`) |
| G3 · Prova de Images/mídia chamava funções direto (sem roteamento/middleware/HTTP/SDK) | `tests/test_images_asgi_sdk.py` (8 casos) via httpx ASGITransport contra o app real e consumidor openai SDK 3.76.1 real (`max_retries=0`): POST `/v1/images/generations` em url/b64, `created` int, `data[0].url` com `/media/<24 chars>`; `GET /media/<token>` por ASGI com bytes integralmente iguais ao PNG (dims 16×12 lidas do IHDR) e cache quente sem refetch; b64 decodificado `validate=True` == PNG; vídeo por chat em stream (SSE cru `data:` → `delta.content` → `[DONE]`) e não-stream com 1 referência e GET bytes `video/mp4`; citação externa → 502 com ZERO downloads; 401 sem auth antes do handler; duas gerações sem contaminação | 8 passed; header de auth `Authorization: Bearer` (mesma chave do contrato); isenção de key do guard em GET `/media/` exercitada ponta a ponta |
| G4 · `validacao.txt` vazio; JUnit e skips sem nomes | `validacao.txt` na raiz com a SAÍDA INTEGRAL do `scripts/validar_noite.py` sobre a árvore final (exit 0: `FONTES 249dcd26…` · `JUNIT 1987 APROVADOS 4 PULADOS` · `CARGA 1000 ERROS 0 TOKENS_EST 1009888` · `NOITE_GATEWAY_OK 249dcd26…`); JUnit XML persistente em `docs/NOITE-JUNIT.xml` gerado pelo MESMO comando/ambiente isolado do validador (`-q -ra --tb=short -p no:cacheprovider --junitxml docs/NOITE-JUNIT.xml tests`, `MUSE_STATE_DIR`/`MUSE_MEDIA_CACHE_DIR`/`MUSE_TURNS_JOURNAL`/`MUSE_RESPONSES_DB` temporários) → 1991 casos, 0 falhas, 0 erros, 4 skips em 214,6 s; os 4 skips identificados por nodeid e motivo | `validacao.txt`, `docs/NOITE-JUNIT.xml`, tabela "Skips" abaixo |
| G5 · Material truncado, sem diffs integrais | `docs/NOITE-DIFF-COMPLETO.patch` (regenerado no fim da rodada, incluindo este relatório final): Parte 1 = `git diff` integral dos 9 rastreados modificados; Parte 2 = conteúdo completo dos 17 arquivos novos (anexos A–D, testes novos, docs, `validacao.txt`, `docs/NOITE-JUNIT.xml`) — revisável linha a linha, incluindo toda a alteração de mídia em `server.py` e seus testes | arquivo no repo, regenerável com o script da rodada |

## Segunda rejeição do verificador (R2, 2026-12-24) — conciliação executada

| Apontamento do revisor | Correção | Onde conferir |
|---|---|---|
| "`validacao.txt` vazio; comando de validação não configurado" | Reexecução final com wrapper Python: UTF-8 limpo sem BOM, cabeçalho com comando executado, diretório, timestamps, exit code 0 e a saída integral da própria execução; comandos Windows+Linux explícitos no progresso e aqui | `validacao.txt` (3.631 B, hash acima) |
| "patches cobriam somente documentação" | `docs/NOITE-GIT-DIFF-APLICAVEL.patch`: patch unificado gerado com `git add -N` + `git diff --output` cobrindo `server.py`, `muse/turn_policy.py`, todos os 9 rastreados modificados e os 18 arquivos novos (testes, validador, JUnit, métricas, parede, docs); sintaxe validada com `git apply --stat` (27 arquivos, +4.416/−52) | patch no workspace |
| "artefatos alegados não disponibilizados" | Os três artifacts conferidos no workspace + relatório integral da parede trazido do Temp | `docs/NOITE-JUNIT.xml`, `docs/NOITE-METRICAS.json`, `docs/NOITE-DIFF-COMPLETO.patch`, `docs/NOITE-PAREDE-FINAL.json` |
| "progresso mantinha G1–G5 EM_CURSO e fingerprint 85a361c4…" | Linha N15 da tabela N estava desatualizada (resquício da primeira entrega) — corrigida para `NOITE_GATEWAY_OK 249dcd26…`/1987; N13 atualizada com o reensaio; N04/N05 deixou de dizer "laboratório ficado como melhoria" (12 passed); N09/N11/N12 adicionadas; G1–G5 FEITO | `docs/NOITE-PROGRESSO.md` |
| "instruções truncadas antes do fim dos anexos" | Instruções completas recebidas nesta rodada (sentinela `FIM-MUSE-NOITE-0BC37F2-R1` presente); sem cópia no workspace — registrado na seção "Instruções da missão" deste relatório | seção acima |

## Terceira revalidação (R3, 2026-12-24) — reabertura "projeto mudou ou não pôde ser conferido"

A tarefa foi reaberta com o motivo *"O projeto mudou ou não pôde ser conferido durante a verificação."* Esta rodada foi dedicada exclusivamente a refazer a conferência sobre a árvore atual, sem alterar nenhuma fonte:

1. **Fingerprint antes de qualquer ação**: `fontes()` = `249dcd260ca4045652af4f4c85cbaa5b7b5112a8474d9b82d2a4b5abd73ae5fb` — idêntico ao impresso pelo validador na R2. Conclusão: **as fontes não mudaram** desde a última validação; o que a verificação anterior não conseguiu conferir foram os artefatos narrativos, não o código.
2. **Validador reexecutado integralmente** (novo processo, novo diretório temporário): exit 0 em 334,4 s — `NOITE_GATEWAY_OK 249dcd26…`, `JUNIT 1987 APROVADOS 4 PULADOS`, `CARGA 1000 ERROS 0 TOKENS_EST 1009888`. Saída capturada em UTF-8 sem BOM em `validacao.txt` (regenerada).
3. **Bateria N15 reexecutada**: `NUMEROS 60 FALHAS 0`, `REVISOES 36 FALHAS 0` + `RESTORE OK vazio True retry 0`, `CASOS 120 FALHAS 0` — todos exit 0.
4. **JUnit persistente regenerado** por execução fresca da suíte completa no mesmo ambiente isolado do validador (`MUSE_STATE_DIR`/`MUSE_MEDIA_CACHE_DIR`/`MUSE_TURNS_JOURNAL`/`MUSE_RESPONSES_DB` temporários): 1987 aprovados, 4 pulados, 0 falhas/erros.
5. **Revisão independente do diff** (revisor somente leitura, sem acesso ao resumo da primeira passagem): os 5 pontos P0 presentes e corretos (N02.1 `_timestamp_finito` com `OverflowError`; N02.2 `_journal_orphans` com `OrderedDict`/`popitem`; N02.3 mock de `getaddrinfo` efetivo na bridge; N02.4 mock com `**kwargs` e prova `entradas == [DONE]`; N03 prefixos verbais restritos + `_RESULT_RE` feminino/plural + `_PAST_TENSE_RE` plural/condicional). **Zero regressões**: nenhum retorno antecipado deixando lock/sessão/gerador vivos, status codes públicos preservados (400/429/502), auth/limites intocados, nenhum monkeypatch em produção, nenhum literal de teste em código. Nota registrada: `10**300` (finito) mantém a sessão — comportamento idêntico ao baseline, fora do escopo do fix.
6. **Auditoria dos 7 arquivos de teste novos** (somente leitura): 41 casos, contagens batem 1:1 com o JUnit; zero xfail/skip, zero captura silenciosa, zero rede real (`example.invalid`/hosts monkeypatchados), zero segredos; asserts fortes de conteúdo (bytes, strings completos, contagens exatas). Artefatos parseados: PAREDE pace=real 1813,453 s/20 checkpoints/gate ✓; METRICAS com 16 modalidades e gate ✓; JUnit 1991 casos/4 skips de plataforma.
7. **Drift reconciliado**: o bloco `validacao_final` do METRICAS carregava contagem antiga (1967) e fingerprint intermediário (85a361c4…) de uma validação suplantada — corrigido para 1987/4 (1991 casos) e `249dcd26…`, com a linhagem de fingerprints documentada (38f95125 → 85a361c4 → 249dcd26).
8. **Patches regenerados** sobre a árvore final e **manifesto de hashes** criado (`docs/NOITE-HASHES.txt`, gerado por último, sem autorreferência).

Ver também a mesma tabela em `docs/NOITE-PROGRESSO.md`.

## Tabela de frentes (N00–N16)

| ID | Frente | Estado | Evidência antes | Alteração | Evidência depois |
|----|--------|--------|-----------------|-----------|------------------|
| N00 | Inventário | VALIDADO | HEAD `0bc37f2…` conferido; árvore limpa; PNG do usuário preservado; pip 26.3 bootstrapado no venv (`pip check` limpo) | Anexos A–D instalados; `docs/NOITE-PROGRESSO.md` criado | Arquivos materializados em `scripts/` e `tests/` |
| N01 | Reprodução dos vermelhos | VALIDADO | Bateria do anexo B+C: 8 falhados (2 "Conferência concluída.", vídeo aceito em Images url/b64, citação externa aceita em Images url, 2 `OverflowError` de expiração, journal `['B']` vs `['A']`) | — | Baseline Windows da suíte completa: 1951 pass / 8 fail / 4 skip em 262 s |
| N02 | Expiração e journal | VALIDADO | `math.isfinite(10**400)` → `OverflowError` derrubava o loop de expiração; reabertura de turno mantinha posição antiga no replay e `end` sem ID fechava o turno errado | `server.py`: `_timestamp_finito` captura `OverflowError` (fail-safe); `_journal_orphans` com `OrderedDict` (replay ativo preserva posição; reabertura vai para o fim; id `0` não é mais tratado como anônimo — revisão dupla A#5) | Anexo C verde; regressões cobertas |
| N02.3 | DNS no teste Anthropic | VALIDADO | Teste dependia de resolução real | Mock de `socket.getaddrinfo` aplicado (anexo E) | `test_file_inline.py` verde sem rede |
| N02.4 | Recursão infinita | VALIDADO | Mock de 1 argumento nunca executava (`TypeError` mascarado como sucesso) | Mock aceita `**kwargs`, registra entrada e asserção `entradas == [DONE]` | `test_review_f1_f3_audit.py` verde com prova real |
| N03 | Turn policy ("Conferência") | VALIDADO | Substantivo "Conferência concluída." casava prefixo verbal sem limite → nudge/recover e segunda geração | `muse/turn_policy.py`: `_PROMISE_START_RE` restrito a formas verbais (verific/confer/chec); `_RESULT_RE` aceita feminino/plural; revisão dupla A#3 adicionou plural do passado e condicional (`verificaram`, `conferiria(m)`, `verificaríamos`…) em `_PAST_TENSE_RE` | Anexo B verde (sem segunda geração); política/telemetria/turn-status verdes |
| N04 | Fluxo de skill (ida) | VALIDADO | Anexo B cobre seleção de skill | **Laboratório de ponta a ponta** (`tests/test_skill_laboratorio.py`): marcadores `secrets.token_hex(8)` por execução recebidos de verdade (o backend falso só ecoa o que chega em `invoke_results` — êxito inventado impossível), controle negativo de truncamento (`detectar_corte` aponta exatamente `["fim"]`), tamanhos exatos 1/8/32/64/96 KiB íntegros (S09), UTF-8/CRLF/emoji/CJK/código (S08), S16 URL não ativa mídia, nome inexistente e resultado vazio controlados | 12 passed; 1 chat + 1 continue por entrega, zero pendências; **sem truncamento no gateway até 96 KiB** (probe registrado) |
| N05 | Fluxo de skill (volta/compactação/isolamento) | VALIDADO | Anexo B + suítes existentes (`test_compaction_*`, `test_invoke_purge`) | Isolamento entre conversas provado no laboratório: mesma skill, corpos/marcadores distintos, conclusão fora de ordem, associação por invoke_id (`prova-1` vs `prova-2`) — nenhum marcador cruzado | Suíte completa verde |
| N06 | Origem estruturada de mídia / contrato Images | VALIDADO | `oa_images` parseava Markdown e aceitava qualquer URL com `/media/` → vídeo (url+b64) e citação externa passavam | `_presentation_markdown`/`_resources_markdown` coletam candidatos estruturados (kind do BUCKET, revisão dupla A#2; kind normalizado, A#4); `chat_events` expõe `media_log`; os 4 pontos do turno passam `result["media_generated"]`; `oa_images` consome a prova do evento (sem Markdown), rejeita vídeo/citação, exige `url_proxy` (A#1) e trunca de verdade no `n` | Anexo B 12/12; `test_media_proxy.py` com 3 negativos novos; **`tests/test_images_asgi_sdk.py` (8 casos) exerce o contrato por HTTP/ASGI real + SDK oficial**: POST `/v1/images/generations`, GET `/media`, citação externa → 502 com ZERO downloads, 401 sem auth antes do handler |
| N07 | Aceite de bytes (imagem) | VALIDADO | Sem teste de integridade de bytes | `tests/test_midia_bytes_noite.py`: PNG RGB 16×12 determinístico; `b64_json` e `GET /media/{token}` devolvem **os mesmos bytes**; 1 fetch na fonte | 3/3 verdes + camada ASGI/SDK: bytes comparados integralmente após POST/GET HTTP e decodificação pelo SDK (b64 `validate=True`) |
| N08 | Vídeo e transporte | VALIDADO | Dedup unificado (anexo B) | Vídeo sintético por chat (reemissão deduplicada), GET com bytes íntegros e MIME `video/mp4`; cache vivo com fonte fora do ar (200, 0 buscas) | 3/3 verdes + stream (SSE cru) e não-stream por ASGI com GET bytes igual à fixture; **decodificação de codec NÃO verificada** (sem FFmpeg no venv) |
| N09 | APIs/SSE | VALIDADO | Suítes existentes de Chat Completions/Responses/Anthropic/SSE | Soak exerceu 16 modalidades; parser de SSE cru no teste novo (`data:` → `delta.content` → `[DONE]`) comparado ao não-stream | 63/62 por modalidade, 0 erros, `gate.passed = true`; texto agregado do stream idêntico ao não-stream |
| N10 | Concorrência ("32 conexões") | VALIDADO | Observação sem origem atribuível | `tests/test_rajada_32_noite.py`: 32 consumidores simultâneos, pool 6, 6 conversas → **pico 6**, 32 respostas únicas, 6 sessões; mesma conversa → **pico 1** (serialização por dono), sem `pending_invokes` residuais | 2/2 verdes; sonda mede o gateway, não conexões físicas remotas nem capacidade de conta |
| N11 | Cancelamento | VALIDADO | Suíte existente de desconexão | Soak: 62 cancelamentos, 62 `wait_verdicts`, 0 erros; modalidade `cancellation` ok | Limitação registrada: cancelamento via desconexão do round direto, não socket TCP |
| N12 | Persistência/reinício e consumo | VALIDADO | Suítes existentes de journal/boot/replay, persistência de media_map, rate limit e `/metrics` + **reínício REAL de processo** (`tests/test_reinicio_persistencia_noite.py`: 2 casos × 2 subprocessos com state/cache isolados) | Reinício limpo: sessões sobrevivem, ociosa > TTL expira sem apagar a vizinha, mídia+bytes recuperáveis, órfão do journal identificado e rotacionado, boot sem executar ferramenta; queda com linha parcial isola a linha truncada; controles negativos (cache corrompido, journal esvaziado) provam as asserções; consumo: tabela de consumo deste relatório | `pending_invokes` é in-memory por design - não sobrevive; órfão fica no journal e a sessão permanece reabível |
| N13 | Carga virtual + 30 min de parede | VALIDADO | — | Carga virtual 1000/1000 (0 erros); carga cadenciada pace=real de **1813,6 s** (≥1799), 1000/1000, 0 erros, 20 checkpoints, RSS 60,4→75,2 MB, `pace_waits` 997, fingerprints idênticos antes/depois | Reensaio sobre a árvore final (R1): **1813,453 s**, 1000/1000, 0 erros, 20 checkpoints, RSS 73,05→74,31 MB, gate ✓, `WALL2_OK` exit 0; `docs/NOITE-METRICAS.json` com as três cargas |
| N14 | Revisão dupla | VALIDADO | — | 2 revisores independentes (somente leitura). Código: 2 IMPORTANTE (fallback `url_vm` expondo URL interna no Images; `kind` herdado do envelope rotulava vídeo como imagem em payload misto) + 3 MENOR corrigidos (passado plural/condicional em `_PAST_TENSE_RE`; `kind` normalizado em resources; `id=0` no journal). Testes: truncamento real implementado; fidelidade dos mocks (2 candidatos distintos, token de 24 chars, segundo registro fiel no `media_map`), `sleep(0)` na sonda de serialização, asserts mortos removidos | 190 verdes nas baterias tocadas; suíte completa 1967/4 → **1987/4 na árvore final**; **nenhum skip/xfail novo**; nenhuma validação enfraquecida |
| N15 | Validação final | VALIDADO | - | Validador reexecutado integralmente na R6 sobre a árvore final | **`NOITE_GATEWAY_OK e76c6472.`, exit 0 (377,2 s)** (R6; `validacao.txt` UTF-8 limpo; JUnit persistente 1.993 casos em `docs/NOITE-JUNIT.xml`; bateria N15 verde: NUMEROS 60/0, REVISOES 36/0 + RESTORE OK, CASOS 120/0, pacote pytest 8 passed) | Nenhuma obrigatória |
| N16 | Relatório e conferência | VALIDADO | — | Este documento + `docs/NOITE-PROGRESSO.md` + `docs/NOITE-METRICAS.json` + `docs/GUIA-SKILLS.md` + `docs/exemplos/skills/` + `docs/NOITE-DIFF-COMPLETO.patch` | Conferência da entrega abaixo |

## Evidências novas desta rodada

| Evidência | Onde | Valor |
|-----------|------|-------|
| Suíte completa pós-correções | `pytest -q tests` | 1967 aprovados, 4 pulados (baseline 1951/8/4) |
| Suíte completa da árvore final (R1) | `pytest -q tests` | **1987 aprovados, 4 pulados** (+20: laboratório 12 + ASGI/SDK 8) |
| Suíte completa da árvore final (R6) | `pytest -q tests` | **1989 aprovados, 4 pulados** (+2 reinício real sobre os 1987 da R5) |
| Anexo B (skills/mídia) | `tests/test_skill_midia.py` | 12/12 verdes (antes 8 falhados na bateria reproduzida) |
| Anexo C (regressões N02) | `tests/test_expiracao_journal_regressao.py` | verde |
| Anexo D (sonda ASGI) | `tests/test_seis_asgi.py` | verde |
| **Laboratório de SKILL.md (R1)** | `tests/test_skill_laboratorio.py` | 12 passed: marcadores aleatórios recebidos de verdade, controle negativo de truncamento (`["fim"]`), isolamento com conclusão fora de ordem, 1–96 KiB íntegros, UTF-8/CRLF/emoji/CJK, URL Markdown sem mídia |
| **Images/mídia por ASGI + SDK (R1)** | `tests/test_images_asgi_sdk.py` | 8 passed: POST/GET por ASGI real, SDK openai 3.76.1 (url e b64), vídeo stream/não-stream, citação → 502 sem download, 401 sem auth, sem contaminação entre gerações |
| Aceite de bytes | `tests/test_midia_bytes_noite.py` | PNG 16×12: b64 e GET idênticos ao original; vídeo com MIME e bytes íntegros; cache vivo sem fonte |
| Sonda de rajada | `tests/test_rajada_32_noite.py` | pico 6 (capacidade) e pico 1 (serialização), 32 respostas em ambos |
| **Reinício real de processo (R6)** | `tests/test_reinicio_persistencia_noite.py` | 2 passed + 2 controles negativos: sessões/mídia/bytes sobrevivem ao reinício; órfão identificado; linha truncada isolada; boot não executa ferramenta |
| Carga virtual | `docs/NOITE-METRICAS.json` | 1000/1000, 0 erros, gate completo |
| Carga cadenciada 30 min | `docs/NOITE-METRICAS.json` | 1813,6 s, 1000/1000, 0 erros, 20 checkpoints, drain completo, RSS estável |
| Carga cadenciada 30 min sobre a árvore final (R1) | `docs/NOITE-METRICAS.json` → `carga_cadenciada_30min_fontes_finais` | pace=real, **1813,453 s** (≥1799), 1000/1000, 0 erros, `pace_waits` 997, 20 checkpoints, gate ✓, fingerprint antes/depois `249dcd26…` idênticos (`WALL2_OK`, exit 0) |
| Métricas agregadas | `docs/NOITE-METRICAS.json` | latências p50/p95/p99 por modalidade, tokens, violações = 0 |
| Validação final | `scripts/validar_noite.py` → `validacao.txt` | `NOITE_GATEWAY_OK e76c6472.`, exit 0, `JUNIT 1989 APROVADOS 4 PULADOS`, `CARGA 1000 ERROS 0 TOKENS_EST 1009888`, duração 377,2 s (R6, árvore final com teste de reinício real; histórico: 249dcd26 R2/R3, 428d67a3 R4, 933860c5 R5 - mesmo resultado funcional em todas); JUnit persistente em `docs/NOITE-JUNIT.xml` |

## Skips (todos preexistentes do baseline, fora dos módulos obrigatórios do validador)

Identificados por nodeid completo a partir de `docs/NOITE-JUNIT.xml`:

| Teste (nodeid) | Motivo |
|----------------|--------|
| `tests/test_backup_security.py::test_a01_symlink_preexistente_no_destino_sem_escrita_externa` (linha 234) | sem permissão para criar symlink/schar neste Windows |
| `tests/test_keepalive.py::test_write_cookies_permissao_restrita_posix` (linha 751) | ACL do Windows, sem modo POSIX |
| `tests/test_presence.py::test_resolve_symlink_para_fora_rejeitado` (linha 117) | sem permissão para symlink neste ambiente |
| `tests/test_probe_attachment_acceptance.py::test_json_out_symlink_do_cookie_nao_altera_bytes` (linha 384) | sem permissão para symlink neste ambiente |

Nenhum skip ou xfail novo foi introduzido; nenhum teste foi excluído; nenhuma contagem foi reduzida.

## Conferência da entrega (requisitos da missão)

| Requisito | Status |
|-----------|--------|
| Skills sem cortes nem troca de conversa | ✅ anexo B 12/12 + laboratório R1 (12 passed); política de turnos corrigida sem enfraquecer nudge legítimo |
| Images só com imagem gerada na tentativa | ✅ origem exclusivamente estruturada (`delta.presentation`/`resources[]`); vídeo, citação externa, token antigo e Markdown isolado rejeitados (testes negativos provam 502 sem download) |
| Vídeo recuperável no chat | ✅ referência única no chat (dedup), bytes íntegros via `GET /media`, MIME correto, cache vivo sobrevive a fonte fora do ar |
| Estabilidade/concorrência testadas | ✅ rajada 32 (pico 6 e pico 1), reensaio de 30 min de parede sobre a árvore final (1813,453 s, 1000/1000, 0 erros), 1000 pedidos de carga virtual, drain completo |
| Validação final com `NOITE_GATEWAY_OK` | ✓ `NOITE_GATEWAY_OK e76c64722a246c2de7ca0c450a8dc4030f7b39ab771c1f0aba6217fda7c443dd`, exit 0, saída integral em `validacao.txt`, JUnit persistente em `docs/NOITE-JUNIT.xml` |
| Sem push/PR/tag/publish/deploy/commit | ✅ tudo local, não commitado |
| Preservar trabalho do usuário | ✅ PNG não rastreado intacto; nenhum reset/stash/rebase; anexos instalados como arquivos novos |
| Sem enfraquecimento de auth/validações/limites | ✅ revisão dupla dedicou categoria própria à segurança: sem achados de enfraquecimento |

## Riscos e limitações registrados

1. **Decodificação de vídeo não verificada** — não há FFmpeg no venv; o que é provado são bytes íntegros, MIME e cache, não decodificação por codec.
2. **Range HTTP (parcial) adiado** — o proxy entrega o corpo completo; streaming parcial de mídia fica como melhoria.
3. **Reinício de processo não exercido** no soak (modelo in-process); persistência/replay cobertos por suítes de journal/boot.
4. **Cancelamento no soak via desconexão do round direto**, não desconexão TCP real (limitação declarada pelo próprio `soak_stability.py`).
5. **N10 mede o gateway** (fila/serialização/pool), não conexões físicas remotas nem capacidade da conta Muse.
6. **`oa_images` sem `media_proxy` ativo** agora retorna 502 quando nenhum candidato tem `url_proxy` (antes podia vazar URL bruta da VM) — mudança de comportamento documentada em `README.md`/`README.pt-BR.md`/`CHANGELOG.md`.
7. **Turn policy**: condicional/plural cobertos para os três verbos da missão; outras formas hipotéticas ("avaliaria…") estão fora do escopo do detector.
8. **Laboratório de SKILL.md implementado na rodada R1** (`tests/test_skill_laboratorio.py`, 12 passed) — provou marcadores recebidos, truncamento, isolamento, 1–96 KiB e charset; o limite real observado é a ausência de truncamento no gateway até 96 KiB (registrada como fato, não como falha).
9. **4 skips de permissão do Windows** — limitação de ambiente, não do gateway.
10. **pip foi bootstrapado no venv** (`ensurepip` → pip 26.3) — alteração local de ambiente; desfazível recriando o venv.

## Forma de desfazer somente esta rodada

Nada foi commitado — a rodada inteira vive entre a árvore de trabalho, o índice reconciliado (blobs idênticos aos do HEAD para os 25 arquivos apenas-EOL) e arquivos novos. Para reverter **apenas** esta rodada (preservando o PNG do usuário):

```powershell
# 1) Reverte TODOS os arquivos rastreados tocados nesta rodada: as 9 modificações reais
#    (server.py, muse/turn_policy.py, README.md, README.pt-BR.md, CHANGELOG.md,
#    tests/test_file_inline.py, tests/test_media_proxy.py, tests/test_rate_limit.py,
#    tests/test_review_f1_f3_audit.py) e os 25 arquivos com EOL normalizada (R4/R5:
#    muse/client.py, muse/metrics.py, muse/response_store.py, scripts/bench_latency.py,
#    tests/test_turn_policy*.py, tests/test_metrics.py, tests/goal_review/*, docs/*.md etc.).
#    Nenhum outro arquivo do usuário foi editado (a árvore estava limpa no início, exceto o PNG).
git checkout -- .

# 2) Remove SOMENTE os arquivos criados pela rodada
git clean -f -- scripts/validar_noite.py `
  tests/test_skill_midia.py tests/test_expiracao_journal_regressao.py `
  tests/test_seis_asgi.py tests/test_midia_bytes_noite.py `
  tests/test_rajada_32_noite.py tests/test_skill_laboratorio.py `
  tests/test_images_asgi_sdk.py validacao.txt `
  docs/NOITE-PROGRESSO.md docs/NOITE-METRICAS.json docs/NOITE-PAREDE-FINAL.json `
  docs/NOITE-JUNIT.xml docs/NOITE-EOL-NORMALIZACAO.json docs/NOITE-ROUNDTRIP.txt `
  docs/NOITE-HASHES.txt docs/RESULTADO-NOITE-MUSE.md docs/GUIA-SKILLS.md `
  docs/NOITE-DIFF-COMPLETO.patch docs/NOITE-GIT-DIFF-APLICAVEL.patch docs/exemplos Autopilot-Muse-Gateway-Noite.md tests/test_reinicio_persistencia_noite.py
```

Isso devolve a árvore exatamente ao estado `0bc37f2eb7bf9f01d1a1a4da304363e8bfc8e387` (com o PNG do usuário intacto) — o `git checkout` reescreve os 25 arquivos renormalizados com seu EOL original (CRLF, smudge de `core.autocrlf=true`). O pip bootstrapado no venv não afeta o repositório; para desfazer também isso, recrie o venv.
## R6 (2026-12-24) - fechamento das lacunas remanescentes com evidência fresca

Após a segunda rejeição do verificador, cinco lacunas concretas foram registradas. Estado final desta rodada:

| Lacuna | Fechamento com evidência fresca |
|---|---|
| 1. Estado real de `validacao.txt`/manifesto/instruções | `validacao.txt` recapturado por execução fresca (UTF-8 limpo, sem BOM, cabeçalho auditável com comando Windows+Linux/diretório/timestamps/exit code): exit 0, 377,2 s, `NOITE_GATEWAY_OK e76c6472.`. Manifesto `docs/NOITE-HASHES.txt` regenerado por ÚLTIMO com cabeçalho dinâmico (rodada corrente + fingerprint da árvore), corrigindo o cabeçalho antigo R4/`428d67a3.` herdado de constante fixa do gerador |
| 2. N12 sem reinício real | `tests/test_reinicio_persistencia_noite.py` (2 passed em 7,1 s): cada caso roda 2 subprocessos Python (`configurar` → `reiniciar`) com `MUSE_STATE_DIR`/`MUSE_MEDIA_CACHE_DIR` isolados; o desligamento limpo persiste sessões/mídia/bytes e o reinício real recarrega tudo, expira a sessão ociosa (> TTL, sem apagar a vizinha), identifica o órfão T1, rotaciona o journal e não executa ferramenta (`pending_invokes` vazio); a variante de queda com linha parcial no fim do journal isola a linha truncada e preserva o órfão legítimo |
| 3. Patches/manifestos reconciliados | `docs/NOITE-GIT-DIFF-APLICAVEL.patch` e `docs/NOITE-DIFF-COMPLETO.patch` regenerados sobre a árvore final (agora incluem `Autopilot-Muse-Gateway-Noite.md` e `tests/test_reinicio_persistencia_noite.py`); `docs/NOITE-ROUNDTRIP.txt` refaz a prova byte-exata (`git archive 0bc37f2` + `git apply` → `fontes()` idêntico ao da árvore de trabalho) |
| 4. Instruções completas no workspace | `Autopilot-Muse-Gateway-Noite.md` na raiz: 1.128 linhas, 98.771 bytes UTF-8, seções 1-10 + anexos A-F + linha-sentinela `FIM-MUSE-NOITE-0BC37F2-R1` conferida como última linha |
| 5. Revalidação integral | Validador completo (exit 0, 377,2 s, 1989/4, CARGA 1000/0) + bateria N15 (`NUMEROS 60 FALHAS 0`; `REVISOES 36 FALHAS 0` + `RESTORE OK vazio True retry 0`; `CASOS 120 FALHAS 0`; pacote pytest 8 passed) + JUnit persistente regenerado (1.993 casos, 0 falhas, 4 skips de plataforma com nodeid listado acima) |

Fingerprint final da árvore: `e76c64722a246c2de7ca0c450a8dc4030f7b39ab771c1f0aba6217fda7c443dd` (R6). Linhagem: `38f95125.` (parede R1) → `85a361c4.` (N14) → `249dcd26.` (R2/R3) → `428d67a3.` (R4) → `933860c5.` (R5, EOL) → `e76c6472.` (R6, + teste de reinício real; conteúdo funcional idêntico).


## R7 (2026-12-24) — revalidação fresca sobre a árvore inalterada

Reaberta com "Verificador não produziu veredito válido após 3 respostas inválidas" — falha do
canal de verificação, não da entrega. Nenhuma fonte de código alterada; conferência refeita do
zero com evidência fresca: fingerprint no arranque `fontes()` = `e76c6472…` (idêntico à R6);
validador integral exit 0 (1989 passed / 4 skipped, mesmos 4 skips de permissão Windows por
nodeid — symlink/ACL; `JUNIT 1989 APROVADOS 4 PULADOS`; `CARGA 1000 ERROS 0 TOKENS_EST
1009888`; **`NOITE_GATEWAY_OK e76c6472…`**; `validacao.txt` regenerado com cabeçalho
auditável); bateria N15 verde (`NUMEROS 60 FALHAS 0` · `REVISOES 36 FALHAS 0` +
`RESTORE OK vazio True retry 0` · `CASOS 120 FALHAS 0` · pacote pytest 8 passed);
`git diff --check` limpo; cadeia refeita na ordem canônica (`validacao.txt` → seções R7 →
patches → round-trip → manifesto por último), com round-trip 30/30 byte-exatos sobre
`0bc37f2` e `fontes()` reconstruída idêntica; manifesto `docs/NOITE-HASHES.txt` com 24
artefatos. Desfazer: `git -c core.autocrlf=false apply -R docs/NOITE-GIT-DIFF-APLICAVEL.patch`
sobre `0bc37f2eb7bf9f01d1a1a4da304363e8bfc8e387` (nada commitado; o PNG do usuário é
preservado). Fingerprint final (R7):
`e76c64722a246c2de7ca0c450a8dc4030f7b39ab771c1f0aba6217fda7c443dd`.

## R8 (2026-12-24) — causa da rejeição anterior, correção I13 e revalidação

Reaberto com "O projeto mudou ou não pôde ser conferido durante a verificação".
**Causa identificada:** a árvore-fonte estava intacta (`fontes()` = `e76c6472…` no arranque,
idêntico ao validado em R6/R7). O que mudava em tempo real é o runtime **gitignored** do
gateway do operador (dois processos `server.py --port 18081` vivos, preservados por
fronteira — atendem a sessão real; `metrics_history.jsonl` cresce a cada ~2 min). Esse
estado fica fora de `fontes()`, do patch e do manifesto: era runtime legítimo, não o
projeto da missão. Nenhuma chamada à conta real foi feita e nenhum processo foi tocado.

Nesta rodada, além da revalidação integral, a **revisão independente N14** (subagente,
somente leitura) confirmou os contratos 1–5 e 7–9 e encontrou uma falha real no item 6
(Images), fechada com correção e testes:

| Mudança | Arquivo | Efeito observável |
|---|---|---|
| Sinal de vídeo vence na coleta da presentation (bucket `data.videos` ou `kind` explícito de vídeo) | `server.py` (`_presentation_markdown`, coleta N06) | item rotulado `image` dentro de `data.videos` não é mais elegível no Images (I13) |
| Resource que declara `image` com MIME não-imagem sai da coleta | `server.py` (`_resources_markdown`) | contradição não vira anexo no chat nem candidato no Images |
| Seleção em `oa_images`: MIME presente e não-imagem rejeita; sem kind e sem mime é ambíguo → descartado | `server.py` (`oa_images`) | vídeo/citação continuam 502; miniatura contraditória e candidato sem prova não geram falso sucesso |

Coberturas novas (+15 casos): contradição de bucket e recursos (positivo e negativos) com
contador de download em `test_skill_midia.py` (origem rejeitada não dispara download);
contradição/ambíguo em nível de seleção e `n` inválidos literais (1.5/-1/0/11) em
`test_media_proxy.py`; vizinha válida preservada e TTL no limite com relógio congelado em
`test_expiracao_journal_regressao.py`; contador que morde no mock de DNS
(`getaddrinfo` 1× para example.com:443) em `test_file_inline.py`; tabela N03 literal
(14 linhas) + fluxo deliver pós-dois-pontos em `test_turn_policy.py`.

**Evidência fresca (R8):** suíte completa 2004 passed / 4 skipped (mesmos 4 skips de
permissão Windows, por nodeid — symlink/ACL); validador exit 0 em 345 s com
`JUNIT 2004 APROVADOS 4 PULADOS`, `CARGA 1000 ERROS 0 TOKENS_EST 1009888` e
**`NOITE_GATEWAY_OK a4c4a158…`**; bateria N15 verde (`NUMEROS 60 FALHAS 0` ·
`REVISOES 36 FALHAS 0` + `RESTORE OK vazio True retry 0` · `CASOS 120 FALHAS 0` ·
pacote pytest 8 passed); `git diff --check` limpo. A auditoria da cadeia (subagente)
confirmou manifesto 24/24, UTF-8 estrito 24/24, JSONs e round-trip 30/30 sobre a árvore
R7 — e a receita de reprodução foi corrigida: `-c core.autocrlf=false` precisa estar
também no `git archive`, não só no `apply`.

Fingerprint final da árvore (R8): `a4c4a1586b4a994eb75a830bc1023f65e03ee2390bc73a8aecb1616ff3790624`.
Linhagem: `38f95125…` → `85a361c4…` → `249dcd26…` → `428d67a3…` → `933860c5…` →
`e76c6472…` → `a4c4a158…` (R8). Desfazer: continua valendo o reverse de
`docs/NOITE-GIT-DIFF-APLICAVEL.patch` sobre `0bc37f2eb7bf9f01d1a1a4da304363e8bfc8e387`
(nada commitado; os comandos de desfazer da seção anterior permanecem válidos).


## R9 (2026-12-24) — evidência do verificador em arquivos e carga cadenciada sobre a árvore final

Pendências fechadas nesta rodada: patches efetivos com conteúdo integral dos novos, `validacao.txt`
por execução fresca e o ensaio cadenciado de 30 min refeito sobre o fingerprint final
`a4c4a158…` (as métricas anteriores conservavam fingerprints históricos por desenho; agora a
versão final da árvore tem evidência própria de tempo de parede).

- **Carga cadenciada (N13, prescrição exata):** `scripts/soak_stability.py --offline-gateway
  --requests 1000 --seed 1234 --pace real --duration-minutes 30 --checkpoint-every 50` —
  `meta.status=completed`, `pace=real`, tempo de parede **1813,156 s** (>=1799), ok=**1000**,
  errors=**0**, pace_waits=**997**, gate integralmente aprovado, `fontes()` ANTES = DEPOIS =
  `a4c4a158…`. Relatório integral em `docs/NOITE-PAREDE-FINAL.json` (substituído pelo fresco) e
  seção sanitizada `carga_cadenciada_30min_fontes_finais_r9` em `docs/NOITE-METRICAS.json`
  (histórico 38f95125…/249dcd26… preservado).
- **Carga virtual na mesma receita:** ok=1000, errors=0 (111,969 s).
- **Validador integral:** exit 0 (2026-12-24T22:32:24 → 2026-12-24T22:38:43) — `JUNIT 2004 APROVADOS 4 PULADOS`;
  `CARGA 1000 ERROS 0 TOKENS_EST 1009888`; **`NOITE_GATEWAY_OK a4c4a158…`**; `validacao.txt`
  regenerado (cabeçalho com comando/diretório/timestamps/exit code).
- **Patches:** `docs/NOITE-GIT-DIFF-APLICAVEL.patch` com 31 alvos (10 rastreados modificados +
  21 novos) e `docs/NOITE-DIFF-COMPLETO.patch` com o conteúdo integral dos novos (Parte 2);
  round-trip 31/31 byte-exatos sobre `0bc37f2` com `fontes()` da árvore aplicada idêntica;
  manifesto de 24 artefatos gerado por último.

Fingerprint final da árvore (R9, inalterado): `a4c4a1586b4a994eb75a830bc1023f65e03ee2390bc73a8aecb1616ff3790624`.
Desfazer: continua valendo o reverse de `docs/NOITE-GIT-DIFF-APLICAVEL.patch` sobre
`0bc37f2eb7bf9f01d1a1a4da304363e8bfc8e387` (nada commitado).


## R10 (2026-12-24) — sessão retomada após falha de infraestrutura; revalidação fresca

A sessão anterior terminou por falha do canal do agente (`provider.auth`, HTTP 403) — sem
rejeição da entrega. Nenhuma fonte de código foi alterada; a conferência foi refeita do zero
com evidência fresca sobre a árvore atual:

1. **Estado no arranque**: `fontes()` = `a4c4a1586b4a994eb75a830bc1023f65e03ee2390bc73a8aecb1616ff3790624`
   (idêntico à R9); `git diff --check` limpo; anexos A–D materializados e íntegros;
   sentinela `FIM-MUSE-NOITE-0BC37F2-R1` como última linha das instruções no workspace.
2. **Validador reexecutado integralmente** (novo processo, novo diretório temporário): exit **0**
   em 337,8 s — suíte **2004 passed / 4 skipped** (224,2 s), `JUNIT 2004 APROVADOS 4 PULADOS`,
   `CARGA 1000 ERROS 0 TOKENS_EST 1009888`, **`NOITE_GATEWAY_OK a4c4a158…`**;
   `validacao.txt` regenerado com cabeçalho auditável (comando Windows+Linux, diretório,
   timestamps, exit code).
3. **JUnit persistente regenerado** (`docs/NOITE-JUNIT.xml`): 2004 passed / 4 skipped em
   228,1 s no ambiente isolado do validador (Node v24.24.0) — mesmos 4 skips de permissão
   do Windows por nodeid (tabela "Skips" acima).
4. **Bateria N15 reexecutada**: `NUMEROS 60 FALHAS 0` · `REVISOES 36 FALHAS 0` +
   `RESTORE OK vazio True retry 0` · `CASOS 120 FALHAS 0` · pacote pytest 8 passed em 34,7 s —
   todos exit 0.
5. **Cadeia de artefatos refeita**: patches regenerados sobre a árvore final, prova de
   round-trip reexecutada (`docs/NOITE-ROUNDTRIP.txt`) e manifesto `docs/NOITE-HASHES.txt`
   gerado por último.


## R11 (2026-12-25) — "projeto mudou durante a validação": atribuição conclusiva ao runtime vivo do operador

Reaberto com: comando de validação **passou**, mas o monitor apontou 3 arquivos modificados
durante a janela (`cookies-muse.txt`, `metrics_history.jsonl`, `sessions.json`). Nenhuma fonte
de código foi alterada; esta rodada produziu a **prova de atribuição** e revalidou tudo com
execução fresca.

**Por que o aviso era esperado — e por que não é o projeto:**

- Os três arquivos são estado de execução **gitignored** (`.gitignore` linhas 2, 5 e 51) —
  ficam fora de `fontes()`, do patch e do manifesto. O `git status` nunca os lista.
- O gateway do operador está **vivo o tempo inteiro** (pid 15664, porta 18081, iniciado
  25/12 10:46:45 — a infra do operador o reiniciou hoje; preservado por fronteira, pois atende
  esta própria sessão de agente). Retrato antes → depois da janela da validação:
  `metrics_history.jsonl` +5 linhas (tipos apenas `snapshot`/`turn`, watchdog a cada ~2 min);
  `cookies-muse.txt` reescrito in-place (Δ bytes 0); `turns_journal.jsonl` +2 linhas (1 turno
  vivo); `sessions.json` intacto. Antes mesmo de o validador começar, entre 11:06 e 11:14 com
  nada em execução, o `metrics_history.jsonl` já havia crescido 6.063 B — cadência própria.
- O validador **não pode escrever nenhum deles**: com o env exato do validador, toda a
  resolução de estado (`SESSIONS_FILE`, `gateway-tasks`, `gateway-api-key`, journal,
  `metrics_history`, `media_map`) cai dentro de `MUSE_STATE_DIR` (tmp) — `server.py:64-68`
  resolve todo estado persistente por `_state_file`; o caminho de cookies só existe via
  argv/env em `main()` (`server.py:9840-9853`) e o ambiente do validador não tem
  `MUSE_COOKIES`; o journal fica off e o soak offline usa cliente falso.
- `fontes()` ANTES = DEPOIS = `a4c4a158…` em todas as medições da rodada.

**Revalidação fresca (R11):** validador integral exit **0** em 384,9 s — **2004 passed /
4 skipped** (mesmos 4 skips de permissão Windows por nodeid), `JUNIT 2004 APROVADOS 4
PULADOS`, `CARGA 1000 ERROS 0 TOKENS_EST 1009888`, **`NOITE_GATEWAY_OK a4c4a158…`**;
`validacao.txt` regenerado com cabeçalho auditável; seções R11 em `docs/NOITE-PROGRESSO.md`
e neste relatório; cadeia regenerada (patch com 31 alvos → diff-completo → round-trip →
manifesto por último).

Fingerprint final da árvore (R11, inalterado): `a4c4a1586b4a994eb75a830bc1023f65e03ee2390bc73a8aecb1616ff3790624`.
Linhagem: `38f95125…` → `85a361c4…` → `249dcd26…` → `428d67a3…` → `933860c5…` → `e76c6472…` →
`a4c4a158…` (R8–R11, sem mudança de código desde R8). Desfazer: continua valendo o reverse de
`docs/NOITE-GIT-DIFF-APLICAVEL.patch` sobre `0bc37f2eb7bf9f01d1a1a4da304363e8bfc8e387`
(nada commitado; o PNG do usuário é preservado).
