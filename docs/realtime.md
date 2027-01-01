# Voz ao vivo, OpenCode e ditado com Voyager

[Documentação](README.md) · [Guia de instalação](pt-BR/setup.md) · [Áudio por HTTP](audio-web.md)

## Chamada direta em Python (experimental)

O Gateway usa a sessão Muse configurada e troca áudio com o serviço via
WebRTC/Opus. Não requer navegador nem chave da Meta Model API. A sinalização
ULLC é específica do serviço e pode mudar. Validado em Windows, Python 3.11,
com fala sintética. Requer conectividade UDP para o destino de mídia. Não há
fallback automático ou reenvio de admissão. Uma ligação por processo.

```powershell
# No ambiente do Gateway, além das dependências normais:
python -m pip install -r requirements-rtc.txt
$env:MUSE_NATIVE_VOICE = "1"
# Inicie o Gateway neste ambiente com a configuração usual.
# No ambiente do cliente:
python -m pip install sounddevice websockets
python scripts/native_call.py --mic --unfiltered
```

Use fones. Após `ready`, o cliente envia o microfone à Meta até Ctrl+C ou
desconexão, inclusive nas pausas. `--seconds 60` limita a duração se desejado.
A conversa pode ficar no histórico da
conta. Não habilite logs de depuração de transporte. O limiar de volume silencia
o retorno durante a fala local. Ruído pode interromper o áudio. O provedor
decide se interrompe a geração. A reprodução direta **pode incluir preâmbulos**.
Para validar o texto antes da síntese, use o modo `--reply` do ditado.

### Protocolo

`ws://127.0.0.1:18081/v1/realtime/native` usa os mesmos requisitos de loopback
e autenticação do ditado. Desativado por padrão; habilite apenas se confiar em
todos os clientes com chave. Envie `{"type":"start","encoding":"PCM_24KHZ","unfiltered":true}`
e aguarde `{"type":"ready","encoding":"PCM_24KHZ","unfiltered":true}`.
O Gateway aguarda uma pausa na saudação. Troque PCM16 mono little-endian a
24 kHz simultaneamente: envie 1.920 bytes a cada 40 ms e receba blocos de
tamanho variável. Sem limite de duração após `ready`. Envie `{"type":"cancel"}`
e aguarde `cancelled`. Em caso de erro de encerramento, confira a conta antes
de iniciar nova ligação. `native_unavailable` inclui dependências ausentes,
falha de admissão, mídia indisponível ou falha ao encerrar.

### OpenCode V2

Com a chamada direta habilitada, adicione o provedor a `providers` em
`opencode.json`. Ajuste o caminho da chave local:

```json
{
  "providers": {
    "muse-voice": {
      "name": "Muse Gateway",
      "package": "@opencode/ai/providers/openai-compatible",
      "settings": {
        "baseURL": "http://127.0.0.1:18081/v1/opencode",
        "apiKey": "{file:~/.secrets/muse-gateway-key}"
      },
      "models": {
        "muse-voice": {
          "name": "Muse Voz (direta)",
          "type": "realtime",
          "realtime": {
            "protocol": "openai-realtime",
            "transports": ["websocket"],
            "auth": "ephemeral"
          }
        }
      }
    }
  }
}
```

Selecione **Muse Voz (direta)** no modo de voz. Iniciar a chamada envia
o áudio do microfone à Meta e aceita reprodução sem filtro. Desligue ao terminar.
O OpenCode obtém uma credencial de uso único em `POST /v1/opencode/realtime/client_secrets`
e tem 60 segundos para abrir `WS /v1/opencode/realtime?model=muse-voice`.
Use um único processo. O Gateway não limita o tempo de conversa; desconexões,
falhas de mídia ou políticas do provedor podem encerrá-la.

Compatibilidade parcial com OpenAI Realtime: apenas áudio PCM16 mono a 24 kHz.
As indicações de fala são estimadas pelo volume. A chamada é independente do
chat; instruções, ferramentas, imagens e texto do projeto não são encaminhados.
Não há transcrição nem garantia de cancelamento da geração remota.

## Ditado

Por padrão, uma transcrição por conexão. O Gateway envia o áudio ao Voyager da Meta com
a sessão Muse configurada. Use apenas gravações que você pode compartilhar.
O Gateway não grava o áudio nem a transcrição. A política de retenção do
provedor é independente. A disponibilidade depende da conta e do serviço.
Não há troca automática de provedor, repetição nem retomada após desconexão.

## Exemplo em Python 3.11+

Com o Gateway rodando localmente e suas dependências instaladas:

```console
python scripts/dictation.py --wav fala.wav
python scripts/dictation.py --mic 15
```

O WAV deve ser PCM16 mono a 16 kHz. Para converter um arquivo com FFmpeg:
`ffmpeg -i entrada.mp3 -ac 1 -ar 16000 -c:a pcm_s16le fala.wav`.
O microfone exige `python -m pip install sounddevice` e permissão de captura.
`--mic 15` grava por 15 segundos após `ready`. `Ctrl+C` cancela.
Use `--port` se necessário. A chave vem de `MUSE_API_KEY` ou de um prompt
oculto. Parciais vão para stderr; só a transcrição final vai para stdout.

## Resposta falada opcional

Para reduzir a espera no Windows, instale `sounddevice` e `pywin32` no
ambiente do cliente e uma voz SAPI pt-BR. Com a candidata rodando, execute:

```console
python scripts/dictation.py --mic 30 --enter --reply-local
```

Pressione Enter no console do Windows logo após falar. `--mic 30` limita
a gravação a 30 segundos. A leitura usa a primeira voz SAPI pt-BR instalada.
O áudio de entrada segue para o Voyager e o texto final para o chat do Muse.
Apenas a síntese da resposta ocorre localmente. O cliente não troca de voz
automaticamente em caso de falha. Use `--reply` para ouvir a voz do Muse.

