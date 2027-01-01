# Arquitetura

[Documentação](../README.md) · [English](../en/architecture.md) · [Configuração](configuration.md)

O cliente envia o pedido à API local. O Gateway autentica o pedido, traduz a conversa e usa a sessão da conta para acessar o serviço remoto. As respostas e as chamadas de ferramentas voltam ao cliente.

```mermaid
flowchart LR
    C["OpenCode, Claude Code, Codex ou SDK"]
    subgraph Local["Muse Gateway · 127.0.0.1:18081"]
        A["Autenticação e validação"]
        P["Pool de conexões"]
        T["Controle do turno"]
    end
    M["Muse · serviço remoto"]
    C -->|HTTP| A
    A --> P
    P <-->|WebSocket e Noise| M
    P --> T
    T -->|JSON ou SSE| C
```

## Sessões e chamadas de ferramentas

Com `MUSE_SESSION=auto`, a chave da conversa combina as instruções de sistema, a primeira mensagem do usuário e um identificador do cliente, se houver. Envie `user` ou `metadata.user_id` estável e exclusivo por conversa. Isso evita que dois pedidos com o mesmo início retomem a mesma sessão. O mapa fica em `sessions.json`. Conversas separadas ainda compartilham permissões e memória da conta.

1. Cada vaga do pool tem um identificador persistido em `gateway-nodes.json`. O Gateway registra as ferramentas na conexão correspondente. O nó pode aparecer como dispositivo na conta.
2. O serviço roteia `client.invoke` por conexão. O Gateway rejeita IDs de sessão divergentes. O ID exato da ferramenta tem prioridade. Uma variação de maiúsculas e minúsculas só é válida se identificar uma única ferramenta permitida no pedido.
3. O Gateway devolve `tool_calls`, chamadas do Responses ou `tool_use`. O **cliente** autoriza e executa a ação. O Gateway correlaciona o resultado pelo ID da chamada e o envia pela conexão de origem.
4. Uma desconexão pode invalidar uma chamada pendente. Uma rodada nova pode usar o histórico convertido em texto. Confira o destino de uma gravação incerta antes de tentar novamente. Não há garantia de execução única.

## Recuperação de turnos

Às vezes o agente anuncia uma ação e encerra o turno. A política padrão combina instruções, eventos, estado de conclusão e evidências de ferramentas. Pode pedir até duas retomadas. Essa detecção é heurística: o Gateway não consegue recolher texto já transmitido nem comprovar por conta própria a alteração de um arquivo. O [contrato de tarefas](../TASK_STATE.md) permite que o executor informe evidências.

O modo de revisão bloqueia ferramentas, retém a resposta e valida o veredito da tentativa final, com orçamento de duas gerações. Resumos seguem uma [rota isolada](../COMPACTION.md). Mídia, restrições de permissão e prazos expirados com resultado incerto podem impedir novas tentativas.

## Mapa do código

| Caminho | Responsabilidade |
| --- | --- |
| [`server.py`](../../server.py) | FastAPI, autenticação, pool, controle de pedidos e streaming |
| [`muse/client.py`](../../muse/client.py) · [`transport.py`](../../muse/transport.py) | Sessão, eventos, RPC, [quadros protobuf](../../muse/proto.py) e [Noise](../../muse/noise.py) |
| [`bridge.py`](../../muse/bridge.py) · [`responses_bridge.py`](../../muse/responses_bridge.py) | Normalização de pedidos, anexos, ferramentas e respostas |
| [`turn_policy.py`](../../muse/turn_policy.py) · [`turn_evidence.py`](../../muse/turn_evidence.py) | Decisões de recuperação e evidências |
| [`realtime.py`](../../muse/realtime.py) · [`rtc/`](../../muse/rtc/) | Ditado e transporte da chamada direta |
| [`metrics.py`](../../muse/metrics.py) · [`scripts/`](../../scripts/) | Métricas, monitoramento, instalação e utilitários |

## Protocolo do Muse

O cliente obtém o identificador da VM em `/api/session` e um token temporário em `/api/hatch/token`. A conexão WebSocket transporta mensagens protobuf com Noise XX. O registro de `device_commands` exige uma assinatura global em `/chat/subscribe` e precisa ser renovado após reconexão.

`/chat/stream` produz eventos NDJSON, incluindo `delta.text_append` e `delta.message_done`. O cliente elimina eventos repetidos nas assinaturas global e da sessão. Depois de `/client/invoke-result`, distingue o terminal intermediário do terminal final. Os detalhes observados, incluindo a sequência de mensagens e os limites do transporte, estão nas [notas técnicas em inglês](../en/architecture.md#chat-protocol-flow).
