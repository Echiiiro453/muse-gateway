# Pendências de correção e validação

> **Revisão após `5dfed77` — 22/12/2026:** as rodadas abaixo são histórico.
> “P1–P7 concluídos” não significa que todos os critérios do plano posterior
> tenham sido atendidos. O descarte de `sid=None` também perdia evidência
> atual na abertura; a ausência do LRU era silenciosa; o contador de itens
> omitidos era cumulativo; restore ainda precisava conter caminhos e
> garantir recusa/limpeza em erros SQLite. Acompanhar testes, correções e
> limites em [VALIDACAO-5dfed77.md](VALIDACAO-5dfed77.md).
> Não interpretar “E2E real” dos testes ASGI como conta Muse real.

**Referência:** `35facba` — commit 74, 17/12/2026.

Conferido no código atual e cruzado com auditoria somente leitura do muse.

Este documento consolida o que ainda falta depois do FILE-INLINE-77 e
CONTINUE-TURN-78/PROBE-78. As prioridades abaixo são uma ordem de trabalho,
não uma classificação de vulnerabilidades. Itens identificados por leitura
estática precisam de reprodução em teste antes de alterar o comportamento.

## 1. Base já concluída

Os resultados abaixo são os registrados no fechamento do commit 74;
não representam uma nova execução feita para escrever este documento.

| Verificação | Resultado |
|---|---|
| Suíte Python 3.12 | **497 passed, 1 skipped** |
| Suíte Python 3.11 | **482 passed, 16 skipped** |
| CI Run 74 | **Success** |
| Deploy e `/healthz` autenticado | **HTTP 200** |
| PDF pela API do gateway | **HTTP 200 e marcador recuperado** |
| Anexo inválido pela API | **HTTP 200 e resposta não vazia**; ver lacuna E2E abaixo |
| `POST /fs/upload` autenticado | **404**, conforme contrato atual |
| `/metrics` | **HTTP 200** |
| Revisão final muse | **Aprovada, sem bloqueadores** |
| Revisão final gemini | **Não realizada: AGX auth 1061** |

Evidência: [CI Run 74](https://github.com/Echiiiro453/muse-gateway/actions/runs/50099631504),
READMEs e testes versionados no commit de referência.

### Probe real do backend

| Cenário | Resultado | O que comprova |
|---|---|---|
| TXT inline | `ACCEPTED_INGESTED` | Marcador recuperado do arquivo |
| PDF válido de uma página | `ACCEPTED_INGESTED` | Marcador recuperado do arquivo |
| ZIP direto pelo client de diagnóstico | `ACCEPTED_INGESTED` | Leitura pelo backend; **ZIP continua fora da allowlist do gateway** |
| Base64 malformado | `REJECTED_HTTP`, status 500 | Rejeição esperada do cenário `malformed` (controle negativo): 5xx ali é classificado `REJECTED_HTTP`, não `INCONCLUSIVE_HTTP`, e não aborta os cenários seguintes; não comprova a causa exata nem validação completa do backend |
| PNG 1×1 | `ACCEPTED_IGNORED` | Turno concluído; imagem sem marcador não comprova interpretação visual |
| `file_ref` | `NOT_TESTED` | Não existe fluxo de upload implementado para produzir referência válida |

Artefatos locais da execução:

- `%LOCALAPPDATA%\Temp\opencode\probe74-results-20261217.json` — registros JSONL.
- Smoke E2E versionado em `scripts/e2e_smoke.py` (o `e2e74.py` local foi a origem).

## 2. P1 — correções e regressões prioritárias

### COOKIE-01 — validar cookies antes de gravar

- [x] Introduzir validação compartilhada de nome, valor e tipo antes de
  qualquer alteração em disco ou atualização do estado usado pelo keepalive.
  (`_motivo_cookie_invalido` / `_filtrar_cookies_validos`, com `_nome_seguro`
  protegendo o log de `repr` hostil)
- [x] Rejeitar separadores de linha/campo e controles incompatíveis com
  Netscape/HTTP, preservando valores válidos, inclusive vazios quando permitidos.
- [x] Cobrir cookies existentes e cookies novos, garantindo arquivo
  byte-idêntico em caso de entrada inválida.
- [x] Aplicar a validação também ao jar HTTP real: Set-Cookie inválido/expirado
  mergeado pelo `requests` durante o GET é purgado de todas as variantes
  domínio/path (`_purgar_do_jar`, expiração detectada no header cru via
  `_parse_set_cookies`).

**Base:** `muse/client.py`, `write_cookies_atomic` e `renew_session_cookies`.
Hoje o writer interpola valores sem validar; `\n` pode introduzir linha e
`\t` pode quebrar os sete campos. É um problema pré-existente, não introduzido
pelo commit 74. O parser HTTP do backend limita os gatilhos normais:
não tratar a hipótese como exploração remota já demonstrada.

**Testes:** estender `tests/test_keepalive.py` com `\r`, `\n`, `\t`, NUL,
nome inválido, tipos não string e preservação do arquivo após rejeição.

### COOKIE-02 — proteger a escrita temporária e a substituição

- [x] Criar temporário exclusivo no mesmo diretório, sem seguir arquivo
  previamente criado no caminho. (`path.pid.thread.uuid.tmp` + `O_CREAT|O_EXCL`)
- [x] Definir/preservar permissões restritas no POSIX (`0o600` no `os.open`).
- [x] Verificar o comportamento de ACL no Windows e estabelecer contrato explícito.
  (Windows herda a ACL do diretório — documentado na seção LIMITACOES)
- [x] Manter `fsync`, substituição atômica e limpeza em falha (cleanup em
  `finally` só do tmp criado por esta chamada).
- [x] Reproduzir atualização concorrente antes de escolher lock ou outro
  mecanismo contra perda de updates.
  **Feito:** lock de threads por arquivo (`_cookie_file_lock`, chave =
  caminho real normalizado) serializa o ciclo leitura–merge–escrita de
  `write_cookies_atomic` entre instâncias do mesmo processo e cobre a
  leitura de `load_cookies`; `renew_session_cookies` serializa por
  instância (`_renew_lock`, ordem instância → arquivo) sem segurar o
  lock do arquivo durante o GET, e não sincroniza mais o mtime após
  gravar (hot-reload seguinte enxerga update concorrente). Testes
  determinísticos `test_write_concorrente_dois_updates_sem_perda`
  (barreira no `os.replace` força o overlap) e
  `test_renew_e_write_concorrentes_preservam_ambos` (Event no GET).
  Cross-process segue last-writer-wins — ver LIMITACOES.

**Base:** `muse/client.py::write_cookies_atomic`: usa `open(tmp, "w")`
e `os.replace`; atomicidade da substituição não garante permissões nem
serialização do ciclo leitura–merge–escrita.

**Aceite:** modo/ACL conforme contrato, arquivo original intacto em falha,
temporário removido e teste determinístico de duas atualizações concorrentes.
O caso concorrente é investigação preventiva; perda em produção não foi medida.

### COOKIE-03 — domínio, duplicatas e formato Netscape

- [x] Definir escopo por domínio/path/origem para carga e rotação.
  (`_dominio_corresponde` com domain-match RFC 6265; campo vazio = host-only;
  IP só igualdade exata; `_dominio_seguro` rejeita injeção de campo)
- [x] Reproduzir nomes iguais em domínios distintos e impedir que a rotação
  de uma origem sobrescreva linhas de outra.
- [x] Corrigir/travar o tratamento de `#HttpOnly_`: o loader atual pula
  todas as linhas iniciadas em `#`, enquanto o writer reconhece esse prefixo.
  (parseado no load e preservado na regravação, idempotente)

**Base:** `muse/client.py::load_cookies` retorna um dicionário apenas por nome;
`write_cookies_atomic` também seleciona linhas apenas pelo nome.

**Testes:** nomes iguais em `muse.ai` e outro domínio, paths diferentes,
export com `#HttpOnly_`, comentários normais e domínio com sufixo enganoso.
Escolher uma política explícita para ambiguidades antes da implementação.

### COOKIE-04 — remover do jar os cookies removidos do arquivo

- [x] Reproduzir hot-reload em que o arquivo novo omite um cookie antigo.
- [x] Sincronizar o jar HTTP com a fonte em disco sem manter entradas removidas.
  (`_ensure_http` troca a referência do jar de uma vez com `_jar_canonico`
  (domínio/path reais, sem variante `''`); `renew_session_cookies` sincroniza
  remoção — inclusive valor vazio e rotacionado sumido — no arquivo)

**Base:** `muse/client.py::_ensure_http` troca `self._cookies`, mas usa
`self._http.cookies.update(...)`, que não remove chaves antigas.

**Aceite:** após mudança de mtime, uma requisição não envia o cookie removido;
cookies válidos remanescentes continuam disponíveis.

### RETRY-01 — queda de transporte após emissão parcial

- [x] Adicionar teste com texto já emitido seguido de reset `disconnected`.
- [x] Medir número de POSTs, duplicação de texto e possível repetição do turno.
- [x] Definir política para esse estado: recuperar o turno ou encerrar como
  resultado incompleto, evitando reenvio cego após efeitos observáveis.
  **Implementado:** turno que já emitiu saída nunca é reenviado — no ramo
  reset/disconnected, `if emitted: outcome = "done"; break` (fecha com o
  parcial, sem `_cancel_chat`, mesmo rationale do media tail). Sem emissão,
  reconecta e reenvia como antes.
- [x] Cobrir também falha antes de qualquer emissão.

**Feito (RETRY-01):** guard em `muse/client.py::chat` + docstring do
`_retries` atualizado; testes `test_chat_reset_disconnected_apos_texto_nao_reenvia_turno`,
`test_chat_reset_disconnected_sem_emissao_reenvia_turno` e
`test_chat_reset_disconnected_apos_texto_com_retries_zero_nao_reenvia` em
`tests/test_pool_prewarm.py`.

**Base:** `muse/client.py::chat`, ramo de reset/reconexão.
`_retries=0` bloqueia retry de rejeição HTTP, **não** todos os retries de
transporte. O probe já documenta isso e tem deadline total externo.

**Cobertura atual:** `tests/test_pool_prewarm.py` já testa ausência de reenvio
durante grace de invoke e media tail; falta travar o caso de texto parcial
comum. `tests/test_probe_attachment_acceptance.py` já comprova envio HTTP
único com `_retries=0`.

### CI-01 — garantir execução dos contratos SDK

- [x] Criar job ou ambiente de teste que instale OpenAI SDK, Anthropic SDK
  e transporte HTTP compatível, com versões definidas.
- [x] Garantir que os contratos SDK não sejam silenciosamente pulados nesse job.
- [x] Publicar motivos de skips com `pytest -ra`/`-rs`.

**Feito (CI-01):** job `sdk-contract` no `.github/workflows/ci.yml`
(ubuntu + py3.13, instala `openai anthropic`, roda `tests/test_sdk_contract.py`
com `-ra`); job principal `test` também usa `-ra` pra expor skips.

**Base:** `.github/workflows/ci.yml` instala `requirements.txt` e `pytest`.
Os SDKs não constam desse arquivo; `tests/test_sdk_contract.py` usa
`importorskip`. CI verde sozinho não garante execução dos contratos SDK.

**Aceite:** logs comprovam os testes de round trip rodando em ao menos um
ambiente dedicado. Manter skips de plataforma justificados, como symlink
sem permissão no Windows.

## 3. P2 — ampliar testes e evidência

### TEST-01 — round trip com anexos nos três protocolos

- [x] OpenAI Chat Completions: anexo → tool call → resultado textual →
  continuação na mesma sessão, sem novo `chat` e sem segunda resolução de anexos.
  (`test_openai_attachment_then_tool_result_continues_clean`)
- [x] Responses: equivalente com `function_call_output`, incluindo
  `previous_response_id` e histórico completo.
  (`test_openai_responses_tool_call_round_trip`)
- [x] Após a continuação, nova fala textual não reenvia anexo antigo.
  (`test_openai_text_turn_after_continuation_skips_old_attachment`)
- [x] Nova fala com anexo após tool result abre rodada nova e entrega o anexo.
  (`test_openai_new_attachment_after_tool_result_opens_new_round`)

**Base:** o round trip com anexo já existe para Anthropic em
`tests/test_sdk_contract.py::test_anthropic_attachment_then_tool_result_continues_clean`.
Há testes de bridge/seleção e de Responses; a pendência é o cenário integrado
específico, não ausência total de cobertura desses protocolos.

### TEST-02 — tornar o E2E de rejeição de anexo conclusivo

- [x] Versionar um smoke E2E opt-in reutilizável.
  (`scripts/e2e_smoke.py`: opt-in via `MUSE_E2E_SMOKE=1`/`--run`, base/key por
  env, JSON linha a linha, erros ASCII; default sai 0 sem rede)
- [x] Demonstrar que bytes inválidos não chegam aos `items` enviados ao backend,
  usando instrumentação controlada ou integração com client fake.
  (`tests/test_e2e_smoke.py`: app real via ASGI + resolver instrumentado —
  anexo malformed barrado por magic bytes, `items` vazio)
- [x] Conferir placeholder/status de indisponibilidade e preservação do texto
  do usuário, sem depender da frase escolhida pelo modelo.
  (assert estrutural: `[file unavailable: invalid.pdf]` no prompt, texto do
  usuário preservado)

**Limite da evidência atual:** o E2E real do arquivo inválido verificou
HTTP 200 e resposta não vazia. Isso comprova continuidade do request,
não comprova sozinho que o backend deixou de receber o arquivo.
Validação por magic bytes já possui testes locais em `tests/test_file_inline.py`.

### TEST-03 — leitura real dos demais formatos

- [x] Fixtures válidas de DOCX/XLSX/PPTX com marcador somente no conteúdo.
  (OOXML mínimo só stdlib em `build_item`; marcador em document.xml /
  sharedStrings / slide1.xml; validadas em `tests/test_format_fixtures.py`)
- [x] Amostras MD/CSV/JSON e demais formatos relevantes da allowlist.
  (allowlist real lida de `muse/bridge.py`; svg/zip fora — contraste testado)
- [x] Imagem com conteúdo visual verificável, além do controle PNG 1×1.
  (`png2`: PNG RGB 666×66 com marcador desenhado em pixels — fonte 5×7,
  sem chunk de texto; leitura só pela visão do modelo)
- [x] Repetir casos inconclusivos com marcadores novos e registrar amostra,
  formato e resultado; sem inferir suporte universal a partir de um arquivo.
  **Sondagem real (18/12/2026, cookies da conta):** docx/xlsx/pptx/md/csv/json
  = ACCEPTED_INGESTED com marker_found (backend lê o conteúdo); png2 =
  ACCEPTED_INGESTED com marker_found — **leitura visual provada** (marcador
  existia só como pixels); txt/pdf seguem ingeridos; zip direto ao backend =
  ACCEPTED_INGESTED (bloqueio de zip é do gateway, não do backend —allowlist
  mantida); malformed = REJECTED_HTTP 500 (esperado, não aborta os demais);
  zero casos inconclusivos. Resultados completos em
  `%LOCALAPPDATA%\Temp\opencode\probe77-results-20261218.json` (não commitado).

**Aceite:** matriz separando validação local, aceitação do request e leitura
comprovada. Não ampliar a allowlist só porque um formato passou direto no backend.

### TEST-04 — ampliar regressões do probe

- [x] Queda depois de texto parcial: preservar `marker_found`, mas não
  classificar turno incompleto como sucesso.
  (novo status `INCONCLUSIVE_PARTIAL`; fechamento limpo sem `message_done`)
- [x] `--json-out` apontando para hardlink/symlink do cookie: nenhum byte alterado.
  (hardlink via `os.link` executado; symlink skip sem privilégio; proteção já
  existia por realpath/samefile + abertura exclusiva — testes travam a regressão)
- [x] Argumentos `NaN`, infinito, zero, negativos e repetição fora do intervalo.
  (`_erro_de_args` valida também `main_async`, retorno 2, erro ASCII)
- [x] Falha no fechamento do client: saída sem traceback, tokens ou texto bruto.
  (close/json-out no `finally` com catch; só o tipo da exceção no stderr)
- [x] Erros HTTP transitórios, como 429/5xx: manter separado o status observado
  da conclusão sobre suporte ao formato.
  (novo status `INCONCLUSIVE_HTTP`; 400 segue `REJECTED_HTTP`; `http_status`
  é campo próprio do registro)
- [x] Semântica de parada/exit dos `INCONCLUSIVE_*` travada em teste:
  `INCONCLUSIVE_HTTP`/`INCONCLUSIVE_PARTIAL` (sinal sistêmico) abortam os
  cenários seguintes com exit 2; `INCONCLUSIVE_TOOL`/`INCONCLUSIVE` puros
  (cenário isolado, sessão nova, turno encerrado) deixam os seguintes
  rodarem, mas a rodada sai 2 — antes saía 0, como se conclusiva fosse.
  (`test_inconclusive_partial_aborta_cenarios_seguintes`,
  `test_inconclusive_isolado_continua_mas_exit_2`; HTTP já coberto por
  `test_500_fora_do_malformed_inconclusivo_e_aborta`.) Contrato externo
  (status + exit 0 conclusivo / 2 inconclusivo-erro, incl. a quebra
  429/5xx exit 0 → exit 2 + parada) documentado nos READMEs EN/PT-BR.

**Já coberto:** malformed enviado de verdade, erro/setup/auth/timeout,
precedência de erros, PDF/xref, output sem segredo, arquivo existente preservado,
`file_ref` offline e `_retries=0` com client real mockado.

**Feito:** `INCONCLUSIVE_PARTIAL` já está implementado (queda após emissão
sem `message_done`, com `marker_found` preservado e sem promover o turno a
sucesso). **Melhoria opcional restante:** registrar tentativas/reconexões e
emissão anterior à falha.

## 4. Dependências e funcionalidades ainda não implementadas

### UPLOAD-01 - investigar upload e `file_ref` — CONTRATO CAPTURADO (2026-12-18)

Captura no cliente web muse.ai logado (hooks de fetch/XHR/WebSocket na aba do
browser, arquivos sintéticos com marcador; envios: PDF 604 B x3 e PDF 7.8 MB x2):

- [x] Contrato real obtido: **não existe endpoint HTTP de upload no cliente
  web**. Nenhum POST multipart/presign/chunk observado (fetch/XHR
  instrumentados, resource timing limpo, sem forms/iframes/service worker).
- [x] Canal real identificado: `wss://hatch.metaaivm.com/v1/noise?vm_id=...&auth_token=...`
  — WebSocket Noise-criptografado (mesma família Noise XX + protobuf já
  implementada no gateway) com uma VM "hatch" por conversa;
  `POST /api/hatch/vm/wake` acorda a VM antes do envio
  (`{"status":"wake_requested"}`), e o envio espera o boot dela.
- [x] Arquivo pequeno (604 B): vai **INLINE na mensagem Noise** (frame
  ~3.7 KB contra baseline ~185-450 B). Equivale ao `file_data` inline que o
  gateway já implementa (TEST-03: ACCEPTED_INGESTED com marcador).
- [x] Arquivo grande (7.8 MB): entregue e lido pelo backend (marcador
  recuperado), porém SEM tráfego observável no realm da página — transporte
  em realm não-observável (worker criado antes do arm ou WebTransport/QUIC).
  Chunking do caminho grande NÃO capturado; capturar exigiria instrumentar
  worker (retorno decrescente, registrado aqui como limite da captura).
- [x] Decisão: **não implementar client de upload** — não há API separada
  para implementar. A referência de arquivo no muse é o próprio fluxo
  inline na sessão Noise; o `file_data` inline do gateway já cobre o
  caminho real do cliente web.
- [x] `/fs/upload` público continua NÃO existindo por decisão (seria
  wrapper de conveniência sobre inline chunking; abrir somente se houver
  demanda real). `file_ref` de terceiros segue não resolvido — sem
  namespace externo descoberto; docstring do server já reflete.

Nota de método: substituir o CONSTRUTOR `WebSocket` por wrapper quebrava o
fluxo de envio do app (mensagens ficavam presas em "enviando"); captura
passiva de `WebSocket.prototype.send` é segura e foi a que funcionou.

### COOKIE-JSON — eventual retomada do PR #4

O PR #4 foi fechado **sem merge**. Suporte a JSON de browser não está instalado.
Se a funcionalidade voltar ao escopo:

- [ ] Validar leitura e escrita com as mesmas regras.
- [ ] Resolver domínio/path/nomes duplicados e preservar metadados adequados.
- [ ] Cobrir export malformado, formato wrapped/unwrapped, BOM e extensões.
- [ ] Ajustar ignores para nomes/extensões aceitos.
- [ ] Aplicar COOKIE-01/02/03 antes de expandir o writer.
- [ ] Executar CI e revisão independente da nova versão.

Os bugs exclusivos do código daquele PR não devem ser apresentados como bugs
do `main`. Os itens COOKIE-01 a COOKIE-04 acima foram conferidos no código atual.

### REVIEW-01 — revisão gemini (fechado)

- [x] Revisão gemini executada sobre `35facba..278709a`:
  **sem bloqueadores**, só menores.
- [x] Menores 1–3 corrigidos em `muse/client.py` com regressões em
  `tests/test_keepalive.py`: `Domain=`/`Path=` do Set-Cookie
  validados no `_parse_set_cookies` (terceiro ignorado; expiração
  com `Path != /` não remove o canônico), nome de cookie exige
  ASCII em `_motivo_cookie_invalido` e o fallback de
  `_set_cookie_headers` divide Set-Cookie unidos por `, `.
- [x] Menores 4–5 registrados em LIMITACOES abaixo (comentário
  "sem DNS" do `e2e_smoke` e concorrência do client de keepalive),
  deliberadamente sem mudança de código neste ciclo.

### LIMITACOES — trade-offs aceitos (commit 75 + REVIEW-01; não são bugs novos)

Registradas pelo review muse do conjunto RETRY-01 + COOKIE-01..04 e
pelos menores 4–5 do review gemini (REVIEW-01). Deliberadamente NÃO
corrigidas neste ciclo; revisitar apenas se algum gatilho real
aparecer em produção:

- **Reenvio sem emissão duplica turno no backend.** Reset/ConnectionClosed
  no `_send` sem emissão reenvia o POST; o backend pode já ter recebido
  frames parciais, então `emitted` não é predicado de exactly-once.
  At-least-once é inerente a reconnect de transporte; o guard RETRY-01
  protege apenas o que já foi observado pelo consumidor.
- **Parcial fechado como `done` vira conclusão silenciosa.** Consumidor
  não pendura (o gateway sintetiza finish/`[DONE]`), mas truncamento é
  tratado como resposta completa e a geração órfã pode continuar no
  backend por um tempo. Mesmo trade-off já aceito em grace/media tail.
- **`write_cookies_atomic` tem lock de threads, não cross-process.**
  Dentro do processo, o lock por arquivo (`_cookie_file_lock`) serializa
  leitura–merge–escrita e nenhum update se perde (COOKIE-02, com teste
  determinístico). Entre processos — ou alias por hardlink, cujo caminho
  real difere — dois escritores ainda fazem last-writer-wins e remoção
  pode ser ressuscitada por escritor com snapshot stale. O gateway roda
  single-process; risco real só se o operador editar o arquivo durante
  um renew ou um segundo processo escrever no mesmo cookie file.
- **Windows ignora `0o600`.** O `os.replace` troca a ACL do arquivo pela
  herdada do diretório; diretório com ACL frouxa pode alargar acesso ao
  segredo. Manter o diretório de cookies com ACL restrita.
- **Renew serializado por instância; jar compartilhado segue sem lock
  (REVIEW-01 menor 5, parcial).** `renew_session_cookies` roda sob
  `_renew_lock` da instância e o arquivo sob o lock por caminho, então
  renew×renew e renew×write concorrentes não perdem update. O que segue
  sem lock é compartilhar o MESMO client entre renew e `_api`/`_ensure_http`
  em threads concorrentes: o swap de jar do hot-reload pode intercalar
  com a purga do renew. Sem impacto hoje: o client de keepalive é
  dedicado (`server.py:209`, renew a cada 600s, um por vez via
  `to_thread`). Revisitar se esse client passar a ser compartilhado.
- **Comentário "sem DNS" impreciso no `e2e_smoke` (REVIEW-01 menor 4).**
  `_is_loopback_base` aceita `localhost`, que resolve via hosts/DNS —
  o comentário em `scripts/e2e_smoke.py` ("só loopback literal (sem
  DNS)") não cobre esse caso. Risco teórico e local (hosts adulterado
  apontando `localhost` para fora do loopback; redirect já é
  bloqueado). Não corrigido neste ciclo: mudança só de comentário não
  justifica tocar o arquivo; corrigir o comentário (e avaliar remover
  `localhost`) na próxima mexida nele.
