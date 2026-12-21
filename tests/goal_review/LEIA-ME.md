# Por que o objetivo do OpenCode pausou?

**Reproduzimos o aviso “The goal reviewer gave no usable verdict” de duas formas.** O revisor pode receber duas respostas em texto comum ou dois conjuntos de JSON inválido. No segundo caso, a resposta de recuperação do Muse pode estar correta e ainda assim chegar misturada com um fragmento de uma tentativa anterior. O print sozinho não permite identificar qual cenário ocorreu no PC.

## O teste que separou as causas

Simulamos um pedido de revisão com uma ferramenta disponível, seguido por uma interrupção depois deste trecho.

```text
{"verdict":"continue","reason":"Ainda falta ver
```

Na recuperação, o modelo simulado gerou o objeto inteiro com uma justificativa diferente.

```json
{"verdict":"continue","reason":"Falta verificar o teste.","next_step":"Ler o resultado."}
```

O teste forneceu o mesmo par a cada pedido de revisão do caso `partial_changed`. O próprio revisor decidiu se pediria outra avaliação.

| Cenário | Sem streaming | Com streaming |
|---|---|---|
| `partial_changed` | Continuou de primeira | Pausou após duas avaliações |
| `partial_aligned` com o mesmo início nas duas respostas | Continuou de primeira | Continuou de primeira |
| `partial_schema_shared` com JSON Schema e a mesma sessão | Continuou de primeira | Continuou de primeira |
| `only_executor_error` com erro só no executor e revisão válida | Continuou | Continuou |
| `only_review_error` com duas frases de erro na revisão | Pausou | Pausou |
| `message_then_valid` com uma frase de erro e depois um veredito válido | Continuou na segunda | Continuou na segunda |
| `schema_persistent` com respostas sempre inválidas e JSON Schema | Pausou | Pausou |

Em `partial_changed` com streaming, o gateway já tinha enviado o fragmento quando a recuperação chegou. Juntou os dois com duas quebras de linha. O revisor tentou ler desde a primeira chave de abertura até a última chave de fechamento. A sequência era inválida. Na segunda avaliação aconteceu o mesmo. O objetivo pausou. Sem streaming, o gateway entregou só o objeto recuperado.

Em `partial_schema_shared`, o pedido de revisão incluiu `response_format` do tipo `json_schema`. O gateway reteve os fragmentos e enviou um objeto válido. O teste acrescentou o parâmetro explicitamente. Desconhecemos os parâmetros reais usados no PC. Quando a resposta foi sempre a mensagem de erro, as tentativas do gateway e do revisor somaram quatro gerações simuladas sem resultado útil.

## O que priorizar

- Identificar os pedidos de revisão no cliente. Testar o envio de um único objeto validado por revisão, mantendo o streaming das respostas normais do agente. Usar o esquema de `testar.py` apenas como referência para esse teste local.
- Nos registros do revisor, separar a fase da geração, a tentativa e o resultado da validação. Exemplos úteis são JSON inválido, campo ausente, só ferramenta e veredito válido. Evitar gravar conversas, cookies ou chaves.
- Limitar as tentativas em conjunto. Se uma revisão falhar, preservar o progresso do executor e evitar repetir comandos com efeitos externos.
- Tratar `ok=true` como sinal de que o processamento do gateway terminou. O teste obteve esse sinal inclusive com `phase=failed` e `phase=cancelled` quando o evento continha texto. Em `error_then_valid_52`, a mensagem de erro e um JSON válido tiveram as mesmas métricas de tamanho, fase, blocos e sucesso. Contar 52 caracteres é insuficiente para identificar o texto.

## Alcance e reprodução

Foram 42 cenários em dois modos, com 297 requisições locais à rota real `/v1/chat/completions`. As 84 verificações deram o comportamento descrito, inclusive as pausas intencionais. É um registro da versão testada. Uma correção pode mudar o resultado esperado de um caso.

