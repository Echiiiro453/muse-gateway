# Arquivos, voz e web

[Documentação](../README.md) · [English](../en/media.md) · [Clientes](clients.md)

## Anexos

Envie os arquivos na **última mensagem do usuário**. O Gateway encaminha os anexos e a instrução como itens nativos. Anexos anteriores viram marcadores no histórico em texto. A continuação de uma ferramenta aceita apenas texto. Para anexar outro arquivo, envie uma nova mensagem.

| Entrada | Chat / Responses | Messages |
| --- | --- | --- |
| Imagem | `image_url` / `input_image` | `image` |
| Documento | `file` / `input_file` com `file_data` ou `file_url` | `document` |
| Áudio | `input_audio` ou arquivo | `document` com o MIME de áudio |
| MP4 | `video_url` / `input_video` ou arquivo | `document` com `video/mp4` |

Limites padrão: **20 anexos por mensagem, 10 MiB por arquivo e 30 MiB no total** após decodificar. `MUSE_ATTACH_TOTAL_MAX` ajusta o total em bytes. O corpo HTTP aceita até 64 MiB, incluindo base64 e histórico. O cliente ou o provedor pode aplicar limites menores.

Formatos aceitos incluem PNG, JPEG, WebP, GIF, BMP, HEIC, AVIF, TIFF, PDF, TXT, Markdown, CSV, JSON, DOCX, XLSX e PPTX. SVG e ZIP ficam de fora. Use apenas URLs HTTP(S) públicas nas portas padrão e sem credenciais. O Gateway não oferece `/fs/upload` nem resolve `file_id` ou `file_ref` de outros serviços.

Exemplo de item no Chat Completions. Substitua `<base64>` pelos bytes codificados:

```json
{"type":"image_url","image_url":{"url":"data:image/png;base64,<base64>"}}
```