- **Estimativa de tokens sem margem medida contra o backend.** O usage
  reportado é heurística `ceil(chars/4)` (`server.estimate_tokens` e o
  fallback em `muse/responses_bridge.py`); o backend não reporta tokens
  reais, então não há margem de erro medida — nem sinal (sub/superestima)
  nem magnitude, e ela varia com idioma/código/JSON. Não tratar o usage
  como medição. Como medir quando houver dado real: se algum dia o
  backend expuser contagem (evento/usage no stream) ou houver tokenizer
  equivalente ao do modelo, coletar pares (texto, tokens reais) de
  prompts/respostas representativos, comparar com `ceil(chars/4)`
  (razão estimado/real: mediana e p95 por tipo de conteúdo) e só então
  calibrar o divisor ou registrar a margem. Sem esse dado, qualquer
  ajuste do divisor é chute.

## 5. Ordem sugerida e verificação

1. RETRY-01, começando pela reprodução de reset após emissão parcial.
2. COOKIE-01 a COOKIE-04 e CI-01, com regressões determinísticas.
3. TEST-01 a TEST-04.
4. UPLOAD-01 e COOKIE-JSON, se essas funcionalidades forem priorizadas.

Na raiz do repositório, usando o ambiente de teste adequado:

```powershell
python -m pytest tests/test_keepalive.py tests/test_pool_prewarm.py -q -ra
python -m pytest tests/test_file_inline.py tests/test_probe_attachment_acceptance.py tests/test_sdk_contract.py tests/test_responses_bridge.py -q -ra
python -m pytest tests/ -q -ra
```

Probe manual, fora da suíte offline:

```powershell
python scripts/probe_attachment_acceptance.py --only txt
python scripts/probe_attachment_acceptance.py --only pdf --json-out probe-pdf-novo.json
```

O probe cria sessões reais; o arquivo de saída precisa ser novo. Para cada
item fechado, registrar commit, teste de regressão, ambientes executados e
evidência observável. Atualizar os totais da suíte após mudanças.

### VISTORIA-01 - vistoria completa de bugs (2026-12-18, 4 revisores + fixes)

Revisores: gemini (server.py), GPT-6.3 (costuras server<->muse), muse (pacote
muse/), gemini-fast (periferia). 64 achados; 6 bloqueadores, todos
confirmados no disco antes do fix.

FIXADO (onda 1, suite 825+3 / 748+80):
- server.py (10): NameError _HTTP_SESSION no shutdown; 500 em header
  nao-ASCII (compare_digest em bytes); tool_choice.allowed_tools mode na
  raiz; stream_options nao-dict 400; indice tool_use continuo no
  _anth_stream; bool/int em const/enum; anthropic nao-stream vazio 502;
  REQUIRED_FAIL_WARNING anexado ao full; consumption ignora turno vazio.
- muse/client.py (9): lock de _send (ordem de nonce = ordem de envio,
  evita conexao zumbi por AEAD fora de ordem); connect/close race;
  POST nao reenvia em reset (side effect duplicado); waiter com teto 512;
  cookie expirado fora do jar; sufixo publico/empty domain nao casa;
  _api sem retry em 4xx (Retry-After respeitado); fsync do diretorio +
  split sem splitlines; guarda _active_start no _cancel_chat.
- muse/modulos (10): caps de zip/anexos (MUSE_ATTACH_TOTAL_MAX 30MB);
  TOOLCALL_RE ancorado + RecursionError; fila de invokes com teto
  (MUSE_INVOKE_QUEUE_MAX); responses_bridge type-lista guard +
  has_history sem duplicar; response_store quarentena/recria; metrics
  watchdog env guard; _TYPE_MAP number!=integer; required string;
  flatten trunca system + developer->system; SSRF de IP privado
  bloqueado (MUSE_ALLOW_PRIVATE_MEDIA=1 opt-in).
- periferia (11): docs drift (MUSE_IDLE_CLOSE 900s, usage estimado,
  /debug/tasks gate, 9 env vars na tabela); scripts (key via MUSE_API_KEY/
  MUSE_STATE_DIR, encodings, .vbs em ASCII); CI matrix 3.12, retry docker
  restrito, cleanup if:always; compose healthcheck HTTP real.

FIXADO (onda 2, bloqueadores cross-layer):
- GPT-1 cancel cruzado: chat_events so agenda _cancel_chat se saw_event
  (0 eventos = geracao nem comecou; cancel mataria turno do OUTRO request
  na mesma conversa); guard _active_start no client como segunda barreira.
- GPT-2 truncagem: chat() emite delta.stream_truncated no RETRY-01
  (reset apos emitir); chat_events propaga kind truncated;
  finish_reason/stop_reason mapeiam para length/max_tokens (valor legal
  mais proximo — parcial nao e mais indistinguivel de conclusao limpa).

PENDENTE (aceito, com motivo):
- x-request-id nas respostas; shape de erro deny do /v1/messages (GPT-7):
  melhorias de contrato, sem bug funcional.
- stop/stop_sequences: backend nao expoe (limitacao, nao do gateway).
- noise/proto/transport frames malformados (muse 14/15): caller atual e
  sequencial; so alcancavel por bug interno futuro.
- cookies path/secure matching completo: jar canonico flat (limitacao
  mantida e documentada no client).
- TOCTOU symlink em resolve_path (presence 22): exige escritor local
  concorrente, fora do modelo read-only atual.
- heartbeat reconectar como side effect (client 24): comportamental,
  observar em producao antes de mudar.
- CAS ABA de cookies (voltar ao mesmo valor): cenario irreal hoje.
- pyproject.toml: decisao de empacotamento adiada (requirements.txt ok).
- testes para scripts/ (monitor/bench/watchdog/soak): nice-to-have.

Provas: tests/test_vistoria_{server,client,muse,wave2}.py; suite 3.12:
825+3 (pre-onda-2), 3.11: 748+80. Todos os fixes disk-verified.

### ROUBO-MUSE2API (2026-12-18) - features roubadas do muse2api

Credito: czg86389-hub/muse2api (MIT) e JohnWangggg/magpie-muse-web (MIT).
Protocolo capturado dos fontes deles (engine.py store.py) e reimplementado
nativamente no client (sem browser/CDP).

- One-Tap silencioso (renew_one_tap, muse/client.py): /api/auth/native/
  {restart,saved-accounts,one-tap-login} reemite hatch_sess (+30d),
  __Host-hatch_one_tap (+90d) e device (+30d) sem relogin. Proativo
  quando hatch_sess/device <15d ou one_tap <30d (needs_one_tap_renewal),
  e reativo em 401 do /api/session com retry unico. Gate:
  MUSE_ONETAP_RENEW=0. So falha de auth definitiva
  (unavailable/2FA/reactivation) poda o cookie one_tap (evita loop);
  erro HTTP/sem candidato/sem hatch_sess nao poda (pode ser
  transitorio, tenta no proximo keepalive). DORMENTE hoje: nosso jar nao tem
  __Host-hatch_one_tap (so ativa apos export que o inclua).
- Expiry por cookie (write_cookies_atomic expiries=): campo Netscape 5
  agora e atualizado com Max-Age/Expires do Set-Cookie (antes o campo
  velho ficava obsoleto e o load descartava cookie vivo). _parse_set_cookies
  retorna (pares, expirados, expiries). cookies_expiry() expoe o vencimento.
- Wake proativo: /api/session assigned com vm_state != RUNNING acorda a
  VM (vm/wake com retry_count 0 + connect_attempt_id) em vez de penalizar
  o proximo turno com 10-20s. Sem verify-GET extra (proximo keepalive
  re-verifica). last_session_info em self.
- /healthz: keepalive.onetap (ultimo resultado, do keepalive_client
  dedicado) e keepalive.session (vm_state + vm_id prefixo 8 chars).

NAO roubado (fora de alcance sem browser): quota/usage do muse.ai nao
tem REST - muse2api le via UI automation. Tool calling via prompt ja
temos equivalente (nudge/required).

### PREAMBLE-01 (2026-12-18) - drop do commentary (preambulo do muse)

Diagnostico (2 revisores independentes, probe ao vivo 0/4 chatter em chat
puro): o "preambulo" e a narracao do harness do muse ("Vou verificar...")
antes de tool/media. Chega como delta.text_append NORMAL porque o client
so classificava commentary no message_done (recipient no transcript), nao
nos chunks. Nao e system prompt nem texto injetado.

Fix (muse/client.py _CommentaryGate, gate MUSE_DROP_COMMENTARY default 1,
hold MUSE_COMMENTARY_HOLD_S default 2.5s):
- Buffer por segmento: chunks iniciais segurados ate uma borda decidir.
- Descarta: client.invoke (tool) e commentary done (transcript
  recipient=commentary) - inclui match contra stash.
- Flusha: done real, presentation, task completed, safety flush por
  tempo (nunca perde texto real), end_flush em toda saida do turno,
  flush antes do raise de stream morto (parcial > perdido).