- [Muse Gateway em 26c066b](https://github.com/Echiiiro453/muse-gateway/blob/26c066b75a9bdac8bc5af3ca60a869e4290523fd/server.py) carregado em memória com HTTPX e ASGI. O teste usa sessão automática, campos de conversa sintéticos e uma ferramenta fictícia. O cliente do Muse é substituído por eventos programados.
- [OpenCode v2.6.6](https://github.com/anomalyco/opencode/blob/v2.6.6/packages/core/src/plugin/goal.ts) com trechos da lógica de decisão e seus modelos de instruções. As dependências de sessão, armazenamento, Effect e Schema foram simuladas. O adaptador passa o texto recebido ao revisor. Se o HTTP falhar, o teste registra a falha e não simula as tentativas do SDK.
- Não executamos o aplicativo completo, o modelo remoto, os comandos do projeto do amigo ou uma sessão prolongada. O histórico grande é sintético. A versão instalada no PC e o conteúdo recebido naquela sessão permanecem desconhecidos.

Os resultados já estão em `resultados/resumo.csv` e `resultados/execucoes.json`. O JSON mostra a resposta do executor, a entrega ao revisor em `review` e os eventos programados em `backend`. Para conferir o problema, procure `partial_changed` com `stream` igual a `true` e compare com `partial_schema_shared`.

Para repetir, extraia o pacote e abra o terminal na pasta de `testar.py`. Use o ambiente Python do gateway com as dependências do projeto, HTTPX e Node.js 24 disponível no PATH. O ambiente de referência usou Python 3.12.16 e Node.js 24.24.0 em Linux. Exemplo para PowerShell, ajustando o caminho da cópia local do projeto.

```powershell
python .\testar.py "C:\projetos\muse-gateway"
```

O script cria um diretório temporário para o estado e grava um novo arquivo de resultados na pasta atual. Não precisa iniciar o gateway nem fornecer uma conta. A cópia do projeto é carregada como código Python, então use uma versão de confiança. O pacote inclui a licença MIT dos trechos do OpenCode em `LICENSE-OpenCode`.

---

## Nota pós-fix (GOAL-REVIEW v3, 21/12) — documento histórico

Este LEIA-ME é o documento ORIGINAL do pacote muse-testes-goal, preservado como histórico. As prioridades listadas acima foram implementadas no gateway em três rodadas (v1/v2/v3, mesmo dia):

- **"Um único objeto validado por revisão"**: entregue e SUPERADO — a validação hoje é do CONTRATO do veredito (verdict/reason/next_step, enum fechado), não apenas do parse JSON. Dois objetos equivalentes normalizam para o último; contraditórios são `ambiguous` e o texto original segue ao juiz. A tabela acima (`partial_changed` com streaming pausando) descreve o comportamento PRÉ-fix — hoje o cenário continua de primeira com o objeto único recuperado.
- **Logs por fase/tentativa/validação**: feito (`[review] ev=detected|verdict|budget`, contadores `review_requests/review_valido/review_invalido/review_overflow/review_invoke_bloqueado` no `/healthz`), sem gravar conversas.
- **Tentativas em conjunto**: orçamento REAL de 2 gerações por request (1 inicial + 1 recuperação; retry vazio, nudge e resgate consomem o mesmo teto — nudge suprimido sem saldo). Invoke emitido em revisão é BLOQUEADO e REJEITADO ao backend (`ok=false`, code `review_forbidden`) — nada com efeito externo executa.
- **`ok=true`**: segue como sinal de fim de processamento do gateway (correção de justificativa registrada no docs/PENDENCIAS.md).

A bateria vendida (`testar.py`) tem as expectativas PÓS-fix; os resultados de cada execução ficam no `execucoes-*.json` gravado no diretório corrente. Os resultados ORIGINAIS citados em `resultados/` NÃO foram incorporados a este repositório (não constam no Git) — a reprodução local regenera equivalentes. Detalhes de cada rodada: `docs/PENDENCIAS.md` (seções GOAL-REVIEW).
