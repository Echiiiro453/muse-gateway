# Resultado F5–F6 — revisão de objetivos

## Base e reprodução

- Base: `fd7720dd60a50f84287d098c0949236c9e35072d`.
- Estado inicial: apenas `Captura de tela 2026-12-16 002439.png` não rastreada; preservada (SHA-256 `F7017D602408AA5C8D97678D4BC5D6B3E51F1D3F9C1BB38545EEB1BFAD641489`).
- Sonda original instalada em `tests/goal_review/sonda_numeros.py`; na base: `NUMEROS 60 FALHAS 42` (saída 1), com Python 3.11.18 do `.venv` e Node 24.24.0 local. Os 18 controles passaram; as 24 falhas F5 e as 18 F6 reproduziram.
- Python global 3.12.10 não contém `httpx` (`ModuleNotFoundError` na primeira tentativa); por isso os comandos de teste usam `.venv/Scripts/python.exe` (Python 3.11.18). Node global é 26.13.1; as validações da revisão selecionam `.venv/node24/node_modules/node/bin` (24.24.0) no `PATH`.

## Correção e validação

- F5: `ValueError`/`TypeError` de conversão local deixa a raiz inconclusiva e invalida a tentativa inteira, mesmo junto de outra raiz limpa; o espelho do juiz não usa essa falha como prova de recusa e entrega nota sem JSON quando o consumidor poderia aceitar o texto. Não se altera `sys.set_int_max_str_digits`, nem se executa Node no Gateway.
- F6: `parse_constant` rejeita `NaN`, `Infinity` e `-Infinity` nos parsers exclusivos da revisão, antes da contagem e da projeção do schema. Strings contendo esses nomes continuam válidas; parser genérico fora da revisão permanece intacto.
- O pytest executa a sonda 60 em subprocesso isolado com Python, caminhos absolutos, `-X int_max_str_digits=4300`, Node 24 verificado, diretório temporário e timeout. Outro teste compara texto SSE reconstruído e texto sem streaming em 15 combinações: resposta direta e recuperação após inteiro longo ou `NaN` (interna e novo pedido), contagem, `finish_reason`, chamadas do modelo e decisão do juiz (`EQUIV_SSE 15 FALHAS 0`).

Resultados finais, todos com `.venv/Scripts/python.exe`, Node 24.24.0 e respostas simuladas/estado temporário:

```text
python -B -X int_max_str_digits=4300 tests/goal_review/sonda_numeros.py .
  NUMEROS 60 FALHAS 0
python -B tests/goal_review/validar_f1_f4.py .
  REVISOES 36 FALHAS 0
  RESTORE OK vazio True retry 0
python -B tests/goal_review/sonda_integridade.py .
  CASOS 120 FALHAS 0
python -B -m pytest -q -ra -p no:cacheprovider tests
  1839 passed, 4 skipped in 149.26s
python -B -m pytest -q -ra -p no:cacheprovider tests/test_goal_review_numbers.py
  2 passed in 13.89s
```

A primeira execução da suíte completa ocorreu durante edições concorrentes de `server.py` e registrou **3 failed, 1836 passed, 4 skipped**: uma guarda de recursão e dois testes de inspeção de fonte. Os três passaram isoladamente depois que as edições terminaram; a execução integral seguinte, sem edições concorrentes, passou como acima. Nenhum teste foi removido ou relaxado.

Os quatro skips são específicos do Windows: falta permissão de symlink/schar em `tests/test_backup_security.py:234`, ACL sem modo POSIX em `tests/test_keepalive.py:751`, falta permissão de symlink em `tests/test_presence.py:117` e `tests/test_probe_attachment_acceptance.py:384`. Não houve necessidade de simulação de DNS. A revisão independente não encontrou bypass F5/F6 no parser da revisão; o parser JSON genérico fora dessa rota permanece intocado deliberadamente, conforme escopo. Não houve uso de contas reais, Node em produção, push, deploy ou publicação.

Limitação residual registrada pela revisão independente: o parser genérico fora da revisão aceita constantes não JSON (intocado pelo escopo F5/F6); raízes inválidas por `NaN` podem ser ignoradas quando há outro objeto válido, enquanto um inteiro longo inconclusivo invalida toda a tentativa (política conservadora). A ordem entre um objeto limpo e outro com inteiro longo pode produzir nota ou texto original, mas nenhum deles completa indevidamente o objetivo. Nenhuma alteração de permissões foi feita.