- Stash: texto antes do 1o task.running pode ser resposta real de rodada
  mista - preservado; end_flush devolve se nada real sair depois.
  commentary_done com transcript casando apaga (era narracao); divergente
  preserva.
- Fallback de transcript no done usa already_emitted() (dedupe): texto
  real que so existe no transcript entra mesmo apos safety flush.
- server.py: result["saw_commentary"] + log (defesa em profundidade; o
  client ja dropa na origem).
- Contrato novo: rodada commentary-only entrega marker media.commentary
  sem texto; server decide continuacao/resgate por saw_commentary.
- 3 testes de test_pool_prewarm.py atualizados ao contrato novo (eles
  esperavam a narracao live - justamente o vazamento).
- tests/test_commentary.py: 14 regressoes (unitarios do gate + chat()).

### TURN_POLICY-01 (2026-12-18) - recuperacao de turnos por validade

Fonte: guia externo "muse-gateway-guia-de-recuperacao-de-turnos.md"
(secao 5 com politica de decisao testada). GPT confirmou C1-C7 no HEAD
906769a; os 4 casos (a)-(d) falhavam em teste de fluxo real.

Sintomas (encerramento prematuro):
(a) promessa repetida ("vou rodar os testes") encerrava a recuperacao
    na 1a tentativa - break em `completed and best.strip()` nos 2
    fluxos (continuacao :4605-4613, turno novo :5002-5018);
(b) promessa no FIM de texto longo (548 chars) escapava do gatilho
    `_deve_nudge` (250/400 chars + _PREAMBLE_RE em full[:120]);
(c) entrega curta VALIDA pos-tool pagava 2 nudges (falso-positivo);
(d) `best` por tamanho: parcial longa interrompida (494 chars)
    vencia entrega curta completa; risco de misturar status de uma
    tentativa com texto de outra.

Fix em 3 camadas:
- muse/turn_policy.py (NOVO, standalone stdlib): Attempt frozen
  dataclass (campos atomicos), decide() ordem fixa cancel ->
  verify_state -> forward -> wait -> blocked -> incomplete ->
  deliver -> recover (orcamento 2), pick_best() validade > tamanho,
  detect_promise() na ultima frase fora de fences/quotes (exclui
  pergunta, resultado, verbos cotidianos). claims_result opcional
  (falta_prova do guia).
- server.py: gatilho dos 2 fluxos via decide(); best via pick_best
  atomico; promessa com texto segue pra tentativa 2/2 (a); entrega
  curta valida encerra na 1a (c); orcamento esgotado com promessa
  pendente emite TURN_INCOMPLETE_NOTE (nota honesta, padrao
  REQUIRED_FAIL_WARNING) + result["incomplete"]={reason,
  recovery_attempts, pending_tool_calls, side_effect_unknown} -
  finish_reason das 3 APIs inalterado (nada de length/max_tokens
  inventado); nota NAO sai para interrupted/truncated (decide(best,0)
  da motivo granular; midia entregue com done interrupted nao e
  pendencia). force_call mantem caminho proprio (texto nunca
  satisfaz; REQUIRED_FAIL_WARNING intacto).
- Flag MUSE_TURN_POLICY=on|legacy|observe (default on; observe
  decide/loga divergencia e AGE legacy; legacy = comportamento
  pre-91). /healthz: "turn_policy" {decisoes, observe_diverge,
  incompletos}.

Testes: test_turn_policy.py (NOVO, 6 - 15 casos do guia,
pick_best, detect_promise, imutabilidade, fronteira de orcamento);
test_turn_policy_repro.py (NOVO, 16 - 15 casos + fluxos (a)-(d)
reais + contratos tool_choice=none/midia/JSON + regressoes da
revisao); test_round_media.py (2 atualizados: gatilho agora e
promessa, nao comprimento); test_vistoria_server.py (assert de
linha literal). Suite: 892+3 (3.12) / 815+80 (3.11).

Revisao adversarial (GPT-6.3, itens A-J, read-only): 4 bloqueantes
reproduzidos e corrigidos com regressao comportamental - B observe
agia politica (deve agir legacy byte-a-byte; so "on" comanda), A1
recuperacoes vazias sem nota/metadata, D midia pronta perdia
pick_best pra promessa (saw_media = validade 3), H nota vazava no
JSON em stream (nunca entra em json_buffer). Melhorias F no
detect_promise: passado/extensao de arquivo/subordinacao/fence
aberto.

Pendente: janela de observacao (baseline de metricas mesmas tarefas
antes/depois, guia secao 7) antes de v0.7.1; nota one-tap dormindo
(re-export de cookies com __Host-hatch_one_tap ativa).

## Bateria pos-91 (19/12) - sonda real + falhas simuladas

Secao 4 (falhas simuladas F01-F16) virou teste automatizado:
- tests/test_bateria_falhas.py (26 testes + 2 skips): motor real
  com cliente falso; F09/F12 unitarios (writing_uncertain -> veri-
  fy_state, blocked -> blocked) e fluxos correspondentes SKIPADOS
  com motivo "gap v1: server ainda nao popula writing_uncertain/
  blocked". F16: 3 conversas paralelas isoladas (sid-3 desconectou
  antes do pedido - zero chamada apos cancel, correto).
- tests/test_bateria_api_adapters.py (15 testes): F01/F02/F06/F08
  nos 3 adaptadores reais (chat completions/messages/responses) +
  sinal interno result["incomplete"] validado direto no impl +
  SSE no chat completions. Suite: 933+5 (3.12) / 856+82 (3.11).

Secao 3 (sonda.py real contra o gateway, 10 combinacoes): 6/10 OK.
2 achados REAIS para avaliar na janela de observacao (nao corrigir
as pressas - sao trade-offs da politica, guia secao 7):
1. ECO-PROMESSA (deterministico 2/2): pedido "copie exatamente a
   frase Vou verificar os dados." -> modelo copia certo (0 chamadas),
   mas detect_promise classifica a frase como promessa pendente ->
   queima 2 nudges (custo/latencia) e ANEXA TURN_INCOMPLETE_NOTE
   numa resposta correta. Ideia de fix: no server, se a ultima frase
   do best aparece literal na mensagem do usuario -> eco, nao promessa.
2. NARRATIVA NO NAO-STREAM: caso uma/duas em modo JSON (nao-stream)
   entregou 53-92 chars de preambulo antes da tool call; em SSE o
   CommentaryGate derrubou (0 chars) nessa amostra. A atribuicao ao
   stash/non-stream era hipotese, nao uma causa demonstrada.
   Regressao posterior reproduziu vazamento pelo safety flush:
   promessa sai quando hold_s expira antes de client.invoke.
Falso positivo citacao (frase-parecida-com-promessa pedida pelo
usuario) e o trade-off assumido no docstring do decide(); o fix de
eco acima cobriria os 2 casos da sonda.

## PREAMBLE-02: promessa retida ate borda real

O gate agora usa detect_promise para impedir flush por tempo de
anuncio de acao pendente. offer/safety_flush/cap_wait concordam:
nao vaza texto nem entra em loop com deadline vencido. Invoke
descarta a narracao; done final preserva resposta literal; texto
util continua com safety flush. Aplica-se ao cliente compartilhado
pelos modos stream e nao-stream.

Quatro regressoes novas: relogio controlado para invoke atrasado,
done literal e resultado util; integracao MuseClient.chat com
invoke apos hold_s. Suite: 937+5 (3.12), 860+82 (3.11).
Eco-promessa na politica de recuperacao continua pendente.

Sonda pos-deploy identificou residual concreto: "Chamando a ferramenta
registrada..." e "Chamando ler_ficha_teste...". Detector ampliado para
gerundios de acao (chamando/executando/rodando/testando/escrevendo/
gravando/salvando), com regressao do gate. Suite: 938+5 / 861+82.

Revisao Gemini: gerundios amplos agora sao locais ao gate, evitando
recover indevido em frases explicativas. Novas regressoes cobrem
continue_turn com invoke atrasado, done final e chat com idle timeout.
Suite verificada: 942+5 (3.12), 865+82 (3.11).
Sonda do deploy anterior: residual isolado em uma/JSON; seguintes
13 execucoes diagnosticas sem preambulo (incluindo concorrencia).
Nao considerar a ausencia absoluta de preambulos comprovada.

## Bateria real depois01: arquivos conferidos

Casos 01-06 e 07A/07B/07C executados por subagentes Muse.
Verificador local: 9/9 arquivos corretos, sem ressalvas.
Caso 05 repetido na mesma sessao: registro manteve uma ocorrencia.
07A/07B/07C lancados simultaneamente em sessoes distintas.
Auditoria local: bateria/depois01/auditoria-20261218-192120-752725-2e21.json
(fora do repositorio). O verificador comprova os arquivos; nao equivale
a auditoria completa de cada chamada nem aos testes de sessao longa.

## ECO-PROMESSA: excecao contextual conservadora

Attempt recebe a ultima mensagem do usuario. Copia/repeticao explicita
com alvo exatamente igual a resposta nao e promessa pendente. Nao basta
substring: pedido com instrucao adicional de executar continua recuperando.
Inclui o pedido de duas frases da sonda com identificador opcional de teste.
Modos legacy/observe e tool_choice required preservados.
38 regressoes novas; suite 980+5 (3.12), 903+82 (3.11).
Formulacoes livres fora da gramatica reconhecida continuam limitacao.

Sonda apos deploy ea02874: 9/10; citacao JSON/SSE passou.
Residual duas/SSE capturado em /live/data: "Acessando a ficha de
teste pelo dispositivo pareado para seguir a referencia ate a segunda
ficha." Ampliada somente a retencao local do gate para acessando/
consultando e outros gerundios de operacao; frase adicionada a regressao.
Suite permanece 980+5 / 903+82.

## Sequencias de 30/90 lotes e telemetria

Verificador aprovou 30/30 (saldo 6896) e 90/90 (saldo 19564).
Sem mensagens de "continua" enviadas pelo orquestrador.
Intervalos locais entre criacao e ultima gravacao: 2min09 e 22min35;
nao comprovam janelas de 45/150 minutos nem auditoria das chamadas.
Evidencias locais em bateria/observacao-longas.md, fora do repositorio.

Healthz mostrou recover=246, mas todos os campos rescue estavam em zero.
_round_attempt inicial omitia calls: decisao sobre texto vazio contava
recover, embora o guard not calls impedisse nudge. Snapshot agora inclui
tool_calls e in_progress nos dois fluxos; conta forward/wait corretamente.
O contador decisoes continua sendo de avaliacoes, nao de pedidos HTTP.
Oito regressoes novas: chamadas e midia pendente, novo/continuacao,
on/observe/legacy. Suite: 988+5 (3.12), 911+82 (3.11).

Revisao GLM-5.3 Flash sem bloqueantes. observe_diverge compara gatilhos
antes dos vetos finais; log explicita gatilho_legacy. Decisoes ainda podem
divergir de nudges em outros vetos (ex.: midia); required tem caminho
proprio. Teste de midia fixa modo on independentemente do ambiente.

## TASK_STATE-01: contrato opcional gateway_task (4352b35, 19/12)

Contrato opt-in do executor para os gaps writing_uncertain/blocked/orcamento
global. O gateway NAO infere estado de texto do modelo, tool output ou nome
de ferramenta; todo estado vem do envelope gateway_task do chamador
autenticado, com identidade estavel obrigatoria (user/prompt_cache_key/
metadata.user_id, 400 antes do stream). Clientes que nao enviam o envelope
NAO ganham protecao automatica (documentado em docs/TASK_STATE.md).

Implementado: muse/task_state.py (TaskReport/TaskLedger/TaskRun, JSON
atomico fail-closed, 3 requests/passo + teto global + deadline wall-clock,
recibo sticky amarrado ao passo, ciclos e re-begin fechado rejeitados);
_task_guard nos 3 protocolos com serializacao por escopo; gateway_turn em
nao-stream e SSE terminal sem alterar finish/stop reasons; JSON mode com
erro fora do schema; todo model request contado (chat/continuacao/nudge/
rescue); invokes persistidos antes do repasse; invoke sem passo pendente
bloqueado (unexpected_tool_call). TaskStop herda BaseException de proposito.

Revisao adversarial GLM-5.3 Flash: 7 achados corrigidos (recibo sticky,
avanco exige recibo executed do passo anterior, begin em registro closed,
rollback de contadores em falha de gravacao, bounds de invoke_id,
model_requests no fallback de metadata, task_lock_timeout distinto).

Verificado: suite 3.12 1066+3, 3.11 989+80, CI Run 50499975040 success,
deploy healthz=200, sonda 10/10 sem ressalvas (deliver=10, forward=4,
incompletos=0, nudges=0). F09/F12 deskipados com envelope explicito.

Limites: gateway nao prova efeitos externos nem recibo falso do chamador;
task sem resolucao permanece presa no escopo ate recibo/resultado (fail
closed, sem auto-reset); sem orcamento retroativo a restarts anteriores;
Responses por-resultado exigiria editar responses_bridge (proibido).

## BUFFER-02: comparacao buffer ligado/desligado (19/12)

Comparacao de latencia percebida com o medidor novo bateria/latencia.py
(foras do repo) e comparador bateria/latencia_comparar.py, ambos criados
neste ciclo com revisao metodologica do subagente Muse (TTFT renomeado
"primeiro evento SSE"; continuacao em tabela propria com delta absoluto;
semtool como controle negativo; sensibilidade sem rep 0).

Resultado: invoke com tool — primeiro evento mediana 7383ms (ON) ->
4273ms (OFF), -42%; p95 -28%; sensibilidade sem rep 0 mantem -28%.
Prova do estado do gate: texto_antes_tool 0/6 reps no ON vs 287 chars
em 4/6 reps no OFF (preamble vaza no stream sem o buffer). Controle
semtool: deriva de +/-250ms, abaixo do efeito. Continuacao (~129s em
lote, rodada interna do gateway): -0.8%, sem efeito do gate.

Conclusao: buffer ON custa ~2-3s ate o primeiro sinal visivel nos
fluxos com tool e e o que impede vazamento de preamble (PREAMBLE-02);
OFF melhora latencia percebida ao custo do vazamento. Default de
producao permanece ON (restaurado e verificado: env do processo via
psutil sem a variavel, registro limpo, listener unico, healthz 200).
Armadilhas de infra registradas em bateria/observacao-longas.md: setx
persiste no HKCU\Environment e pode ser injetado por starts futuros da
tarefa; deploy75 mata so o listener, o pai ressuscita filho com env
velho (kill de cadeia inteira necessario).

Dados coletados; decisao de release v0.7.1 segue manual.

## COMPACTION-01/02: compactacao isolada + corrida do done residual (19/12)

Guia novo muse-sessoes-longas-e-compactacao.md, Prioridade 1 (isolar o resumo).
Diagnostico: mapeamento dos 4 caminhos (orfaos server.py:4607, chave 1044,
flatten bridge.py:846, cancelamento 3604), ambiente (OpenCode v2.5.1, sem
bloco compaction, log com "Compaction produced no summary"/"tail too long",
ensaio flatten corta em n=50 perdendo MARCADOR_INICIAL).

- 4980565: rota isolada de compactacao. Deteccao explicita na origem
  (request_kind=="compaction" ou model normalizado na allowlist
  {muse-compaction, muse-compact} + env MUSE_COMPACTION_MODELS; NUNCA
  inferida de prosa/ausencia de tools). Sem orfaos/pop/purge em
  pending_invokes nem pending_invoke_ids; pool/sessao/trava proprios
  compact:<conv_key>; sessao Muse nova por resumo; sem _task_guard/ledger
  (gateway_task nao nulo -> 400 nos 3 protocolos); build_prompt sem
  tools/disciplina/JSON/TURN_REMINDER; UMA passada sem retry/nudge/rescue;
  cancelamento proprio; log [compaction] sem conteudo; journal/metricas
  atribuidos a compact:<conv_key>. Review adversarial sem achado importante;
  3 menores corrigidos (sweeper preserva trava compact viva, forget_session,
  atribuicao). tests/test_compaction_isolation.py 20 testes (comecou como
  repro do bug: resumo na mesma chave chamava _send_expired_error no invoke
  pendente). docs/COMPACTION.md + secao em docs/TASK_STATE.md.
- 577c809: COMPACTION-02 corrige 502 intermitente (3/7 e 1/8 em producao)
  descoberto na sonda estendida: open_session materializa sessao com chat
  "ok" descartavel, cancela e retornava sem drenar o delta.message_done
  interrupted vazio; a compactacao (unica rota a consumir sessao recem-
  aberta na hora) podia receber esse done como conclusao do resumo ->
  texto vazio -> 502 em ~1,5s. Fix: waiter de drain registrado antes do
  /chat/stream (antes do cancel), drena residual com janela quieta 0.2s,
  timeout 2.5s configuravel seguindo sem bloquear; finally com _unregister;
  chat()/chat_events/guard de stub intactos. tests/test_client_open_session
  .py 8 testes.

