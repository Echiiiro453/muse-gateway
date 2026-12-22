# Auditoria independente da rodada b3852d77

Data: 22/12/2026. Export analisado:
`C:\Users\andrey\Downloads\autopilot-b3852d77-5e36-4189-b3f1-86d5aca4c852.md`.

## Veredito

**A rodada tem progresso verificável, mas não fecha a integridade do
goal-review nem a recuperação do restore.** Foram reproduzidos quatro
achados, inclusive conclusões indevidas do juiz de referência.

A suíte verde e a sonda original são confirmadas. Elas não cobrem as
combinações adicionais abaixo. O relatório da rodada classifica o
estouro de profundidade como limitação não bloqueante; a reprodução
mostra que ele viola diretamente o requisito de decisão só na raiz.

## Identidade da árvore auditada

- HEAD: `5dfed77375689835f92c9491744b710463ac3591`.
- Alterações da rodada estão na working tree, sem commit.
- Python 3.12.10; Node v26.13.1; Windows.
- SHA-256 de `server.py`:
  `341c0e8b4c36b8152198cf520b1bc5f4cce5f7a9efe901f5b7e39bf4fcc11696`.
- SHA-256 de `scripts/backup_state.py`:
  `96f4f04bb955c6d05900f210ea4b9d28fa979e30f64a8db9594e13ce50e265f5`.
- PNG preexistente preservado; hash igual ao registrado na validação da
  rodada: `F7017D602408AA5C8D97678D4BC5D6B3E51F1D3F9C1BB38545EEB1BFAD641489`.

## Validação executada

Comando, a partir da raiz de `muse-gateway`:

```powershell
& '..\.venv\Scripts\python.exe' -B -m pytest -q -ra -p no:cacheprovider tests
```

Resultado conferido: **1485 passed, 4 skipped**, em 120,59 segundos.
Os quatro skips são de capacidade do Windows (symlink/ACL POSIX).

Essa execução inclui:

- `test_goal_review_sonda.py`: subprocesso isolado, exit 0 e última
  linha obrigatoriamente `CASOS 120 FALHAS 0`.
- `test_goal_review_package.py`: bateria original, exit 0,
  `100 verificacoes confirmadas` e `0 divergencias`.
- Testes de vínculo do veredito, orçamento, overflow, ciclo de vida,
  compactação, ensaio de sessões e backup/restore.

A sonda no disco também foi comparada ao código do anexo do export:
conteúdo idêntico após normalização de quebras de linha e espaços nas
extremidades. `git diff --check` não apontou erros de whitespace.

Os números anteriores à rodada são evidência histórica do export, não
uma nova execução desta auditoria.

## F1 — Schema pode trocar a decisão da raiz por uma decisão aninhada

**Prioridade alta.** Local: `server.py:3793-3816`, com extração em
`server.py:3446-3483`.

Reprodução: objeto válido `CONT` da bateria na raiz, acrescido do campo
`evidence` contendo o objeto `DONE`. Usar o `json_schema` da bateria,
que restringe os campos.

- Sem `response_format` e com `json_object`: juiz retorna `continue`.
- Com `json_schema`, tanto stream quanto não stream: juiz retorna
  **`complete`**, em uma geração, com `review_valido` incrementado.

A validação de revisão reconhece o objeto da raiz, mas o finalizador
aceita a extração genérica se ela tiver um contrato de veredito válido.
Não exige que seja o mesmo veredito/span autorizado. O objeto interno
satisfaz o schema e substitui a decisão da raiz.

Aceite da correção: schema não pode promover conteúdo aninhado nem
transformar `continue` da raiz em `done`; a entrega deve permanecer
vinculada ao candidato autorizado pela revisão.

## F2 — Limite de profundidade promove objeto interno à raiz

**Prioridade alta.** Local: `server.py:2515-2518`.

Reprodução:

```python
texto = "[" * 513 + DONE + "]" * 513
```

Nas seis combinações de formato (`base`, `json_object`, `json_schema`)
e stream ligado/desligado, o juiz retorna **`complete`**, em uma
geração, com `review_valido` incrementado. O controle com 512 arrays
retorna `paused` nas seis combinações.

`stack.clear()` perde o contexto externo ao ultrapassar 512 níveis.
O objeto seguinte passa a ser tratado como raiz.

Este problema já aparece como “limitação aceita” em
`RESULTADO-INTEGRIDADE-5dfed77.md:122-125`. A reprodução demonstra impacto
no consumidor, não apenas uma peculiaridade interna do parser.

Aceite da correção: exceder o orçamento de profundidade deve invalidar
a interpretação daquela resposta, sem permitir promoção de filhos.

## F3 — Duplicata junto de candidato válido escapa; SSE diverge

