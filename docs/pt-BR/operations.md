# Operação e monitoramento

[Documentação](../README.md) · [English](../en/operations.md) · [Configuração](configuration.md)

## Saúde do serviço

Consulte as rotas abaixo com a chave local. O cabeçalho `x-request-id` permite correlacionar erros. Proteja os logs, IDs de sessão, caminhos, dados do painel e URLs de mídia.

| Rota | O que observar |
| --- | --- |
| `GET /readyz` | `200` e `status=ready` confirmam que o serviço remoto respondeu. `503 busy` indica pool cheio. Para `503 unavailable`, verifique sessão e conectividade. |
| `GET /healthz` | HTTP `200` confirma que o processo responde. Confira `ok`, `status`, `version` e o pool. `build_sha` depende do ambiente de deploy. |
| `GET /live` · `GET /live/data` | Fase atual, tempo até o primeiro token, blocos, ferramentas e eventos. |
| `GET /metrics` | Turnos recentes, latência agregada, estimativa de consumo e limites de requisições. |
| `GET /debug/tasks` | Diagnóstico opcional de tarefas asyncio. Desativado por padrão. |

## Inicialização automática no Windows

O [inicializador](../../scripts/start_gateway.cmd) usa `MUSE_GW_PYTHON`, a `.venv` do projeto ou a `.venv` da pasta acima, nessa ordem. Grava em `%LOCALAPPDATA%\muse-gateway\gateway.log` e rotaciona o arquivo em cerca de 10 MiB. Configure `MUSE_COOKIES` no ambiente da tarefa se os cookies estiverem fora da raiz do projeto.

Confira se já existe uma tarefa com o mesmo nome. Se usar [estado externo por instância](../estado-externo.md), siga o guia do perfil. Para uma instalação padrão nova, substitua `<repo>` e `<usuario>` pelos valores locais:

```powershell
$action    = New-ScheduledTaskAction -Execute "<repo>\scripts\start_gateway.cmd" `
                                      -WorkingDirectory "<repo>"
$trigger   = New-ScheduledTaskTrigger -AtLogOn
$principal = New-ScheduledTaskPrincipal -UserId "<usuario>" -LogonType Interactive
$settings  = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
              -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) `
              -MultipleInstances IgnoreNew -RestartCount 3 `
              -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName "muse-gateway" -Action $action -Trigger $trigger `
                       -Principal $principal -Settings $settings
```

O limite de tempo zero permite manter o serviço em execução. `IgnoreNew` evita outra execução da mesma tarefa, mas não impede que outro programa tente usar a porta.

## Monitoramento

- **Interno:** `muse/metrics.py` verifica a identidade a cada 120 segundos por padrão, sem gerar conversa. Após três falhas consecutivas emite `watchdog_alerta`. Um pool ocupado não conta como falha. Ajuste os prazos nas [variáveis do serviço](configuration.md).
- **Externo:** `python scripts/watchdog.py --verbose` consulta `/healthz`, lê `ok` e encerra com código `0` ou `1`. Adicione `--chat` somente para testar uma geração real. `MUSE_GW_PORT` ajusta a porta; `MUSE_GW_BASE` substitui a URL completa. Use apenas uma origem local confiável.
- **Arquivos:** o monitor externo grava `watchdog_state.json` e `watchdog.jsonl` em `MUSE_STATE_DIR` ou `%LOCALAPPDATA%\muse-gateway`. O serviço grava `metrics_history.jsonl` e, se habilitado, `turns_journal.jsonl` no diretório de estado. O histórico de métricas rotaciona para `.old` em cerca de 5 MiB.

Para agendar a verificação externa a cada cinco minutos, ajuste os caminhos:

```powershell
$action   = New-ScheduledTaskAction -Execute "<venv>\Scripts\pythonw.exe" `
                                      -Argument '"<repo>\scripts\watchdog.py"' `
                                      -WorkingDirectory "<repo>"
$trigger  = New-ScheduledTaskTrigger -Once -At (Get-Date) `
                                       -RepetitionInterval (New-TimeSpan -Minutes 5)
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries `
              -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName "muse-gateway-watchdog" -Action $action `
                       -Trigger $trigger -Settings $settings
```

## Métricas

`GET /metrics?tail=100` retorna até 500 registros por consulta e agregados de 5 minutos e 1 hora. A janela em memória guarda os últimos mil registros. `truncado: true` indica que registros mais antigos ficaram fora do cálculo.

O evento `turn` resume duração, protocolo, primeiro token e volume. O evento `snapshot` inclui pool, recuperação, mídia, sessões, protocolo e monitoramento. Para investigar mudanças no protocolo, compare `desconhecidos` e `top_eventos` em `/healthz`. Exemplo abreviado:

```json
{
  "now": 1765936800.12,
  "tail": 100,
  "agregados": {
    "5min": {"turnos": 4, "erros": 0, "dur_ms_mediana": 6420, "dur_ms_max": 11850, "ttft_ms_mediana": 2310},
    "1h":   {"turnos": 18, "erros": 1, "dur_ms_mediana": 5900, "dur_ms_max": 19400, "ttft_ms_mediana": 2180}
  },
  "registros": [
    {"ev": "turn", "ts": 1765936790.4, "dur_ms": 6420, "ok": true, "protocol": "openai", "session": "a1b2c3d4", "turn_id": "...", "ttft_ms": 2310, "chunks": 14, "chars": 512, "phase": "done"},
    {"ev": "snapshot", "ts": 1765936740.1, "probe_ok": true, "probe_ms": 185, "erro": null, "stats": {"pool": {}, "media": {}, "protocol": {}, "watchdog": {}}}
  ]
}
```

Para medir o tempo até o primeiro token, `python scripts/bench_latency.py --rounds 5` envia cinco pedidos reais. Veja as [notas de desempenho](../performance-notes.md) e as [instruções de backup](../BACKUP-RESTORE.md).