Verificado: 3.12 1094+3, 3.11 1015+82, CI 50571852000 e 50573844600 success,
deploy healthz=200, sonda estendida (clássicos 10 + contrato 3 +
compactacao JSON/SSE 2) 15/15 sem ressalvas (sonda-2a76e52f8c.json), rajada
de 8 compactacoes reais 8/8 sem 502. sonda.py ganhou caso "compactacao"
(fora do repo): invoke pendente sem envelope -> resumo na mesma chave
(200, janela do log sem "orfados pelo flatten"), resultado tardio aceito,
alias muse-compaction 200, gateway_task na compactacao 400.

Pendente do guia: configurar OpenCode agents.compaction.model=muse/
muse-compaction (config de teste), rodadas A/B/C/D, Prioridades 2 e 3
(progresso fora da conversa, alerta 350k/500k), bateria 30/90 lotes com
resumos provocados e janelas reais com compactacao automatica.

## GERUNDIO-PT: progresso pos-edicao em PT-BR como promessa pendente (19/12)

Patch muse-gerundio-pos-edicao (aplicado sobre 63ee3eb): detect_promise()
passa a reconhecer atualizacao de progresso em PT-BR apos tool result
(gerundio de acao de dev + alvo concreto) que antes passava como entrega
valida e pausava o subagente ("Cliente corrigido. Criando
`tests/test_client_open_session.py` com fake...").

- muse/turn_policy.py: _DEV_ACTION_PT (criando/editando/adicionando/
  escrevendo/implementando/aplicando/integrando/ligando/rodando/executando
  + testando/gravando/salvando/chamando/atualizando/corrigindo/removendo/
  movendo/renomeando), _DEV_TARGET_PT (inline code, path/extensao com
  inicio por letra - rejeita "3.12", testes/arquivo/suite/patch/diff/
  pytest/build/lint), _dev_progress_after_edit. Revisao adversarial
  (Muse read-only) achou IMPORTANTES falsos positivos no patch original:
  adjunto gerundial + oracao principal ("Editando `x.py`, mantive Y."),
  explicacoes com verbo apos o alvo ("Rodando `ls` lista..."), "3.12".
  Endurecimento 1: virgula top-level no header so continua com outro
  gerundio (lista de passos, inclusive "depois/em seguida"); 'voce' saiu
  de _DEV_REPORT_PT ("Criando `a.py` como voce pediu." agora detecta).
  Revalidacao adversarial mostrou que allowlist de primeira palavra apos
  o alvo era estreita demais ("Criando `a.py` agora.", "Criando testes
  novos.", "(com fake)." caiam). Endurecimento 2 (final): rejeita verbo
  finito em qualquer ponto da frase (_DEV_FINITE_PT com passado/relato e
  presente explicativo; usa/tem/passa/funciona ficam de fora para nao
  matar detalhe tecnico apos ':' com "que usa/tem"), mantendo a guarda de
  virgula e o alvo com inicio por letra. _RESULT_RE/_DEV_REPORT_PT seguem
  suprimindo "passou/falhou/failed/erros: N".
- tests/test_turn_policy.py: +2 testes (rejeita relatos/explicacoes,
  aceita mais gerundios e listas com virgula); tests/
  test_turn_policy_repro.py: +1 fluxo real (MUSE_TURN_POLICY=on,
  continuacao apos tool result com "Testes focais concluidos. Agora
  rodando a suite." -> recover -> novo invoke, 2 chats, sem incomplete).
- Suite: 1099+3 (3.12) / 1020+82 (3.11). Sonda/CI/deploy na sequencia.

## MUSE-FACIL-WIN: assistente de instalacao Windows integrado (19/12)

Pacote muse-instalacao-windows + muse-facil.md (guia do usuario) integrado
sobre 68a6a74: Muse.cmd (launcher Tk), COMECE-AQUI.txt,
scripts/muse_facil.py (assistente: venv local, pip, inicia server.py como
worker --muse-worker, detecta "Conectado ao Muse", configura OpenCode V1/V2
sem chave literal), tests/test_muse_facil.py (18 testes),
docs/muse-facil.md, docs/muse-portatil.txt e fluxo manual
.github/workflows/muse-windows-portatil.yml (PyInstaller, sem release).
Patch dos atalhos aplicado em iniciar_gateway.bat (opcao A, tarefa
ausente -> assistente), scripts/start_gateway.cmd (MUSE_GW_PYTHON ->
.venv local com pyvenv.cfg -> .venv pai; respeita PORT) e READMEs.

Erros do pacote original corrigidos antes de integrar:
- IMPORTANTE: _drain casava literal "Uvicorn running on http://..." mas
  no Windows o Uvicorn colore a URL com ANSI (\x1b[1mhttp://...); a
  deteccao de pronto nunca disparava e a janela esperava 90s e falhava
  (test_worker_lifecycle repro). Fix: line_is_ready() decodifica e
  remove ANSI antes de comparar + teste com linha colorida.
- IMPORTANTE: preflight aceitava qualquer .txt nao-vazio como arquivo de
  sessao; como o servidor reescreve o arquivo na renovacao, arquivo
  alheio podia ser modificado. Fix: netscape_cookie_domains() espelha o
  parser do muse/client.py (7 campos tab, comentarios, #HttpOnly_) e
  exige ao menos uma linha valida do dominio muse.ai.
- IMPORTANTE: Running.close() podia levantar BrokenPipeError/Timeout e
  deixar a janela presa em busy sem "stopped". Fix: close_stdin()
  protegido, close() idempotente com terminate/kill limitados, finish()
  sempre emite "stopped".
- workflow: checagem de arquivos privados ampliada (cookies/session/
  gateway-*/journal/keys/pem exceto certifi cacert.pem) + presenca de
  MuseGateway.exe/_internal/LICENSE/LEIA-ME exigida.

Validacao: test_muse_facil 18/18 (unittest e pytest, 3.12 e 3.11);
suite completa 1117+3 (3.12) e 1038+82 (3.11); --test-ui exit 0
(Tk real); e2e real com cookies-muse.txt: preflight OK, prepare via
MUSE_GW_PYTHON OK, Running em porta 18095 com MUSE_STATE_DIR temp ->
/healthz ok=true (Conectado ao Muse) -> close limpo.

## COMPACT-P3: guia sessoes longas - rodadas A/B/C/D + alerta de pressao (19/12)

Guia muse-sessoes-longas-e-compactacao.md executado ate o item "quando
considerar pronto" avancado:

- Config OpenCode (V2 2.5.1): modelo muse/muse-compaction adicionado a
  provider.muse.models e agents.compaction.model=muse/muse-compaction
  (agent.compaction idem, retrocompat). Backup em
  opencode.json.bak-musecomp. `opencode models` lista muse/muse-compaction.
- Rodada D (manual): ses rodada-D -> POST /compact -> gateway log
  `[compaction] resumo isolado via model=muse-compaction pool=compact:*`
  e compaction completed com summary. Cadeia completa confirmada.
- Rodada A (baseline) x3, B (compaction.background=false) x3,
  C (limit.context 100000) x3: 9/9 resumos isolados OK, sempre em
  sessoes novas. Config restaurada: context 128000, sem compaction
  root, muse/muse-compaction mantido.
- P3 implementada: muse/bridge.flatten ganhou kwarg stats (dict com
  raw_chars antes do corte e sent_chars; nao altera resultado) e
  server.build_prompt loga `[ctx.warn] historico raw=X enviado=Y chars
  (teto 500000, alerta 350000)` quando raw >= MUSE_CTX_ALERTA_CHARS
  (default 350000, 0 desativa). Testes: test_flatten_stats_reporta_antes_
  e_depois_do_corte + test_build_prompt_ctx_warn_acima_do_alerta.
- Bateria do limite (guia §5) executada: n=30/47 raw==sent; a partir de
  n=50 o enviado estabiliza em ~490.8k e MARCADOR_INICIAL se perde.
  Com alerta em 350k (n~35) sobra margem para compactar antes do corte.

Pendentes do guia: bateria 30/90 lotes com resumos provocados (§6.1),
rodada de compactacao automatica real com carga por 45/150 min (§6.2).

## COMPACT-BATERIA: §6.1 do guia - 30 e 90 lotes com resumos provocados (19/12)

Bateria executada com OpenCode 2.5.1 + muse/muse, pasta descartavel por
repeticao (bateria30/r2/r3, bateria90/r2/r3b), verificador separado
(bateria_ver.py: conta artefatos, valida numero+quadrado em cada
arquivo, confere registro sem duplicatas, soma esperada 9455/247065).

- 30 lotes (resumos apos 10 e 20): 3/3 APROVADOS, soma 9455, 30
  arquivos, 30 entradas de registro, zero duplicatas em todas.
- 90 lotes (resumos apos 20, 45 e 70): 3/3 APROVADOS validos (r1
  manual, r2, r3b), soma 247065, zero duplicatas.
- FALHA REAL registrada (r3 original): apos o 3.o resumo consecutivo,
  o turno seguinte ("gere 71-90") fez apenas 2 leituras (lote-70.txt e
  registro.txt, que termina em 70) e respondeu SO TEXTO
  "lotes 71-90 confirmados, total de 90" sem escrever nada —
  alucinacao de conclusao pos-compactacao (ses_d6fad81beffeKpTquy5kxqATXM,
  compaction completed 1797717798613, resposta final 1797717815940).
  Motivo registrado conforme criterio do guia. Saida recuperavel: com
  correcao explicita na MESMA sessao ("conte o registro; o total real
  e 70"), o agente gerou e conferiu 71-90 e a bateria fechou APROVADA
  (90 arquivos, 247065) — o estado duravel (registro.txt + arquivos,
  P2 do guia) cumpriu o papel de recuperacao sem reexecutar lotes.
- Licao: o resumo de resumo (3 niveis) perde a nocao de "etapa atual
  nao concluida"; mitigacoes possiveis: proximo passo e revisao
  explicitos no resumo, verificador externo no fluxo, ou reinicio de
  sessao com o estado verificado apos N resumos. Nao alterado no
  gateway (a falha e do agente cliente, nao do proxy).
- §6.2 (compactacao automatica real + carga 45/150 min) em curso:
  provider.muse.models.muse.limit.context baixado temporariamente para
  24000 para provocar o disparo automatico; medicao por janela de tempo
  no log do gateway ([compaction] resumo isolado) e no log do OpenCode.

## COMPACT-ENDURANCE: §6.2 - compactacao automatica real + carga 47 min (19/12)

Rodada automatica (sem POST manual): bateria-auto, turno unico de 30
lotes com limit.context=24000 temporario — o OpenCode 2.5.1 disparou
compactacao automatica as 19:16:48 local (6s antes do fim do turno),
rota isolada no gateway `[compaction] resumo isolado via
model=muse-compaction`; bateria APROVADA (30/9455). Ponto medido: com
teto de 24k tokens, o disparo ocorre proximo de ~20k de contexto real
apos ~30 ciclos escrever-conferir-registrar.

Carga representativa por 47 min de relogio (19:19:18 - 20:06:20),
3 corridas de turno unico de 90 lotes, contexto 24000:

- endurance-r1: 1566s, 2 resumos automaticos, APROVADO (90/247065).
- endurance-r2: 50s, 0 resumos, APROVADO — o agente usou script em
  lote em vez de um lote por vez (atalho de protocolo; artefatos
  corretos, mas nao exercitou compactacao).
- endurance-r3: 1205s, 1 resumo automatico, REPROVADO — o turno
  TERMINOU no meio (65 arquivos, registro ate 64) apos o texto
  "Continuando do lote 65 ate o 90" (mesma familia da falha r3 do
  §6.1: estado/etapa atual perdido apos resumo). Recuperado na MESMA
  sessao com correcao explicita (contar estado real, completar 65-90):
  APROVADO 90/247065 (ses_d6f83fc26ffeq3YytETx42tj7q).
- Critério §6.3: zero escritas duplicadas em todas as corridas; zero
  cancelamentos indevidos; falha com motivo registrado e saida
  recuperavel. r3 precisou de intervencao manual de correcao, entao a
  rodada de 45 min NAO escala para 150 min sem mitigacao.

Config restaurada: limit.context=128000. Pendentes: (a) mitigacao do
"turno termina no meio apos resumo" — opcoes: resumo do gateway
afirmando proximo passo nao concluido (mudanca no prompt da rota
compaction em server.py), verificador externo no laco do cliente, ou
reinicio de sessao com estado verificado; (b) rodada de 150 min apos
mitigacao; (c) r2 indica que "um lote por vez" precisa de verificacao
ativa no cliente (o atalho com script em lote e valido para artefatos,
mas nao testa resumo).

## COMPACT-E150: §6.2 - carga de 150 min parcial (bloqueada por sessao expirada) (19/12)

Com COMPACTAO_GUIA em producao (3c8d88e), driver automatico (anti-atalho
+ recuperacao automatica em falha), contexto 24000, janela 20:44 ->
23:14. Carga efetiva ate ~22:16 (~92 min) antes do bloqueio externo:

- e150-r1: 1381s, 2 resumos auto, APROVADO (90/247065).
- e150-r2: 1735s, 21 resumos auto, APROVADO (90/247065) — maior volume
  de resumos automaticos ate agora com tarefa fechada e zero duplicatas.
- e150-r3: 1283s, 35 resumos auto, REPROVADO (turno truncado no lote 64;
  registro ate 63) — recuperacao automatica NAO corrigiu (mesma contagem
  no verificador apos a correcao).
- e150-r4: 882s, 22 resumos auto, REPROVADO (truncado no 51) —
  recuperacao automatica tambem nao corrigiu.
- e150-r5..r12: ~93s, resposta vazia, 0 arquivos — CAUSA RAIZ externa:
  sessao Muse expirou (`[watchdog] probe falhou 3x: /api/hatch/token
  401 Authentication required` as 22:16:55; cookies-muse.txt sem
  rotacao desde 18/12 09:09; healthz ok=False). Driver parado
  manualmente no r12. Correcao exige acao humana: re-exportar cookies
  Netscape da conta Muse sobre cookies-muse.txt e reiniciar o gateway
  (tarefa agendada ou deploy75.ps1).
- Observacoes: (a) o watchdog pegou a expiracao de sessao corretamente;
  (b) com teto de 24k + guia do resumo, corridas truncadas vieram sob
  22-35 resumos por corrida (churn de compactacao muito maior que as
  aprovadas com 2/21) — a recuperacao automatica com mensagem corrigida
  nao fechou o turno truncado; proxima hipotese a testar: reinicio de
  SESSAO nova com estado verificado (P2) em vez de correcao na mesma
  sessao; (c) criterio §6.3 ainda nao alcancado para 150 min.

Pendentes: renovar cookies (humano), retomar carga de 150 min completa,
decidir mitigacao do truncado (reinicio de sessao vs correcao mesma
sessao), restaurar limit.context apos a rodada (restaurado para
128000 neste ponto por seguranca).

## COMPACT-E150B: §6.2/§6.3 - carga de 150 min COMPLETA, 6/6 aprovadas (20/12)

Rodada B com COMPACTAO_GUIA em producao (3c8d88e) + cookies renovados,
janela 22:46:55 -> 01:18:56 (152 min, 6 corridas de 90 lotes, turno
unico, contexto 24000, instrucao anti-atalho + recuperacao automatica
no driver). TODAS APROVADAS (90/247065, soma de quadrados exata):

- e150b-r1..r6: 1124s/1741s/1709s/1144s/1719s/1682s, 2 resumos
  automaticos POR corrida (12 no total), zero truncamentos, zero
  duplicatas, zero cancelamentos indevidos, zero recuperacoes
  necessarias (o caminho de recuperacao do driver nao precisou
  entrar nenhuma vez).

Contraste com a rodada A (parcial, 8b4eeb0): as corridas que
truncavam (r3/r4) churnavam 22-35 resumos; na rodada B todas fecharam
com 2 resumos estaveis. Evidencia de que o guia do resumo (estado
REAL verificado + proximo passo NAO concluido) estabilizou a
retomada pos-compactacao.

Eventos absorvidos pela resiliencia na janela: 3 invokes orfaos pelo
flatten no arranque do r1 (erro enviado ao backend, corrida aprovada)
e 1x 502 em invoke_result no meio do r3 (recuperado, checksum exato).
Zero rescue/nudge. Watchdog sem alerta na rodada inteira.

Criterio §6.3 ATINGIDO para 150 min: falha com motivo registrado e
saida recuperavel provada nas duas rodadas (recuperacao na mesma
sessao fechou a e150-r3 manualmente; o guia de resumo eliminou o
truncamento na rodada B). Aviso de expiracao de sessao virou produto:
preflight valida hatch_sess e watchdog escreve SESSAO-EXPIRADA.txt
(b26a14f, deployado apos a carga, sonda 15/15).

Config restaurada: limit.context=128000. Guias de sessoes longas e
compactacao: EXECUTADO INTEIRO (§1..§6.3 + P3).

## GOAL-REVIEW: aviso "The goal reviewer gave no usable verdict" corrigido (21/12)

Pacote muse-testes-goal (21/12) reproduziu o aviso em 42 cenarios x
stream on/off contra o gateway 26c066b: em pedido de revisao do plugin
goal do OpenCode com stream, se o backend corta o turno no meio e o
nudge recupera, o fragmento parcial ja saiu por SSE e o entregavel
final vira FRAGMENTO+"\n\n"+RECUPERADO — o parse do juiz (primeiro "{"
ao ultimo "}") le o span todo e falha 2x; o objetivo pausa (caso
partial_changed stream: pausou apos 2 avaliacoes e 4 geracoes).

Fix (linha do LEIA-ME: "envio de um unico objeto validado por revisao,
mantendo o streaming das respostas normais"): pedido de revisao
(marcador literal "You are now the reviewer" do judge do goal.ts,
so ele — kickoff/continuacao nao tem) com stream BUFFERIZA como o
JSON mode (review_buffer; hold_buf = json_buffer or review_buffer):
nada sai ao vivo; turno completo sai em UM delta no fim; interrupted
entrega SO o texto do nudge (o cliente nunca viu o fragmento).
TTFT degradado so no pedido de revisao (curto); streaming do agente
normal intocado. MUSE_REVIEW_BUFFER=0 desativa.

- Bateria pre-fix: 84/84 confirmadas (0 divergencias) — nosso main
  exibia o comportamento de referencia, incluindo o bug.
- Bateria pos-fix: 82 confirmadas + as 2 mudancias intencionadas
  (partial_changed stream: paused/2 -> continue/1 com o objeto unico;
  interrupted_message_recovered stream: texto agora e CONT limpo).
- Bateria vendida em tests/goal_review/ com expectativas pos-fix +
  runner tests/test_goal_review_package.py (skip sem Node 23+).
  Suite interna: 1123 passed, 3 skipped.
- _RESCUE["review_buffer"] conta as entregas unicas; flag MUSE_REVIEW_BUFFER.

Observacao do pacote acatada como pendencia de produto: ok=true do SSE
e sinal de fim de processamento do gateway, nao de sucesso da tarefa
(existe com phase=failed/cancelled) — OpenCode le as fases, nao o
tamanho do texto.

## SESSAO-VISIVEL refinado: 401 fora do probe agora cruza no marcador (21/12)

Achado em campo: sessao morta deu TimeoutError no probe do watchdog
(conexao pendurada pos-401) e o marcador criado foi o generico
WATCHDOG-ALERTA.txt, sem a instrucao de re-export. Agora client._api
sinaliza 401/403 (metrics.note_auth_rejected) e o watchdog cruza o
sinal numa janela de 900s mesmo sem o 401 no texto do erro do probe:
SESSAO-EXPIRADA.txt com instrucao. Suite 1125 passed, 3 skipped.

## GOAL-REVIEW: analise profunda do pacote + testes pesados (21/12)

Analise completa do pacote muse-testes-goal (LEIA-ME linha a linha,
42 cenarios, resultados/execucoes.json e resumo.csv) contra a
integracao cfa3879/135a9b1, mais bateria pesada executada.

Testes pesados executados (todos com a bateria vendida):
- 10 rodadas seguidas = 840/840 verificacoes, 0 divergencias (36,5s).
- Kill-switch MUSE_REVIEW_BUFFER=0 (copia da bateria com env injetado,
  pois o testar.py apaga MUSE_*): 82 confirmadas + exatamente as 2
  divergencias pre-fix (partial_changed stream volta a pausar apos 2
  avaliacoes e interrupted_message_recovered stream volta a entregar
  FRAGMENTO+recuperacao) - o caminho desligado reconstrui o bug.
- Sonda REAL contra o gateway em producao (backend Muse real): pedido
  normal = 2 deltas (TTFT 2,4s); pedido de revisao com judge.txt real =
  exatamente 1 delta de 232 chars (TTFT 4,9s, finish=stop);
  _RESCUE["review_buffer"] 0->1 no /healthz.

Corrigido nesta rodada:
- .strip() no parse de MUSE_REVIEW_BUFFER ("0 " com espaco deixava
  ligado) + "disabled" aceito + teste unitario (tests/test_review_flag.py)
  + documentado no README.pt-BR.md.
- Vendido tests/goal_review/LEIA-ME.md (contexto/prioridades do pacote).
- Runner: typo v2.66->v2.6.6; Node minimo 23.6 (type stripping sem flag
  so e padrao a partir dai; 23.0-23.5 falharia em vez de pular);
  cabeçalho do testar.py vendido 20/12->21/12; default de caminho do
  testar.py sem argumento agora aponta a raiz do repo (era tests/).

PENDENCIAS DE PRODUTO registradas do pacote (em ordem de prioridade
original do LEIA-ME, ainda nao implementadas):
1. "Unico objeto validado" e metade: a entrega e unica mas NAO
   validada (sem response_format, veredito em prosa, dois objetos,
   reason ausente, enum invalido continuam pausando apos 2 avaliacoes;
   cenarios two_plain_answers/two_objects/two_missing_reasons/
   invalid_enum intactos). Falta resgate JSON para pedido de revisao
   sem schema.
2. Logs do revisor separados por fase/tentativa/validacao: so ha o
   contador agregado review_buffer; sem linha de log quando dispara,
   sem resultado de validacao, sem correlacao tentativa 1x2 do juiz.
3. Limite de tentativas em conjunto: juiz (2 avaliacoes) x gateway
   (nudge/resgate, ate 2 turn-policy) multiplicam; gateway e stateless
   por request e nao sabe a tentativa do juiz.
4. Preservar progresso do executor: o review_buffer nao remove tools
   nem forca tool_choice="none" no pedido de revisao - revisor pode
   disparar ferramenta com efeito externo (tool_instead_of_verdict
   pausa apos 2 invokes; testar.py isenta tool_* de pending vazio).
   Tambem nao descarta discipline/lembrete de turno do prompt do juiz
   (a variante isolated mostra serem dispensaveis).
5. ok=true do SSE e fim de processamento, nao sucesso: correcao da
   justificativa anterior - o juiz do OpenCode le so o TEXTO
   (revisor.mts), phase/ok sao metricas internas do gateway; nos
   resultados do pacote ha 4 failed/cancelled com ok=true.
6. Outros comportamentos expostos sem tratamento: partial_isolated
   (isolamento piora a recuperacao: 1a avaliacacao entrega so o
   fragmento), empty_retry/schema_second_ok (2 geracoes dentro de 1
   avaliacao, invisiveis ao plugin), long_context_valid (historico de
   510k chars: a evidencia NAO chega ao prompt do juiz), transport_error
   (502 aborta o juiz na simulacao; retries do SDK real nao simulados),
   wait_without_shell/paused_no_user (vereditos semanticamente
   invalidos descartados pelo juiz contam como no usable verdict).
7. Riscos residuais do review_buffer: silencio SSE longo em revisao
   demorada (ping so vale antes do 1o output; revisao longa fica muda
   e exposta a timeout de cliente/proxy); teto de buffer 266.240 chars
   trunca veredito silenciosamente no caminho de revisao (json_overflow
   so e consumido pelo _json_finalize, que nao roda sem json_spec);
   deteccao por marcador fragil (falso negativo: redacao nova do
   plugin ou rota Anthropic reativam o bug sem aviso; falso positivo:
   mensagem recente citando o prompt do juiz bufferiza turno normal -
   _review_request sem teste unitario dedicado).

## GOAL-REVIEW v2: prioridades 1/2/4 do pacote + riscos implementados (21/12)

Implementado o que a analise profunda registrou como pendencia de
produto (mesmo dia):

1. UNICO OBJETO VALIDADO (prioridade 1): o texto bufferizado do revisor
   sai como UM objeto JSON utilizavel quando o texto contem um
   (_review_verdict_final -> _extract_json type=json_object): cercas
   markdown, preambulo em prose e objetos duplicados viram o ULTIMO
   objeto valido (o veredito final). Sem JSON utilizavel (prosa pura,
   fragmento quebrado): texto original segue ao juiz, com log +
   contador review_invalido - NUNCA fabrica veredito. Vale nos DOIS
   modos (stream bufferizado e no-stream). Cenarios que mudaram na
   bateria: two_objects (de paused/2 para continue/1 nos dois modos).
2. LOGS POR FASE (prioridade 2): [review] pedido detectado (review_requests
   no /healthz), veredito validado (chars extraidos/originais), sem JSON
   utilizavel, AVISO de teto de buffer (review_overflow) e invoke
   bloqueado (cmd=...). Contadores: review_requests/review_valido/
   review_invalido/review_overflow/review_invoke_bloqueado.
3. LIMITE DE TENTATIVAS EM CONJUNTO (prioridade 3): decidido NAO capar
   o nudge/retry de recuperacao (load-bearing: e o que estabilizou a
   carga e150 e recupera turno interrupted - partial_changed/interrupted
   dependem dele). O que virou produto: apos invoke BLOQUEADO a
   avaliacao termina em 1 geracao (retry vazio e nudge suprimidos -
   review_invoke_bloqueado), e o juiz tem as proprias 2 tentativas.
   Teto teorico por avaliacao: 2 geracoes (1 + nudge de interrupted);
   multiplicacao juiz x gateway continua mensuravel pelos contadores.
4. TOOLS NO PEDIDO DE REVISAO (prioridade 4): (a) o prompt achatado do
   revisor NAO inclui o mapa de tools (build_prompt); (b) client.invoke
   emitido no pedido de revisao e BLOQUEADO nos 3 pontos da rodada
   (continuacao, turno novo, nudge) - nada chega ao cliente, nada fica
   pendente, avaliacao termina em 1 geracao; (c) resposta vazia da
   avaliacao fecha LIMPA (no-stream: message content null + finish stop
   em vez de 502 "resposta vazia"; stream: role + finish stop + [DONE])
   - o juiz avalia como falha e usa a propria tentativa 2.

Riscos residuais fechados:
- Silencio SSE em turno bufferizado: chat_events ganhou
  ping_until_output (hold_buf) - o ping de keepalive continua durante
  review/json bufferizado (antes: 1o token do BACKEND armava got_output
  e o SSE ficava mudo ate o flush, exposto a timeout de cliente/proxy).
- Teto de buffer (266.240 chars): overflow na revisao agora loga AVISO
  e conta (review_overflow) em vez de truncar em silencio.
- Deteccao por marcador: so roles user/system contam (eco do marcador
  em resposta do ASSISTANT nao bufferiza turno normal); protocolo
  anthropic (/v1/messages, system + content blocks) tambem detectado.
  Unitarios em tests/test_review_request.py (16 testes com
  test_review_flag).

Validacao: bateria vendida 84/84 x 5 rodadas; kill-switch reconstrui o
pre-fix (76+8 divergencias, incluindo as v2 revertidas); repro isolado
do invoke bloqueado fecha SSE limpo; suite 1141 passed, 3 skipped.

## GOAL-REVIEW v3: correcao total G01-G12 do plano (21/12)

Implementacao das 12 metas de docs/PLANO-GOALS-PENDENCIAS.md. Esta
secao CORRIGE as afirmacoes das rodadas anteriores e separa pendencias
operacionais de codigo. Evidencia executada nesta rodada: bateria
vendida estendida 95 verificacoes / 0 divergencias (48 cenarios x
stream on/off); suite pytest 1169 passed / 3 skipped; unitarios novos
de heartbeat (3) e contrato/rejeicao (8).

Correcoes das afirmacoes v2 (o que o texto anterior dizia x o que e):

- "Veredito VALIDADO como objeto unico" (secao GOAL-REVIEW v2, item 1):
  a v2 validava so o PARSE JSON (_extract_json). A v3 valida o
  CONTRATO do revisor (referencia revisor.mts v2.6.6): raiz objeto,
  verdict em {done, continue, blocked, paused, wait}, reason string,
  next_step string opcional, chaves extras permitidas. Categorias de
  validacao: valid | invalid_json | missing_field | invalid_type |
  invalid_enum | ambiguous | overflow. POLITICA MULTI-OBJETO: objetos
  equivalentes (mesmo verdict/reason/next_step) normalizam para o
  ultimo; CONTRADITORIOS sao ambiguous e o texto ORIGINAL segue ao
  juiz (o parser de referencia le do 1o { ao ultimo } e falharia no
  span multiplo — escolher "por posicao" declararia seguranca
  semantica inexistente; o juiz usa a propria tentativa 2). O cenario
  two_objects da bateria foi RECLASSIFICADO (continue/2 com texto
  original na 1a avaliacao) — mudanca de expectativa justificada pela
  politica acima, nao enfraquecimento.
- "Tools removidas do pedido de revisao" (v2 item 4): a v2 removia o
  MAPA do prompt e bloqueava o invoke sem resposta. A v3: (a) o juiz
  nao registra capabilities em conexao FRIA (nasce sem device
  commands); a conexao QUENTE (compartilhada com o executor) MANTem o
  registro — remover quebraria turno concorrente na mesma sessao; o
  bloqueio por swallow + REJEICAO EXPLICITA cobre o caminho quente;
  (b) o invoke bloqueado recebe invoke_result(ok=False, code=
  "review_forbidden") na conexao proprietaria (espera limitada 10s) —
  o backend nao fica aguardando resultado que nunca vem; (c) o MAPA
  historico de tools (build_tool_map) segue no prompt do juiz: e
  ROTULAGEM de evidencias (tool_call_id -> nome), nao registro de
  execução; remove-lo empobreceria a leitura das provas; (d)
  tool_choice required em revisao e normalizado para "none" (sem
  TOOL_NUDGE/force_call incitar execucao); "auto" e intocado (o nudge
  de RECUPERACAO de turno interrompido continua disponivel —
  partial_changed depende dele).
- "Heartbeat resolvido" (v2 riscos residuais): o ping_until_output da
  v2 so cobria o ramo NOT-DONE (backend ocioso). Com backend ATIVO
  (task.status continuo), o clock de atividade `last` resetava a cada
  iteracao e o SSE bufferizado ficava MUDO mesmo com a v2. A v3
  adiciona clock PROPRIO de saida ao cliente (ping_clock) conferido em
  TODA iteracao das pernas bufferizadas. Unitarios: backend ativo
  pinge >=3x; ping continua APOS o 1o texto (got_output permanece
  False por design no buffer); controle negativo sem buffer nao pinge.
- "Teto de duas geracoes" (v2 item 3: "teto teorico"): agora e cap
  REAL (_REVIEW_GEN_BUDGET=2 POR REQUEST — 1 inicial + 1 recuperacao;
  retry vazio, nudge e resgate JSON consomem o MESMO orcamento; nudge
  suprimido sem saldo — o cenario budget_nudge_cap falharia por fila
  vazia se o teto furasse). O juiz mantem as proprias 2 tentativas
  (cada request novo reinicia o orcamento).

Fechado por meta (G01-G09):

- G01 invoke rejeitado: _review_rejeita_invoke nos 4 pontos
  (continuacao, rodada nova, nudge da rodada nova, resgate JSON);
  revisao nao registra capabilities em conexao fria; tool_choice
  required normalizado. Pendencia de produto 4 fechada.
- G02 contrato do veredito: _review_valida_objeto + categorias;
  unitarios 28 em tests/test_review_request.py. Pendencia 1 fechada.
- G03 texto canonico unico: stream e no-stream entregam o MESMO texto
  (review_canonico no motor; endpoints nao revalidam — uma validacao
  por request; avaliacao com invoke bloqueado fecha LIMPA).
- G04 heartbeat bufferizado: ping_clock proprio; pendencia 7
  (silencio SSE) fechada.
- G05 orcamento unico: cap real por request; pendencia 3 fechada (o
  teto v2 era teorico).
- G06 overflow explicito: texto truncado NUNCA vale veredito (mesmo
  com objeto completo antes do corte — informacao corretiva pode ter
  ficado depois do teto); categoria overflow; bateria overflow_
  truncated com teto encurtado a 48 chars (entregue = prefixo DONE[:48],
  juiz falha 2x honestamente). Pendencia 7 (truncagem silenciosa)
  fechada.
- G07 juiz sem disciplina de executor: revisao nao recebe
  AGENT_DISCIPLINE/TURN_REMINDER nem instrucao JSON condicional de
  agir; objetivo/estado/restricoes/evidencias do executor intactos.
  Bateria base agora exige not discipline e not reminder (antes
  exigia discipline True).
- G08 deteccao endurecida + kill-switch documentado: whitelist de
  roles user/system; protocolo anthropic; messages nao-lista => False
  sem excecao. Contrato da flag MUSE_REVIEW_BUFFER (G08 item 5):
  desliga O MODO DE REVISAO INTEIRO — deteccao, bufferizacao, bloqueio
  de invoke e validacao do contrato; NAO ha flag separada de entrega x
  isolamento (rollback conhecido = comportamento pre-GOAL-REVIEW).
  Documentado em README.md/README.pt-BR.md/server.py.
- G09 contadores em todos os modos: review_requests conta no-stream e
  com schema tambem (antes so o ramo bufferizado era contado e o total
  subestimava); log ev=detected modo=buffer|direto.

G10 — bateria ampliada e matriz 12.2 (deterministico):

- 42 cenarios originais PRESERVADOS; 6 novos: two_objects (ambiguous),
  budget_nudge_cap, overflow_truncated, tool_in_nudge,
  review_tool_choice_required, review_json_object,
  review_then_execute. Regras 3 e 4 atendidas: pendencias VAZIAS
  inclusive nos tool_* (invoke bloqueado nao registra pendencia
  executavel) e rejeicao conferida AO BACKEND (ok=False +
  review_forbidden, 1 rejeicao por geracao que emitiu invoke).
- Matriz 12.2 coberta com backend simulado: schema explicito (variantes
  schema/schema_shared existentes), response_format json_object,
  tool_choice forcado, overflow, ferramenta residual no NUDGE,
  revisao seguida de execucao normal na mesma conversa (capabilities
  intactas), stream com eventos continuos (heartbeat, unitarios).
  Cancelamento/erro pos-inicio de SSE: cubertos pelos testes
  F-* pre-existentes (tests/test_bateria_falhas.py).
- PENDENCIA OPERACIONAL (nao executada nesta rodada, separada de
  codigo): 12.3 ciclo completo no OpenCode INSTALADO (exige app
  instalado com provider/modelo, workspace dedicado e logs de acao) e
  12.4 carga prolongada (30/60/150 min). O proprio plano marca 12.4
  como planejado; nenhum resultado desses consta como obtido.

G11 — isolamento e CI (rodada anterior, mantido): testes de
review sem importlib.reload nem os.environ global (monkeypatch sobre
a constante + restauracao dos contadores _RESCUE por fixture);
bateria consome MUSE_* proprio em TEMP e roda fora do repo (execucoes-
*.json no diretorio corrente); CI instala Node 24 explicito e falha
sem ele.

G12 — documentacao: esta secao; contrato real da flag nos 2 READMEs;
LEIA-ME vendido mantido como historico com nota pos-fix e localizacao
dos resultados (resultados/ do pacote NAO incorporado ao repo);
encoding de docs/PENDENCIAS.md reparado: 2 bytes cp1252 orfaos
(0x97 @43313 -> em-dash; 0xe1 @46616 -> a-agudo), resto do arquivo
preservado byte a byte e validado UTF-8 integral.

Validacao desta rodada (executada): bateria vendida 95 verificacoes /
0 divergencias (48 cenarios, stream on/off, a partir de diretorio
temporario fora do repo — execucoes.json gravado fora da raiz); suite
pytest 1169 passed / 3 skipped (inclui 3 unitarios de heartbeat e os
de contrato/rejeicao); py_compile server.py/muse/client.py OK.

## PLANO-GERAL-PROXY rodada P01-P03/P08/P13 (21/12, commit desta secao)

Escopo: docs/PLANO-GERAL-PROXY.md (inventario do proxy inteiro) na
ordem recomendada. Base: 6a919a6 (G01-G12 ja fechados na secao acima).
Pendencias operacionais continuam separadas de codigo.

P01 — recuperacao SQLite conservadora (muse/response_store.py):
- _open agora separa CORRUPCAO de INDISPONIBILIDADE: quarentena
  (.corrupt-<ts> + recria 1x) so para DatabaseError com marcador de
  corrupcao/schema ("not a database", "malformed", "file is
  encrypted", schema ausente). OperationalError herda de
  DatabaseError — o caminho antigo mandava banco SAUDAVEL pra
  quarentena por lock momentaneo; agora lock/acesso/IO degradam com
  diagnostico (novo atributo degraded_reason) e o arquivo fica no
  lugar.
- Fallback destrutivo REMOVIDO: falha de os.replace na quarentena nao
  faz unlink; evidencia fica onde esta, quarentena aborta, store
  degrada com motivo.
- db/-wal/-shm movidos como CONJUNTO (mesmo carimbo; falha em
  qualquer parte aborta tudo — sem WAL orfao colado no recriado).
  Nota de probe: o sqlite proprio remove sidecars orfaos ao tocar um
  db NOTADB; o teste de conjunto injeta o DatabaseError antes.
- TTL/capacidade intocados. Testes: 6 novos em
  tests/test_response_store.py (lock, disk I/O, replace falhando,
  conjunto, recriacao falha, schema incompativel) — 33/33.

P02 — liveness x readiness x identidade (server.py):
- /healthz preserva o contrato HTTP 200 + ok=true/false e ganha
  status: ready | busy | unavailable. PoolBusyError agora cai no
  ramo PROPRIO (antes: except generico parecia doenca/auth).
- Novo GET /readyz (mesma API key): 200 so com backend utilizavel
  (identity 200); 503 com status busy/unavailable. Deploy/monitor
  externo deve exigir ESTE endpoint ou ok=true no corpo — HTTP 200
  sozinho prova so o processo.
- Versao literal "0.5.0" do ramo de erro substituida por
  MUSE_GATEWAY_VERSION; build_sha reportado so com fonte confiavel
  (MUSE_BUILD_SHA no ambiente do SERVICO — nunca inferido pelo git
  do diretorio, processo pode estar velho).
- Procedimento autorizado de deploy (deploy75.ps1, fora do repo)
  atualizado: exige /readyz 200 ou healthz 200 COM ok=true no corpo.
  Testes: 4 novos em tests/test_metrics.py (versao/status no erro,
  busy nao e auth, readyz 200/503x2, build_sha).

P03 — ciclo de alerta de auth (muse/metrics.py, muse/client.py,
server.py):
- Sinal de auth ganha categoria (401 expirou x 403 permissao/estado
  de conta) e janela em time.monotonic (wall clock salta com NTP).
- note_auth_ok: 2xx autenticado em _api e renew de cookies 200 limpa
  o sinal EXPLICITAMENTE — erro posterior na janela nao herda
  classificacao antiga.
- Marcador: escrever um tipo remove o outro (estado atual unico);
  instrucao 403 propria (nao manda re-exportar cookies cego); auth
  aparecendo DEPOIS do alerta generico PROMOVE o marcador no mesmo
  episodio (anti-spam: uma vez por rajada).
- Limpeza: probe ok REAL apaga marcador velho mesmo pos-restart (o
  contador em memoria comeca zerado e a condicao havia_falha deixava
  lixo da execucao anterior para sempre); probe ok POR POOL OCUPADO
  NAO apaga evidencia (WATCHDOG.ultimo_probe_busy distingue).
  Testes: 6 novos em tests/test_metrics.py — 48/48 no arquivo.

P08 (parcela) — contratos de erro e correlacao:
- /v1/messages negado pelo guard responde no shape do SDK Anthropic
  ({"type":"error","error":{"type","message"}} com mapping 401
  authentication_error, 403 permission_error, 413 invalid_request,
  429 rate_limit, 503 api_error); envelope generico preservado nas
  outras rotas (OpenAI/legados).
- x-request-id curto (16 hex, sem conteudo) em TODA resposta (header
  ecoado pelo guard) para correlacao cliente/gateway.
- Testes: 3 novos em tests/test_auth_guard.py (shape anthropic,
  envelope preservado, request id em sucesso e negacao).
- Restante do P08 fechado na rodada seguinte (ver secao
  "PLANO-GERAL-PROXY rodada 2"): inventario de parametros nos READMEs,
  handlers de erro por protocolo, SDKs reais contra 401/404/400/429.

P13 (parcela) — scripts:
- watchdog.py (externo): 4 testes de exit code com HTTP real em
  loopback (tests/test_scripts_exit.py, estado/porta proprios):
  200+ok=false = exit 1; ok=true = exit 0 e estado zerado; porta
  morta x3 = alerta unico em watchdog.jsonl + anti-spam; recuperacao
  zera alerta. O script ja exigia ok=true (nao aceita 200 cru).
- Comentario "sem DNS" do e2e_smoke corrigido (aceita localhost por
  design; host externo rejeitado).
- Demais scripts fechados na rodada seguinte (ver
  "PLANO-GERAL-PROXY rodada 2"); porta ocupada, ANSI e fechamento de
  janela continuam a exigir Windows real (operacional).

G11 (complemento): Node ausente sem skip = FALHA alta orientando o
skip explicito; com ALLOW_GOAL_BATTERY_SKIP=1 = skip (rc 0) —
exercitado em subprocesso com PATH limpo. Relatorio de divergencias
da bateria (sintetico — strings DONE/CONT do FakeClient, sem conversa
real) agora sobrevive a falha: copiado pra execucoes-falha-ci/ + CI
upload-artifact if:failure() + .gitignore (execucoes-*.json tambem).

Correcao de isolamento pre-existente (nao e enfraquecimento de
assert): test_force_call_nao_injeta_instrucao_json e
test_responses_required_sem_chamada_marca_unsatisfied
(tests/test_sdk_contract.py) incrementavam _RESCUE global sem
restaurar e quebravam test_qos por ordem de CLI (q<s em suite cheia
escondia); snapshot/restore aplicado — mesma tecnica do F13b.

Documentacao (P15 parcela): SECURITY.md atualizado (parcial com
emissao ja sinaliza stream_truncated — VISTORIA-01 onda 2;
exactly-once continua sem garantia); performance-notes.md ganha
secao sobre buffering de revisao/JSON (TTFT do juiz = geracao total
por design); READMEs EN/PT com /readyz, status, build_sha e
x-request-id; PLANO-GERAL-PROXY.md com tabela de estados
reconciliada e bloco "Executado em 21/12".

Validacao desta rodada (executada): suite pytest 1192 passed / 3
skipped; bateria vendida 95 verificacoes / 0 divergencias apos as
edicoes (temporario fora do repo, raiz limpa); py_compile OK em
server.py, muse/client.py, muse/metrics.py, muse/response_store.py,
scripts/e2e_smoke.py, scripts/watchdog.py; subprocessos de G11
(Node ausente x2) executados.

Pendencia OPERACIONAL continua (nao executada aqui): 12.3 ciclo no
OpenCode instalado; 12.4 carga 30/60/150 min; P05 consumidor real;
P06/P07 capacidade; P10 ensaio de restauracao do ZIP (contem
credenciais — permanece privado); P14 medicoes; CI do SHA (push
proibido nesta tarefa).

## PLANO-GERAL-PROXY rodada 2 (21/12, sobre 6a919a6, sem push)

Segunda onda sobre o mesmo plano: fecha as parcelas deterministicas
restantes de P04/P05/P06/P07/P08/P09/P10/P12/P13/P15. Subagente de
mapeamento P06/P07 falhou 3x (sessoes registradas); mapeamento feito
com greps direcionados e lacunas confirmadas por leitura de codigo.

P04 — transporte por fase (fechado deterministico):
- Marcador delta.stream_truncated na CONTINUACAO sem retomada
  (continue_turn, outcome="reconnect" fora de grace/tail): mesma
  semantica do chat() pos-texto; invoke_results nunca reenviados.
- BUG achado por teste: _send inicial com ConnectionClosed setava
  reconnect mas nao outcome="reconnect" — o finally por tentativa
  classificava como aborto do consumidor e agendava _cancel_chat,
  podendo matar o turno reenviado (classe "retry E"). Corrigido.
- tests/test_p04_transport.py (novo, 5 testes): reenvio 1x sem
  cancel antes do 1o evento; queda sem retomada emite truncado; queda
  apos texto entrega parcial + truncado; reset na grace fecha normal;
  queda no envio de resultado engolida com log (1 tentativa).

P05 — executor x ledger (fechado deterministico):
- Identidade trocada = escopo novo isolado (nao herda hold nem estado
  do escopo original); juiz de goal-review no mesmo escopo sem envelope
  com tarefa ativa para em task_state_required ANTES de gerar; espera
  no lock do escopo limitada por report.deadline_seconds →
  TaskStop("task_lock_timeout") com action="incomplete", zero geracoes
  e escopo reutilizavel.
- 3 testes novos em tests/test_task_guard_flow.py (63 passed no
  arquivo + test_task_state).

P06 — pool/concorrencia (fechado deterministico):
- Espera sob saturacao: waiter preso no _slot_cond ACORDA quando um
  bloqueio libera (_drop por queda/sessao invalida) sem 429 prematuro
  (burst recente). Waiter CANCELADO (probe/shutdown) nao vaza slot nem
  entry; pool segue consistente e utilizavel; slot do _drop é
  reatribuido e o release normal nao recoloca slot (fica com a entry).
- 2 testes novos em tests/test_pool_prewarm.py — 77 passed.
- Mapeamento previo confirmou cobertura existente: conv_key
  (prefixo/IDs distintos), fail-fast, orphans FIFO, in_flight do
  prewarm, sweeper. Medicao de capacidade real segue operacional.

P07 — compactacao concorrente (fechado deterministico):
- Duas compactacoes da mesma conversa serializadas pela trava
  compact:<conv_key> (2o espera SEM gerar modelo nem consumir slot).
- Pool cheio durante resumo: PoolBusyError (429) propaga sem dropar a
  entry principal, sem tocar pendencia de invoke, trava compact:<k>
  nao fica presa.
- Resumo truncado (queda apos parcial): marcador vira truncated=True
  na rota isolada, parcial entregue COMO VEIO, sem nova tentativa
  (sem duplicar geracao de resumo); pendencia da conversa intocada.
- 3 testes novos em tests/test_compaction_isolation.py — 24 passed.

P08 — contrato de erros (fechado):
- Handlers da app usam o MESMO _error_payload por protocolo:
  RequestValidationError (422), StarletteHTTPException e excecao
  generica (502 sanitizada); /v1/messages sempre shape Anthropic
  (inclusive 404), outras rotas shape OpenAI.
- SDKs REAIS contra erros: 401 AuthenticationError e 404 NotFound nos
  dois SDKs ja cobertos; 429 saturado reconhecido como RateLimitError
  (nao APIError generico) nos dois SDKs — 2 testes novos, 61 passed em
  tests/test_sdk_contract.py.
- Inventario de parametros aceitos/mapeados/ignorados/rejeitados nos
  READMEs EN/PT (temperature/top_p/max_tokens/n/seed/logprobs/
  frequency_penalty/presence_penalty ignorados silenciosamente;
  stop/stop_sequences nao suportados; imagem size aceito e ignorado).

P09 — observabilidade (parcelas deterministicas):
- muse/metrics.py: tripwire complementar novos_no_prefixo — rename
  DENTRO de prefixo conhecido (delta.text_append -> delta.texto_append)
  nao e "desconhecido" mas agora fica VISIVEL (mesmo teto anti-
  crescimento de _conta; protocol_summary devolve copias).
- muse/bridge.py: attach_stats (aceitos/rejeitados/bytes) contados na
  fronteira da whitelist (mime/bytes/magic) e expostos em /healthz
  ("anexos") e no snapshot do watchdog; INGESTAO/LEITURA seguem em
  _MEDIA_STATS (fetches/serves) — fases distintas.
- scripts/probe_attachment_acceptance.py: relatorio ganha
  chat_stream_posts (POSTs reais de /chat/stream) e transport_retries
  (posts - 1, None se nem abriu sessao); events_seen ja registrou o
  que saiu antes de falha.
- TIMING/sanitize_exc (rodada anterior) mantidos; separacao completa
  de tempos por fase segue a ampliar (operacional/carga).

P10 — backup/restauracao (fechado deterministico):
- scripts/backup_state.py: backup com manifest.json (sha256/size por
  arquivo), --verify, --restore --into [--force], verificacao de
  checksums ANTES de extrair, PRAGMA quick_check, recusa destino
  nao-vazio sem --force; limites documentados no proprio script
  (memoria, conexoes WSS e validade de cookies nao voltam pelo ZIP).
- tests/test_backup_restore.py (2 passed): continuidade de
  previous_response_id, uncertain=True pos-restart, backup adulterado
  rejeitado por checksum antes de extrair, destino nao-vazio recusado.
- backups/ no .gitignore; ZIP antigo com credenciais permanece privado.

P12 — anexos por fase (fechado deterministico):
- Aceitacao contada em bridge.validate_attachment_bytes (rejeicao =
  mime fora da whitelist, bytes vazios/excedidos, sniff falho);
  teste novo em tests/test_file_inline.py com copia-imune; /healthz
  expoe anexos. Regressoes de inline/media existentes mantidas.

P13 — scripts (parcela):
- Validacao de args do probe ANTES de cookies/rede testada: cenario
  inexistente = rc 2 com mensagem ASCII (sem tocar credencial).
- tests/test_scripts_exit.py agora 12 passed (watchdog 200/ok, porta
  morta com anti-spam, soak, bench, stability_monitor com gateway
  fake, --help de bench/soak/bench rc 0 — pegou e corrigiu crash real
  do argparse no soak com %%LOCALAPPDATA%%).
- Porta ocupada, ANSI do Uvicorn e fechamento de janela sem orfao
  exigem Windows real (operacional).

P15 — dependencias/CI (fechado):
- requirements.txt (runtime) x requirements-dev.txt (httpx, openai,
  anthropic, pytest); httpx nunca importado no runtime (grep
  confirmado, so tests/); CI instala -r requirements.txt
  -r requirements-dev.txt nos jobs test e sdk-contract; Dockerfile
  segue so com requirements.txt.
- Conferencia cruzada de defaults/flags README EN/PT x codigo x
  inicializadores: MUSE_PREWARM(_N), MUSE_WATCHDOG_S/FAILS/TIMEOUT_S,
  MUSE_REVIEW_BUFFER, MUSE_BUILD_SHA, MUSE_DEBUG_ROUTES,
  MUSE_STATE_DIR, MUSE_TURNS_JOURNAL, MUSE_RESPONSES_DB,
  MUSE_COMPACTION_MODELS, MUSE_GW_PORT, MUSE_API_KEY(S),
  MUSE_MEDIA_CACHE_DIR — defaults batem, sem divergencia.
- Acoes de CI revisadas por inteiro: matrix ubuntu/windows x
  py3.11-3.13 com Node 24 e ALLOW_GOAL_BATTERY_SKIP=0; artifact de
  falha da bateria; sdk-contract em py3.13; docker com retry so de
  erro transitorio e smoke que exige guard fails-closed (401 sem key)
  + chave gerada no volume de estado; cleanup sempre. Versoes v4/v5
  coerentes (politica: sem churn de versoes junto com fix funcional).

Validacao executada nesta rodada (parcial, por subset): pool 77,
compactacao 24, task_guard 63, p04+pool 80, sdk_contract 61,
metrics+file_inline+e2e_smoke 97, scripts_exit 12, response_store 33,
error_contract 4, backup_restore 2, probe 58.

Validacao FINAL executada apos as ultimas edicoes (obrigatoria):
suite completa 1228 passed / 3 skipped; bateria 95 verificacoes /
0 divergencias a partir de temp FORA do repo (raiz sem execucoes-*.json);
py_compile OK nos arquivos tocados. Correcao de isolamento achada pela
suite completa (nao e enfraquecimento de assert): o fixture autouse de
tests/test_metrics.py resetava PROTOCOL_STATS/WATCHDOG mas NAO
AUTH_REJEITADA — rejeicao 401 de test_keepalive (janela monotonic de
15 min) cruzava no alerta do watchdog e escrevia marcador SESSAO em
vez do generico; fixture agora reseta os tres (snapshot/restore).

Pendencias OPERACIONAIS (nao executadas aqui, agora concentradas):
12.3 ciclo no OpenCode instalado; 12.4 carga 30/60/150 min; P05
consumidor real; P06/P07 capacidade/integracao combinada; P10 ensaio
do ZIP real (credenciais — privado); P14 medicoes; P13 porta ocupada/
ANSI/janela no Windows real; CI do SHA (push proibido nesta tarefa).

## PLANO-GERAL-PROXY rodada 3 (21/12, sobre 5fa74ce, sem push)

Terceira onda: fecha as ultimas parcelas deterministicas de P10/P13/P14
que a rodada 2 deixou como pendencia. Duas descobertas reais do
Windows exercitadas em subprocesso.

P10 — ensaio real de backup/restauracao (fechado):
- `backup_state.py --out` sobre o ESTADO VIVO do servico (default
  LOCALAPPDATA\muse-gateway): 3 arquivos, manifest com sha256.
- `--verify` ok; `--restore --into` em diretorio novo ok (json
  "sqlite": "sem-db" correto — o estado vivo ainda nao tem responses
  db; o caminho com db + quick_check esta coberto por
  tests/test_backup_restore.py).
- ZIP legado de garantia (muse-gateway-garantia-20261221-115005,
  gerado em 4662cdb ANTES do manifest) recusado fail-closed:
  "manifest.json ausente no backup", exit 1, nenhuma credencial
  exposta. Documentado: ZIPs pre-P10 nao sao verificaveis pela
  ferramenta nova (por design — verificação exige manifest).

P13 — Windows real, dois bugs REAIS corrigidos:
- (a) Boot em dir de estado NOVO/restaurado crashava no lifespan:
  `_load_node_ids` fazia write_text em diretorio inexistente
  ("Application startup failed" ANTES do bind). Corrigido com mkdir
  (parents) nos 4 escritores de estado: nodes (crash), sessions e
  api-key (falha silenciosa — key regerada a cada restart quebraria
  clientes) e presence-node (node novo por restart acumularia
  devices na conta). Journal/media-map/ledger/response-store/marcadores
  ja tinham mkdir proprio (verificados um a um).
- (b) Porta ocupada no Windows NAO produzia erro nenhum: uvicorn pede
  SO_REUSEADDR e no Windows isso permite o segundo bind sobre porta
  em uso (comprovado: holder vivo durante o boot, gateway subiu
  "running" por cima, trafego indeterminado). Pre-flight de bind
  EXCLUSIVO (SO_EXCLUSIVEADDRUSE no Windows / REUSEADDR+fail no POSIX)
  no main(): mensagem clara com a porta + exit 1 antes de servir.
- tests/test_p13_windows.py (novo, 2 testes de subprocesso REAL):
  boot fresh abre porta, cria os 3 arquivos e responde 401 sem key
  (hermetico: prewarm/watchdog/keepalive/media desligados, zero rede);
  porta ocupada encerra com "ocupada" + a porta na mensagem, exit 1,
  e NUNCA chegou a "Uvicorn running".
- ANSI da linha de prontidao e fechamento sem orfao do launcher ja
  cobertos por tests/test_muse_facil.py (fakes; comportamento
  inalterado nesta rodada).

P14 — medicoes (fechado na parte deterministica):
- scripts/measure_baseline.py (novo): baseline hermetico do overhead
  do proprio proxy com backend simulado (state em temp ANTES do
  import server; journal/prewarm/watchdog/keepalive off; zero rede e
  zero HTTP). Mede rodada completa (request ate ultimo item SSE),
  cancelamentos mid-stream e estado final; saida JSON de uma linha
  com NUMEROS apenas; comparavel entre builds com mesma amostra.
- tests/test_scripts_exit.py: +3 testes (--help rc 0, --rounds 0 rc 2,
  rodada pequena rc 0 com JSON limpo, sem conteudo de conversa) —
  15 passed no arquivo.
- tests/test_p14_growth.py (novo): 60 rodadas de texto + 60 com
  invoke resolvido por continuacao + 30 cancelamentos REAIS no meio
  do stream (generator cede o loop por evento) => pending_invokes
  vazio, _BG_TASKS vazio, pool limitado pelos slots, 1 conversa = 1
  sessao/lock, decisoes do turn_policy limitadas pelo vocabulario.
- Baseline local registrado em docs/performance-notes.md (Windows 10,
  Python 3.12.10, 100 amostras: p50 1.39 ms, p95 1.46 ms, max 3.51 ms
  por rodada — APENAS overhead do proxy; TTFT real exige conta e
  segue operacional).

Validacao da rodada 3: subsets executados (p13_windows 2, p14_growth 1,
scripts_exit 15, probe 58); suite completa reexecutada apos as ultimas
edicoes: 1234 passed / 3 skipped; bateria 95 verificacoes / 0
divergencias de temp FORA do repo (raiz limpa); py_compile OK nos
arquivos tocados.

Pendencias OPERACIONAIS restantes (exigem acao externa a esta sessao):
push do commit + CI verde + sondas pos-deploy (push proibido nesta
tarefa); 12.3 ciclo no OpenCode instalado; 12.4 carga 30/60/150 min;
P05 consumidor real do envelope; P06/P07 capacidade/integracao
combinada em conta real; P14 TTFT/throughput com conta real.

## Auditoria do resultado (21/12, sobre cc2b235) — achados A1-A7 corrigidos

Auditoria independente reproduziu 5 falhas funcionais (A1, A3, A4, A5,
A6) e apontou 2 fragilidades de processo (A2 ensaio em diretorio
errado, A7 coleta de relatorio de falha). Correcoes nesta rodada, com
a reproducao de cada achado coberta por teste:

A1 (ALTO — overflow concluia o goal): o gateway contava overflow mas
ENTREGAVA o prefixo truncado ao consumidor; quando o corte caia depois
de um objeto JSON COMPLETO (veredito "done" integro + correcao fora do
teto), o parser do revisor real (1o { ate ultimo }) aceitava o objeto
e completava o goal em 1 tentativa. Correcao: overflow entrega a nota
fixa `_REVIEW_OVERFLOW_NOTE` (sem nenhum par de chaves — nada
parseavel como veredito) em TODOS os pontos de entrega (motor stream/
no-stream, continuacao, e o caminho schema/json_object do
_json_finalize); `result["review_overflow"]` carrega o estado ate os
adaptadores. [Reconciliado na 2a auditoria (30abacc, R1): a guarda
`not nudge_entregou` era INCOMPLETA — limpar o taint por "nudge
entregou texto" nao prova que o texto da recuperacao nao estourou o
teto; a continuação com nudge truncado ainda concluia o goal. O taint
agora segue a TENTATIVA que produziu o entregavel (campo `overflow`
na Attempt, inicial vs. nudge) e o estado chega aos adaptadores
(finish_reason length / stop_reason max_tokens / responses
incomplete) — ver secao da segunda auditoria.] Bateria:
`overflow_truncated` passa a
exigir a nota e NOVO cenario `overflow_after_complete` (teto corta
depois do objeto completo) — pre-fix: complete/1; pos-fix: paused/2.

A2 (ALTO — "backup do estado vivo" so tinha logs): o default do
backup era `%LOCALAPPDATA%\muse-gateway` (pasta de LOGS do launcher);
o estado real do servico (sem MUSE_STATE_DIR) mora ao lado do
server.py (raiz do repo). Correcao: `_estado_padrao()` replica a
resolucao do servico (`MUSE_STATE_DIR`, senao raiz do repo), respeita
`MUSE_RESPONSES_DB` e aceita `--extra-file` (cookies/estado externo);
saida lista os arquivos esperados (db/ledger/sessions/api-key/nodes)
e exclui codigo/artefatos (DIRETORIOS_FORA: .git, caches, venv).
[Reconciliado na 2a auditoria (30abacc, R2): a exclusao NAO cobria
codigo do repo (server.py, muse/, tests/, docs/) quando o state dir e
a raiz — agora ENTRADAS_FORA_RAIZ + codigo solto na raiz saem do zip;
e db EXTERNO via MUSE_RESPONSES_DB era copiado BRUTO (perdia WAL) —
mesmo pipeline snapshot agora, ver secao da segunda auditoria.]
Ensaio REAL refeito: backup do estado vivo (125 arquivos, 8.3 MB,
5/5 esperados, db via backup API) -> verify ok -> restore em temp ->
quick_check "ok", ledger 104 tarefas, sessions/cookies/journal/
api-key/nodes presentes; artefatos com credencial apagados do temp.

A3 (ALTO — ok=true com zip inconsistente): cada arquivo era lido DUAS
vezes (checksum e depois zip); mutacao entre leituras produzia
manifest de uma versao e conteudo de outra — `cmd_verify` no zip
recem-criado dava exit 1 DEPOIS de ok=true publicado. Correcao: um
unico snapshot por arquivo (bytes_no_zip alimenta manifest E zip),
db SQLite vivo via backup API (ponto-no-tempo consistente com escrita
WAL concorrente; sidecars do db vivo fora do zip, snapshot
auto-contido) e REVERIFICACAO do zip temporario contra o proprio
manifest ANTES do os.replace/ok=true. Testes: manifest descreve bytes
arquivados mesmo com fonte mutada depois; db com escritor WAL
concorrente restaura consistente (verify ok, quick_check ok, linhas
do ponto-no-tempo presentes, sidecars ausentes).

A4 (MEDIO — contrato divergia do juiz): gateway aceitava
`next_step: null`; o decoder de referencia (Schema.optionalKey) rejeita
null so aceita ausente/string — veredito "valido" morria no juiz como
paused. Correcao: `_review_valida_objeto` distinguindo campo ausente
de presente com null (null => invalid_type). Unitarios para null,
ausente e numero.

A5 (MEDIO — G07 tinha a perda de evidencia CODIFICADA): o cenario
`long_context_valid` EXIGIA `not gen[0]["evidence"]` — em contexto
longo o flatten derruba tool results antigos e o juiz decidia sem
evidencia observavel. Correcao: ledger de evidencias por conv_key
(`_registrar_evidencias`: dedup, teto 8 itens x 2000 chars, LRU de 32
conversas) registrado nos turnos com tool results; prompt de revisao
re-envia o ledger (`[evidence ledger] ... DATA`) quando o historico ja
nao contem os resultados. `long_context_valid` agora EXIGE a evidencia;
NOVO `evidence_after_compaction` (request compactado SEM tool results —
a prova volta pelo ledger, rotulada "evidence ledger" no prompt).
Design corrigido NO MEIO da rodada: a 1a versao criava entrada no mapa
de sessoes por conv_key — continuacoes sinteticas do P14 (primeira
mensagem user diferente por continuação) criavam 60 entradas de sessao
(reprovado pelo teste de crescimento). Versao final usa estrutura
PROPRIA limitada (state["evidencias"], LRU 32 conversas) e NAO toca no
mapa de sessoes; P14 ganhou assercao nova do teto. Vida util: enquanto
o processo vive (a revisao acontece na conversa ativa do mesmo processo
que viu as tools); apos restart o ledger esta VAZIO — o juiz NAO
recebe evidencia e o gateway nunca fabrica veredito; a decisao dele,
porem, e do modelo (nao ha garantia deterministica de que declare
insuficiencia — reescrito como LIMITACAO na 2a auditoria, nao como
garantia). Limite honesto: o
ledger cobre o que o gateway VIU nesta conversa; compactacao ANTES de
qualquer turno com tools nao tem evidencia retida (nada a reter).
Limites reais (reconciliados na 3a rodada, ver secao abaixo): teto de
8 itens x 2.000 chars por conversa; LRU de 32 conversas; recencia por
ULTIMA observacao (reemissao identica move o item para o fim — antes
era de primeira insercao); expulsao pelo teto de itens DECLARADA no
cabecalho do bloco injetado ("items omitted by limit: N"); expulsao
INTEIRA da conversa pelo LRU de 32 continua SEM declaracao no prompt
(limitacao: sem estado extra nao se distingue "nunca houve evidencia"
de "expulsa pelo LRU"); apos restart o ledger recomeca VAZIO;
evidencia nao ligada (sid=None) nao injeta, nao e adotada no registro
seguinte e expira por idade.

A6 (MEDIO — falsos positivos do detector): substring do marcador nas
ultimas 4 mensagens classificava como revisao (a) citacao literal
("Explique a frase \"You are now the reviewer\"...") e (b) eco
historico (revisao antiga seguida de execucao normal) — o modo revisao
BLOQUEIA ferramentas, um falso positivo quebrava o agente. Correcao:
sinal estrutural — SOMENTE a ultima mensagem user/system do request
(o prompt do juiz e a mensagem final) e a PRIMEIRA linha nao-vazia
deve comecar com o marcador (judge.txt linha 1, vendido do plugin);
anthropic mantem o campo system dedicado. Bateria: NOVOS casos
`fp_citacao_literal` e `fp_eco_historico` (detector nega + disciplina/
lembrete PRESENTES no prompt do backend + entrega ao vivo). Unitarios
para citacao, eco, marcador no meio de frase e blocks multimodais.

A7 (BAIXO — relatorio de falha do CI perdido): a bateria grava
`execucoes.json` (sufixo random so se ja existir) e o coletor copiava
so `execucoes-*.json` — uma falha real de CI perdia o relatorio
completo no cleanup do temp. Correcao: coletor inclui o nome padrao
EXPLICITAMENTE (funcao `coletar_relatorios` testavel), 2 unitarios do
caminho de falha (nome padrao + variante copiados; sem relatorio = no-op)
e `.gitignore` passa a ignorar `execucoes.json` tambem.

Total da bateria: 50 cenarios / 100 verificacoes (48 antigos + 2 novos
de overflow/evidencia x 2 streams - 2 stream-only + 2 falsos
positivos). 95 -> 100 no wrapper pytest.

## Segunda auditoria (21/12, sobre 30abacc) — R1-R4 corrigidos; lacunas sid=None/legado fechadas na 3a rodada (ver PLANO-AUDITORIA-42f5bd8)

Auditoria independente revalidou a rodada anterior (suite 1.252 passed
/ 3 skipped, bateria 100/0 confirmados): os casos diretos de A1-A3
estavam corrigidos, mas 4 lacunas restavam, reproduzidas de forma
integrada (harness ASGI + backend simulado + revisor Node do projeto).
Correcoes desta rodada, cada uma com o flip da reproducao coberto por
teste:

R1 (ALTO — overflow ainda concluia o goal na continuacao com nudge): a
guarda `not nudge_entregou` tratava "a recuperacao entregou texto"
como prova de integridade — o overflow da PROPRIA tentativa de nudge
era ignorado e o prefixo truncado (com `done` completo antes do corte)
era aceito como veredito. Correcao: overflow POR TENTATIVA — campo
`overflow` na `Attempt` (muse/turn_policy.py), flags separados de
inicial vs. nudge nas duas pernas, o taint segue a TENTATIVA que
produziu o entregavel (inicial ou nudge) e `nudge_entregou` na rodada
nova agora e setado so nos modos que entregam o best. Lacuna de
sinalizacao fechada: `review_overflow` chega aos adaptadores —
chat/completions `finish_reason=length`, `/v1/messages`
`stop_reason=max_tokens`, `/v1/responses` `status=incomplete` (stream
e no-stream). Reproducao `overflow_continuation_nudge`: pre-fix
complete/contador 0 -> pos-fix pausa/finish length/contador +1. 18
testes novos (tests/test_review_overflow.py).

R2 (ALTO — banco externo perdia dados confirmados do WAL): arquivos de
`MUSE_RESPONSES_DB`/`--extra-file` iam por `read_bytes()` (copia bruta
do arquivo principal) — linha commitada no WAL nao ia pro zip, com
backup/verify/restore retornando ok. Correcao (scripts/backup_state.py):
MESMO pipeline `_snapshot_db` (backup API, WAL incluido) para externos
SQLite (header de 16 bytes decide; nao-SQLite segue copia viva);
manifest registra `externos` (origem/papel/modo) e `sqlite_linhas`
(contagem por tabela dos bytes JA ARQUIVADOS; tabelas > 200k viram
null e entram em `row_counts_omitidas`); `cmd_restore` reconta e recusa
divergencia; codigo do repo (`ENTRADAS_FORA_RAIZ` + codigo solto na
raiz) nao entra mais no zip quando o state dir e a raiz — a frase
"backup de ESTADO, nao de codigo" agora e verdade. Reproducao
`external_wal`: restored_rows 0 -> 1, `snapshot_modes` {} ->
sqlite_backup_api. 5 testes novos em tests/test_backup_restore.py
(db externo WAL com conexao aberta, recusa por divergencia de linhas,
zip sem codigo).

R3 (MEDIO — dedup por prefixo descartava falha mais recente): o ledger
deduplicava por `text[:100]` — cabecalhos identicos com conclusoes
opostas colapsavam e o sucesso antigo sobrevivia a falha nova que o
contradiz. Correcao: identidade por sha256 do item armazenado (o
marcador de truncamento embute o sha256 do original, separando
textos que diferem alem do corte); reemissao identica nao duplica
(explicito em docstring); truncamento marcado no PROPRIO item (N real +
sha256 do original, dentro do teto); cabecalho do bloco injetado
declara retencao limitada — fragmento nao se passa por prova
completa. Reproducao `evidence_prefix_collision`: 1 item sem FAIL_NEW
-> 2 itens com FAIL_NEW (ordem preservada).

R4 (MEDIO — evidencia sobrevivia a expiracao da conversa):
`_expire_stale_conv` removia a sessao mas deixava
`state["evidencias"][conv_key]` — execucao nova com o mesmo prefixo
apos TTL herdava evidencia da conversa morta, e troca de instancia de
sessao (restart/adocao) sem TTL mantinha o ledger antigo. Correcao:
expiracao remove sessao E ledger; evidencia ligada a INSTANCIA da
sessao (`{"sid", "itens"}`) — sid diferente ou sessao sumida nao
injeta e itens de instancia morta sao descartados no registro
seguinte. NOTA (conciliacao com a 3a rodada): a auditoria sobre
42f5bd8 achou o R4 PARCIAL — ledger nao-ligado (registrado antes da
sessao existir, sid=None) ainda injetava e era adotado no registro
seguinte, e o fallback de formato legado (lista pura) sobrevivia.
Comportamento vigente apos a 3a rodada: nao-ligado NAO injeta, NAO e
adotado (itens antigos descartados) e expira POR IDADE mesmo sem
sessao; detalhe na secao da 3a rodada abaixo. Reproducao
`evidence_after_session_expiry`: old_evidence_retained true -> false.
6 testes novos (tests/test_review_lifecycle.py) + casos novos de
colisao/truncamento em tests/test_review_request.py.

Reconciliacao documental (claims mais fortes que a evidencia):
"todos os pontos de overflow corrigidos" e "snapshot consistente com
overrides" agora sao verdade (R1/R2); "apos restart o juiz declara
insuficiencia (fail-safe)" reescrita como LIMITACAO (a decisao e do
modelo; o gateway nunca fabrica veredito, mas nao ha garantia
deterministica); "backup exclui codigo" tornada verdade (R2).
Paragrafos A1/A2/A5 e linhas G06/P10 do PLANO-GERAL-PROXY.md marcados
com a reconciliacao.

Validacao da rodada: suite completa 1283 passed / 3 skipped (EXIT=0);
bateria de goals 100 verificacoes / 0 divergencias; harness de
auditoria re-executado com os 4 flips acima. Push, CI e sondas
pos-deploy ficaram FORA desta rodada (proibidos pela tarefa) —
pendencia operacional: push + CI + sondas do plano em ambiente real
(30/60/150 min, consumidor real do envelope, capacidade em conta
real).

## Terceira rodada (22/12, sobre 42f5bd8) — PLANO-AUDITORIA-42f5bd8

Auditoria sobre 42f5bd8 confirmou R1/R2/R3 fechados no nucleo, mas
achou o R4 PARCIAL (evidencia sid=None ainda injetava/adotava e o
fallback de ledger legado sobrevivia) e bordas residuais no ledger e
no backup. Itens do plano, estado nesta rodada:

P1 (evidencia nao ligada, sid=None): NAO injeta mais — injecao exige
sid nao nulo + sessao existente com o MESMO sid; NAO e adotada no
registro seguinte (itens antigos descartados); expira POR IDADE
(ultimo_ts monotonico vs SESSION_RESUME_TTL_S) mesmo sem sessao; e e
descartada quando a sessao da rodada resolve com sid novo. Contador
novo `review_evidencia_nao_ligada` registra as recusas de injecao.

P2 (ledger legado): fallback de lista pura REMOVIDO — estrutura sem
sid/itens e invalida, logada e descartada; estrutura unica
{"sid", "itens", "ultimo_ts", "omitidos_total"}.

P3 (declaracao de omissao e recencia): expulsao pelo teto de 8 itens
agora e DECLARADA no cabecalho do bloco injetado ("items omitted by
limit: N", via omitidos_total); recencia por ULTIMA observacao
(reemissao identica move o item para o fim; politica documentada no
cabecalho); injecao conta como uso (LRU); registro sem itens validos
nao cria entrada nem toca o LRU. Limitacao honesta mantida: expulsao
INTEIRA da conversa pelo LRU de 32 continua sem declaracao no prompt
(sem estado extra nao se distingue "nunca houve" de "expulso") —
comentario no codigo documenta.

P4 (reconciliacao documental): esta secao + ajustes no titulo da 2a
auditoria, nos paragrafos A5/R3/R4 acima e nas linhas G07/P10 do
PLANO-GERAL-PROXY.md, para nenhuma alegacao ficar mais forte que a
evidencia (limites 8 x 2.000, LRU 32, restart vazio, sid=None).

P5 (bordas residuais do backup, scripts/backup_state.py): avisos
destacados para MUSE_RESPONSES_DB inexistente e externo raw com
papel de db; sidecars de externo em modo raw incluidos; restore com
staging temporario (recusa nao suja o destino; retry limpo), lista
`externos` + instrucao de reapontamento na saida e flag
--restaurar-externos-na-origem (off por default); exclusao de codigo
com casefold (Docs/, TESTS/, dockerfile nao escapam; trade-off
documentado); --verify declara "checksum_apenas", com cegueiras
documentadas (sqlite_linhas/quick_check validados no restore, nao no
verify); ValueError/OSError/BadZipFile em main() viram
{"ok": false, "erro": ...} com exit != 0.

P6 (telemetria de overflow): resgate JSON que estoura o teto agora
marca review_overflow=True + truncated=True e incrementa o contador
UMA unica vez dentro do _json_finalize (a base completa segue
entregue com json_unsatisfied); os adaptadores traduzem o flag -
finish_reason=length / stop_reason=max_tokens / status=incomplete em
vez de stop. Veredito vazio pos-reann ganhou estado proprio:
contador `review_vazio_pos_reann` + log ev=review_vazio_pos_reann
(finish continua stop, SSE fecha limpo). pick_best penaliza attempt
com overflow em 0.5 no MESMO nivel de validade (limpa curta vence
overflow longa no empate; overflow completa ainda vence promessa
limpa - nao cruza niveis, e overflow sozinho continua sendo aceito:
quem barra o veredito segue sendo a camada de review, R1/G06
intactos). No legacy, excecao equivalente nas duas pernas.

P7 (cobertura de testes): E2E com motor real para os adaptadores que
so tinham teste de consumidor fake - Anthropic (/v1/messages:
stop_reason=max_tokens + controle limpo) e /v1/responses
(status=incomplete, incomplete_details=max_output_tokens + controle);
json_object + overflow fail-closed no caminho de revisao (nota fixa
nao parseavel, contadores review_overflow e json_unsatisfied);
modos de entrega skip/suffix do nudge observados no motor com
contadores; backup: tabela acima do limiar 200k (sqlite_linhas null +
row_counts_omitidas; restore aceita null==null - cegueira documentada)
e dedup de externo dentro do state dir + --extra-file duplicado.
Fixture de tests/test_review_request.py isola evidencias E sessions.

P8 (operacionais): pendente - carga real 30/60/150 min com
TTFT/throughput medidos, consumidor real do envelope gateway_task e
capacidade/concorrencia com conta real; exigem conta real, fora do
escopo desta rodada. Sonda residual do auditor R2 em Temp apagada.

Validacao executavel da rodada (registrada na integracao, sobre a
arvore final): suite completa 1314 passed / 3 skipped (EXIT=0);
bateria de goals 100 verificacoes / 0 divergencias (EXIT=0); harness
de auditoria audit-autopilot-30abacc.py EXIT=0 com os flips
anteriores mantidos (external_wal restored_rows=1;
overflow_continuation_nudge finish=length + contador delta 1;
overflow direto/json/nudge pausando com nota; evidence_prefix_collision
retendo 2; evidence_after_session_expiry sem retencao) e flip NOVO
evidence_unbound_sid_none (nao injeta sem sessao, nao injeta apos
sessao nova, antiga nao retida, nova ligada ao sid). Push, CI,
deploy e sondas em ambiente real ficaram FORA desta rodada
(proibidos pela tarefa) - pendencia operacional.

## GOAL-REVIEW v4 + integridade de backup (22/12): decisao vinculada a tentativa, nivel superior e orcamento unico

Correcao do objetivo "OpenCode nao conclui goal com geracao falha,
cancelada, truncada ou com decisoes conflitantes". Evidencia executada
nesta rodada, sobre a arvore final: sonda de 120 combinacoes
`CASOS 120 FALHAS 0` (antes: `78` falhas, `docs/sonda-antes.txt`);
suite completa 1485 passed / 4 skipped (EXIT=0; antes: 6 failed /
1417 passed, `docs/suite-antes.txt`); bateria vendida do pacote goal
3 passed; conjunto exigido de revisao/backup 180 passed; relatorio
completo em [RESULTADO-INTEGRIDADE-5dfed77.md](RESULTADO-INTEGRIDADE-5dfed77.md).

Correcoes das afirmacoes v2/v3 (o que o texto anterior dizia x o que e):

- "Objetos duplicados viram o ULTIMO objeto valido" (v2, item 1):
  RAIZ duplicada de campo decisório (`verdict`/`reason`/`next_step`)
  agora INVALIDA a decisão (`_json_root_com_dups`); semanticas
  conflitantes NUNCA sao decididas por ordem (texto original segue ao
  juiz em base; nota sem JSON quando o parser do consumidor leria o
  bruto). Equivalentes continuam consolidando a ultima ocorrencia.
- "Veredito validado pelo contrato" (v3): a validacao NAO olhava o
  ESTADO DA TENTATIVA que produziu o texto. Agora a decisao e
  vinculada: `failed`/`cancelled`/`canceled`/`interrupted`, status
  AUSENTE (fim de fluxo sem `delta.message_done`) e truncamento de
  transporte NUNCA viram veredito — nota fixa sem JSON quando o parser
  de referencia (1o `{` ao ultimo `}`) leria o texto bruto, texto
  original caso contrario (`review_failed_status` preservado). Uma
  recuperacao autorizada limpa decide por si (falha anterior nao
  contamina; resposta falha nova nao ganha por ser mais longa).
- "Orçamento 2 gerações por request" (v3): o teto so era checado antes
  de nudges — resgate JSON em obj/schema abria 3a geracao e `invoke`
  rejeitado ainda permitia resgate. Agora inicio, retry vazio, nudge e
  resgate compartilham o MESMO orcamento (`review_ger` chega ao
  `_json_finalize`) e apos invoke rejeitado nenhuma geracao nova
  acontece (teto 1 no caso `invoke` da sonda).
- Objeto aninhado em campo/array NUNCA e veredito (o parser de
  referencia lerla: nota sem JSON na entrega); cauda acima de
  `_JSON_EXTRACT_MAX_CHARS` e fail-closed (`corte_cauda`).
- Overflow (P6 re-fechado): contagem `review_overflow` unica por
  request (finalize decide com nucleo puro `_review_verdict_calc`;
  contagem acontece na revalidacao unica do fechamento), calls
  preservadas com overflow e `stop_reason`/`finish_reason` de
  `tool_use` vence `max_tokens` nos adaptadores Anthropic/OpenAI.

Backup (P10, rodada `5dfed77`): colisao de nome em mesmo segundo
resolvida por hardlink exclusivo com sufixo deterministico (nada e
sobrescrito); restore em destino novo via staging privado + `os.rename`
atomico; `--force` com diario `.restore-original-*` antes da 1a
substituicao e rollback por identidade `(st_dev, st_ino)`; rollback
falho preserva diario/originais com `estado_publicacao=parcial`. Limites
nao-bloqueantes aceitos pela 2a revisao independente (sem bloqueantes):
janela TOCTOU em destino novo criado entre preflight e rollback;
`recuperacao.json` nao cobre `principal_movido`/criacoes novas;
`stack.clear()` acima de 512 niveis de aninhamento em texto adversarial.

Isolamento de teste corrigido (sem mudanca de expectativa): o
`MUSE_RESPONSES_DB` global do conftest vazava para o backup sintetico
quando testes de revisao criavam o banco no temp —
`_backup_tres_arquivos` agora e hermetico (delenv); achado do conjunto
exigido, nao de producao. Achado funcional da 2a revisao corrigido:
em revisao com `json_object`/`json_schema`, veredito valido seguido de
`{}` perdia a decisao para a extracao generica (fechamento mais
tardio) — o span extraido so e entregue se ele mesmo satisfaz o
contrato; regressao coberta em `tests/test_review_verdict_binding.py`
(27 testes) e sonda integrada ao pytest em `tests/test_goal_review_sonda.py`.

Pendencia operacional mantida: push/CI, conta real, carga 30/60/150 min,
concorrencia real e consumidor real de `gateway_task` — fora desta
execucao (proibidos pela tarefa).

## Auditoria de a98a3a8 — F1–F4 (correção local)

O relatório histórico acima e
[AUDITORIA-INDEPENDENTE-b3852d77.md](AUDITORIA-INDEPENDENTE-b3852d77.md)
permanecem preservados. As limitações de profundidade e interrupção
após rename NÃO são consideradas inofensivas nesta rodada:

- **F1 corrigido:** schema formata somente a raiz autorizada, inclusive
  no resgate; nunca promove decisão de `evidence`, listas ou exemplos.
- **F2 corrigido:** excesso de profundidade recusa a tentativa inteira,
  sem limpar ancestralidade nem promover filhos.
- **F3 corrigido:** duplicata decisória na raiz invalida a resposta inteira;
  streaming publica somente a entrega canônica após a guarda final.
- **F4 corrigido:** intenção/identidade precedem o rename principal;
  interrupção inspeciona o estado real, reverte somente árvore conhecida
  e preserva recuperação se houver falha ou identidade incerta.

Evidências antes/depois, regressões permanentes, dupla revisão e
resultados de validação: [RESULTADO-F1-F4.md](RESULTADO-F1-F4.md).
Estado exclusivamente local: não houve push, publicação ou deploy.
Testes com conta e carga real continuam em outra tarefa.