Anexos inválidos podem virar `[file unavailable: ...]` no contexto do modelo. A validação local não comprova que o provedor leu o arquivo. A [sonda opcional](../en/media.md#attachments) usa a conta real e procura marcadores exclusivos nos arquivos sintéticos.

## Áudio

O Gateway aceita WAV, MP3, M4A, Ogg Vorbis, Opus em Ogg, FLAC e AAC ADTS. Use `POST /v1/audio/transcriptions` para transcrever e `POST /v1/audio/speech` para sintetizar. Veja [corpos de requisição, formatos e limites](../audio-web.md).

## Voz ao vivo

Para conversar com áudio nos dois sentidos, consulte a [chamada direta em Python](../realtime.md#chamada-direta-em-python-experimental). Ela requer `requirements-rtc.txt`, `MUSE_NATIVE_VOICE=1` e conectividade UDP. A reprodução direta pode incluir preâmbulos. A [integração de voz no OpenCode](../realtime.md#opencode-v2) é separada da conversa de projeto.

[Protocolo WebSocket e exemplo](../realtime.md#ditado): `ws://127.0.0.1:18081/v1/realtime`
aceita PCM16 ou Ogg Opus e retorna transcrições parciais e finais via Voyager.
Aceita clientes locais sem `Origin` e envia o áudio à Meta. Use `--reply` em
`scripts/dictation.py` para ouvir uma resposta por turno. O protocolo próprio
não implementa a API OpenAI Realtime nem chamadas contínuas simultâneas.
Para reduzir a espera, use `--reply-local` com uma voz pt-BR do Windows.
Escolha `--enter` para enviar ao pressionar Enter ou `--pause-ms 480` para
encerrar automaticamente por pausa.

## MP4

Em `POST /v1/responses`, use `model: "muse"` para analisar um MP4:

```json
{"model":"muse","input":[{"role":"user","content":[
  {"type":"input_text","text":"Descreva a sequência visual."},
  {"type":"input_video","video_url":"https://example.org/clipe.mp4"}
]}]}
```

Substitua a URL pela do vídeo público ou por `data:video/mp4;base64,...`.
No Chat, use `{"type":"video_url","video_url":{"url":"..."}}`.
No Messages, use `document` com `source.type: "base64"`, `media_type: "video/mp4"`
e `data`. Também funciona como `file`/`input_file`. Limite de 10 MiB por vídeo.
O Gateway verifica o contêiner e a presença de trilha de vídeo. O ensaio real
cobriu leitura, corte e reordenação de cenas de um MP4 H.264 curto e silencioso.
Para edição, peça explicitamente a devolução do MP4 como anexo na conversa.
Áudio, outros codecs e vídeos longos
dependem do provedor. Anexos inválidos geram aviso no contexto do modelo.

## Consultas web

Para uma consulta independente, envie uma única pergunta de texto com
`model: "muse-web"` nos três protocolos. Exemplo em `/v1/responses`:

```json
{"model":"muse-web","input":"Qual é o número da rodada?","web_url":"https://api.drand.sh/public/6776197","web_quote":true}
```

- Com `web_url`, o Gateway lê uma página HTTPS pública e envia ao Muse até
  32.000 caracteres do texto extraído. Aceita HTML estático, texto simples,
  Markdown e JSON de até 1 MiB. Até três redirecionamentos HTTPS com nova
  validação de endereço em cada salto. Sem cookies, login ou JavaScript.
  O texto cita a URL solicitada. Use apenas URLs públicas sem segredos.
- `web_offset` escolhe o caractere inicial (padrão 0). `gateway_web` indica o
  host final, redirecionamentos, charset, tamanho, hashes e `truncated`.
  Para ler o próximo trecho, some `offset` e `excerpt_chars`. Cada consulta
  baixa a página novamente; confira `sha256` para detectar mudanças.
- `web_quote: true` exige uma linha `QUOTE: ` com 12 a 500 caracteres
  encontrados em uma linha do trecho, tolerando diferenças de espaços.
  Se não houver correspondência, retorna 502. `quote_verified` confirma
  a presença do trecho. A interpretação dos fatos ainda precisa de revisão.
- Sem `web_url`, o Gateway pede pesquisa ao Muse e exige uma resposta com
  link HTTPS. A pesquisa ao vivo e o conteúdo dos links não são verificados.
  `tools: [{"type":"web_search"}]` é opcional nesse alias. O Gateway não
  emite `web_search_call`. `gateway_web.citations` guarda até oito links
  HTTPS distintos de citações do Muse, com `via` igual a `resource` ou
  `presentation`. Se faltar link no texto, até três são anexados ao final.
  Cartões comuns podem priorizar uma citação existente. Sozinhos não
  contam como fonte. `presented_links` separa até três links exibidos sem
  citação correspondente. A filtragem exclui URLs com parâmetros ou fragmentos
  e alguns caminhos privados. `retrieval_verified` continua `false`: o
  Gateway não abriu essas URLs para conferir o conteúdo.
- Cada consulta abre uma sessão nova que pode ficar no histórico do Muse.
  O Gateway não registra comandos locais. A sessão usa a mesma conta e
  mantém as permissões nativas do provedor. Use apenas conteúdo público.
  Sem anexos, histórico, `previous_response_id`, ferramentas locais ou
  formato JSON obrigatório. SSE aguarda a validação e entrega o texto de uma vez.
  Resposta vazia, interrompida ou sem fonte gera HTTP 502.
- Com `web_url` apontando para HTML, `web_links: true` extrai até 100 [links visíveis da mesma origem](../audio-web.md) em `gateway_web.links` sem seguir os links.

## Mídia gerada

Quando o Muse entrega um anexo por `delta.presentation` ou `resources[]`, o Gateway converte o endereço interno em uma URL local. Imagens aparecem em Markdown, vídeos e áudios como links. No primeiro `GET /media/{token}`, o Gateway busca o conteúdo pelo túnel e guarda uma cópia em disco. **A URL é uma credencial**: o token de 144 bits permite baixar o arquivo sem a chave da API.

| Variável | Efeito |
| --- | --- |
| `MUSE_MEDIA_PROXY` | `0` desativa novas reescritas. Links emitidos continuam válidos até expirar. |
| `MUSE_MEDIA_CACHE_DIR` | Cache em `%LOCALAPPDATA%\muse-gateway\media` ou `~/muse-gateway/media`. |
| `MUSE_MEDIA_TTL_S` | Retenção padrão de 30 dias. `0` desativa a limpeza por idade. Cópias baixadas podem durar mais no cliente. |
| `MUSE_MEDIA_PUBLIC_BASE` | Altera a URL publicada e inclui o host entre os permitidos. Mantenha o serviço em loopback. |
| `MUSE_MEDIA_MAX_BYTES` | Limite de download por anexo gerado: 256 MiB por padrão. |

Use `POST /v1/images/generations` para imagens. O campo `n` aceita até dez gerações sequenciais e `response_format` aceita `url` ou `b64_json`. O modelo escolhe a resolução e ignora `size`. Vídeos e URLs presentes apenas no texto não contam como imagens geradas. Veja os [exemplos de mídia](../GUIA-SKILLS.md).