**Prioridade alta.** Locais:
`server.py:2529-2530`, `server.py:2608-2619`,
`server.py:3799-3820` e `server.py:7711-7726`.

Reproduções, com objetos `DONE` e `CONT` da bateria:

```python
a = DONE + '\n{"verdict":"done","verdict":"continue","reason":"conflito"}'
b = CONT + '\n{"verdict":"continue","verdict":"done","reason":"conflito"}'
```

| Entrada | Formato | Não stream | Stream |
|---|---|---|---|
| a | base | complete | complete |
| a | json_object / json_schema | paused | continue |
| b | base | continue | continue |
| b | json_object / json_schema | paused | complete |

O resultado esperado nestes casos de decisão duplicada/conflitante é
`paused` após as duas avaliações do juiz, sem veredito válido.

Há duas falhas relacionadas:

1. O scanner registra `campo_repetido`, mas o cálculo ignora essa
   invalidade quando também há uma semântica válida.
2. A extração genérica usa `json.loads`, que resolve duplicatas pelo
   último valor. O stream pode entregar esse candidato antes da
   revalidação final de `result["text"]`.

Na reprodução `b` com formato JSON e streaming, o juiz conclui o goal,
embora o delta de `review_valido` seja **zero**. Portanto, o contador
interno também não basta para comprovar a integridade do texto enviado.

Aceite da correção: avaliar duplicatas/conflitos antes da extração
destrutiva e usar a mesma decisão final para stream e não stream.
Preservar o contrato de ruído inofensivo (`DONE + "{}"`) separadamente.

## F4 — Restore informa rollback concluído sem desfazer o rename

**Prioridade alta para recuperação.** Local:
`scripts/backup_state.py:1687-1689`, `1742-1760` e `1780-1785`.

Reprodução isolada, com dois arquivos sintéticos: executar o rename
real do staging para o destino novo e levantar `KeyboardInterrupt`
imediatamente depois, antes de retornar ao chamador.

Resultado observado:

```text
backup_rc = 0
fault_injected = true
restore_rc = 1
estado_publicacao = "revertido"
limpeza = "ok"
arquivos_publicados = []
arquivos reais no destino = ["a.txt", "b.txt"]
nova tentativa sem force = erro "destino nao vazio"
diretorios temporarios de recuperacao restantes = nenhum
```

O flag `principal_movido` só é atualizado depois do syscall. Nesse
intervalo, a exceção é capturada, mas o rollback não reconhece que a
publicação já ocorreu e descarta o diário.

Não se trata de simular desligamento abrupto: é uma interrupção
recuperável dentro do processo, capturada pelo próprio tratamento.

Aceite da correção: reconciliar identidade/estado real do diretório
após interrupção antes e depois do rename; não anunciar `revertido`
nem descartar informação de recuperação se arquivos continuarem
publicados.

## Estado por parte do pedido

| Parte | Veredito da auditoria |
|---|---|
| A — vínculo à tentativa e estado terminal | Casos cobertos passam; nenhum novo defeito específico reproduzido nesta auditoria |
| B — raiz, duplicatas, conflitos e entrega | **Não fechado: F1, F2 e F3** |
| C — orçamento compartilhado e invoke proibido | Casos cobertos passam; nenhum novo defeito específico reproduzido nesta auditoria |
| D — compactação e sessões | Prova sintética confirmada, com limites explícitos |
| E — publicação/rollback de backup | **Parcial: F4** |

O ensaio D tem 90 turnos em três conversas, 22,5 minutos simulados,
abaixo do TTL de 45 minutos. Compactação completa que muda a chave
isola o ledger; reinício não restaura esse ledger em memória. Isso
prova os comportamentos testados, não retenção universal nem carga
real de 30/60/150 minutos.

## Evidências reproduzíveis

Diretório local: `C:\Users\andrey\AppData\Local\Temp\opencode`.

- `audit-integridade-b385.py` e `.json`: cinco entradas × seis
  combinações = 30 verificações adicionais (inclui controles);
  16 divergências. Usa ASGI real, backend simulado e juiz Node da bateria.
- `audit-backup-b385.py` e `.json`: reprodução de F4 em diretório
  temporário, sem tocar estado real.

Comandos:

```powershell
& '..\.venv\Scripts\python.exe' -B 'C:\Users\andrey\AppData\Local\Temp\opencode\audit-integridade-b385.py'
& '..\.venv\Scripts\python.exe' -B 'C:\Users\andrey\AppData\Local\Temp\opencode\audit-backup-b385.py'
```

Esses scripts são diagnósticos: seus JSONs registram as divergências;
exit 0 não significa aprovação dos casos.

Esta auditoria adicionou apenas este relatório ao repositório.
Não corrigiu o código, não fez commit/push/deploy. CI do último commit
publicado não valida as alterações atuais da working tree.