Para uma pergunta curta sem usar o teclado, substitua `--enter` por
`--pause-ms 480`. O detector começa a contar silêncio após três blocos
ativos em seis. Ele mede energia em blocos de 40 ms, sem distinguir voz de
ruído. `--threshold-db -42` é o padrão em dBFS. Um valor mais baixo capta sons
mais fracos. Pausas no meio da frase podem encerrar o envio antes do desejado;
para frases espaçadas experimente `--pause-ms 1200` ou prefira Enter.
Sem detecção de atividade, o limite de `--mic` continua valendo.

O modo local solicita `{"type":"start","encoding":"PCM_16KHZ","reply":"text"}`.
Depois de `final`, recebe `{"type":"reply","text":"..."}` e `{"type":"reply_done"}`.
Não há mensagens de áudio nem chamada ao sintetizador remoto nesse modo.
O chat recebe apenas uma transcrição final e uma instrução para responder
diretamente, de preferência em até oito palavras.

Com `sounddevice` instalado, `python scripts/dictation.py --mic 6 --reply`
captura seis segundos e toca a resposta nos alto-falantes. Também funciona
com `--wav fala.wav --reply`. O ditado simples continua sendo o padrão.

Para ativar, envie `{"type":"start","encoding":"PCM_16KHZ","reply":"voice"}`.
Também aceita `OGG_OPUS`. O Gateway abre uma conversa Muse por conexão
durante o ditado, inclusive se você cancelar depois. Só a transcrição final
não vazia, com até 4.000 caracteres, segue ao chat. A conversa pode aparecer
no histórico da conta. A instrução pede uma resposta curta sem ações externas.
Nenhuma ferramenta local é registrada. A instrução não garante o bloqueio
de recursos nativos do provedor.

Nesse modo, `final` encerra a transcrição. Continue lendo até receber:

1. `{"type":"reply","text":"...","encoding":"PCM_24KHZ"}` após o chat concluir.
2. Mensagens binárias de PCM16 mono little-endian, 24 kHz, sem cabeçalho.
   Reproduza conforme forem chegando. Até 4 MiB no total.
3. `{"type":"audio_done"}` para confirmar a entrega completa.

`cancel` interrompe a espera ou a reprodução futura. Em caso de erro, não
repita automaticamente: o chat pode já ter recebido a pergunta. Um trecho
de áudio já tocado não pode ser recolhido. O limite adicional para o chat
e a voz é de 90 segundos. Cada nova conexão começa sem o histórico do turno
anterior. Não há escuta contínua durante a resposta.

Para conversar por até seis turnos, use por exemplo:

```powershell
python scripts/dictation.py --mic 30 --enter --reply --turns 3
```

No console Windows, Enter durante a captura envia a fala. Durante a reprodução,
Enter silencia o restante da resposta localmente. O cliente aguarda o fim da
transmissão e reabre o microfone automaticamente no turno seguinte. Ctrl+C
encerra a conversa. Com `--pause-ms` a captura termina pela pausa.

No protocolo, acrescente `"turns":3` ao `start` com `reply` de voz ou texto.
Depois de `audio_done` ou `reply_done`, envie `{"type":"next"}` em até
120 s e aguarde outro `ready`. Cada turno revalida chave e limite de
requisições, abre outro ditado e mantém o mesmo chat. Limite total: 15 minutos.

## Protocolo experimental

Abra `ws://127.0.0.1:18081/v1/realtime` com `Authorization: Bearer <chave>`
ou `x-api-key`. Somente loopback, sem `Origin` ou parâmetros de URL.
O navegador comum não pode conectar diretamente. A rota usa protocolo
próprio e não implementa a API OpenAI Realtime.

1. Envie texto JSON `{"type":"start","encoding":"PCM_16KHZ"}` em até 10 s.
   A outra opção é `OGG_OPUS`. Aguarde `{"type":"ready","encoding":"PCM_16KHZ"}`
   com o formato solicitado antes do primeiro bloco.
2. Envie mensagens binárias no ritmo da gravação. PCM: amostras assinadas de
   16 bits little-endian, mono, 16 kHz, sem cabeçalho. Recomenda-se 3.200
   bytes por 100 ms. Opus: uma página Ogg completa por mensagem, começando
   por `OpusHead` mono e `OpusTags`, depois páginas sequenciais de até 1,1 s,
   sem pacotes que atravessem páginas. A validação é estrutural, sem conferir
   CRC ou decodificar o áudio.
3. Cada `{"type":"partial","text":"..."}` substitui a hipótese anterior.
   Leia os eventos enquanto envia áudio. Pode não haver parciais.
4. Envie `{"type":"finish"}` e aguarde `{"type":"final","text":"..."}`.
   Para descartar a sessão, envie `{"type":"cancel"}` e aguarde
   `{"type":"cancelled"}`. Cancelar não apaga áudio já enviado ao provedor.
5. A conexão fecha depois do último turno. Erros: `{"type":"error","code":"invalid_input"}`,
   `timeout` ou `dictation_unavailable`. Nunca trate um parcial como final
   em caso de erro ou fechamento inesperado.

Limites por processo: duas sessões simultâneas, sujeitas ao limite de requisições
por chave configurado. Por turno: até 180 s de áudio, 18.000 mensagens de
áudio, 5.760.000 bytes no total e 32.000 por mensagem. Antecipação de até 2 s;
15 s de inatividade; 10 s para a resposta final. Mensagens grandes demais
podem encerrar o transporte antes de qualquer evento de erro.
