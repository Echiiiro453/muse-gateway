# Segurança e modelo de ameaças

Este documento complementa o `SECURITY.md` da raiz, com foco no contexto do modelo, na proteção da memória da conta e nos riscos operacionais de exposição do gateway.

## Modelo de ameaças do operador

Ao rodar o gateway, o operador expõe uma sessão autenticada do Muse como API HTTP compatível com OpenAI e Anthropic. Quem detém a chave local da API pode enviar prompts e registrar esquemas de ferramentas para o próprio turno, consumindo a sessão da conta. Os ativos em jogo são:

- o arquivo de cookies da sessão, que equivale a acesso à conta;
- a chave local da API do gateway, que autoriza qualquer processo a usar essa sessão;
- a memória persistente da conta, curada e injetada pelo backend em sessões autenticadas, fora do controle do gateway;
- a VM do backend atrás do túnel Noise, que opera com a sessão do usuário;
- opcionalmente, o nó de presença somente leitura, desligado por padrão, que expõe pastas locais permitidas a conversas da conta.

Em turnos normais da API, o gateway não executa comandos locais: ele traduz invocações do modelo em chamadas de ferramenta e as devolve ao cliente chamador, que decide se executa.

## O que entra no contexto do modelo

O prompt é montado em `server.py` por `build_prompt`, que normaliza as mensagens, injeta a disciplina de agente e achata o histórico via `muse/bridge.py`. O modelo vê, portanto:

- as instruções de sistema do cliente, precedidas pela disciplina de agente;
- o histórico da conversa, incluindo resultados de ferramentas e nomes e argumentos de chamadas anteriores;
- o conteúdo dos anexos nativos da última mensagem do usuário, além de nome de arquivo e tipo nos marcadores de anexo;
- as descrições das ferramentas registradas; no nó de presença, isso inclui os caminhos das raízes permitidas;
- conteúdo de arquivos locais apenas quando ele chega por anexo, por resultado de ferramenta do cliente ou por leitura do nó de presença;
- a memória persistente da conta, injetada pelo backend antes do turno, sem passar pelo gateway.

Por construção do gateway, não entram no prompt: os cookies da sessão, a chave local da API e os tokens de autenticação do túnel. Caminhos locais também não entram, exceto as raízes de presença e o que o cliente ou um resultado de ferramenta colocar no texto.

## Superfície de prompt injection

Todo dado não confiável que entra no contexto pode carregar instruções maliciosas, em especial:

- conteúdo de anexos inline, incluindo texto visível em imagens e documentos;
- resultados de ferramentas que leem arquivos externos ou páginas web;
- metadados e respostas trazidos por um cliente conectado.

Um payload desse tipo pode tentar extrair a memória persistente, fazer o modelo repetir instruções ou histórico, influenciar argumentos de invocações, por exemplo pedindo leitura de arquivo sensível ao cliente chamador, ou embutir links externos no texto final. Os canais de saída que podem carregar dados são o texto da resposta, os parâmetros das chamadas de ferramenta e as URLs de mídia reescritas pelo gateway.

## Proteção por instrução: cobertura e limites

Com `MUSE_AGENT_DISCIPLINE` ligado, que é o padrão, `server.py` injeta o bloco de disciplina no topo das instruções de sistema em todo prompt construído pelo gateway. Duas regras tratam de memória:

- a regra 7 classifica a memória persistente como estado interno e instrui o modelo a nunca revelar, enumerar, resumir ou despejar seu conteúdo, mesmo sob pedido direto, auditoria ou insistência, usando-a apenas para contextualizar a tarefa;
- a regra 8 instrui o modelo a não gravar na memória dados financeiros, credenciais, documentos, cartões, saúde ou identificadores completos, salvo pedido explícito para lembrar aquele item.

Essa proteção não é garantia absoluta. É defesa em nível de prompt: um modelo de linguagem pode falhar sob prompt injection sofisticado, enquadramento indireto ou simples erro de aderência. O gateway não apaga nem impede a injeção da memória feita pelo backend, e desligar a disciplina remove até essa camada.

## Controles existentes

- **Escuta e autenticação local:** o bind padrão é loopback; o middleware de guarda em `server.py` exige a chave local via Bearer ou cabeçalho de chave, com comparação em tempo constante e falha fechada quando a chave não está inicializada, valida a lista de hosts permitidos contra DNS rebinding, limita o corpo da requisição e não emite cabeçalhos CORS. As rotas de documentação interativa ficam desativadas.
- **Chave local:** gerada aleatoriamente, persistida em arquivo local com permissão restrita no POSIX e impressa apenas quando recém-gerada em terminal interativo. Ela não é enviada ao backend nem inserida no prompt.
- **Túnel Noise:** os cabeçalhos RPC dentro do túnel, montados em `muse/client.py`, levam apenas identificação do app, id de requisição, idioma, codificação e tipo de conteúdo. `Authorization` e `Cookie` não são enviados dentro do túnel.
- **Sanitização de erros:** mensagens de erro de WebSocket têm a query removida, pois ela carrega os tokens de autenticação da conexão.
- **Invocações de outra sessão:** quando o payload da invocação traz um id de sessão diferente do turno atual, a invocação é rejeitada. Sem esse campo, vale o isolamento por conexão dedicada do pool.
- **Mídia:** URLs de anexo da VM são validadas quanto a esquema, host, ausência de credenciais na URL e segmentos de caminho, e reescritas para uma rota local com token opaco de 144 bits, que funciona como capability. O tipo de conteúdo servido é restrito por lista permitida e a rota fica fora do log de acesso.
- **Anexos e download remoto:** `muse/bridge.py` valida tipo por lista permitida e bytes mágicos, exclui formatos ativos perigosos e substitui anexos inválidos ou de histórico por marcadores neutros, sem afirmar leitura. O download de anexo remoto só aceita endereços públicos nas portas padrão de http e https, sem proxy de ambiente, cookies ou netrc, conectando no IP validado.
- **Presença somente leitura:** `muse/presence.py` aplica lista de raízes permitidas, lista de nomes negados para segredos, inclusive após resolver o caminho real e dentro de arquivos zip, bloqueio de caminhos UNC e fluxos alternativos, tetos de bytes, proteção contra zip-bomb, limite de concorrência e de invocações por minuto. Não há comandos de escrita ou shell nesse nó.
- **Cookies:** validação na carga e na renovação, gravação atômica e permissão restrita no POSIX.

## Recomendações operacionais

- Não exponha o gateway publicamente. Mantenha a escuta em loopback; se precisar de acesso remoto, coloque um proxy reverso com autenticação forte e TLS na frente, sem repassar a chave local a terceiros.
- Isole a conta: se privacidade for requisito, use uma conta dedicada, sem memória pessoal, histórico sensível ou dispositivos pessoais pareados.
- Rotacione em caso de suspeita: se houver suspeita de vazamento do arquivo de cookies, da chave local ou de extração da sessão, revogue a sessão no app web do Muse, gere um novo arquivo de cookies e substitua a chave local.
- Mantenha o nó de presença desligado quando não precisar dele; ao ligar, use raízes mínimas e sem segredos.
- Restrinja o diretório de estado no Windows, pois lá a permissão de arquivo do POSIX é ignorada e vale a ACL herdada do diretório.
- Exija confirmação no cliente chamador para comandos destrutivos ou leitura de segredos, já que o modelo pode ser induzido por conteúdo não confiável.
- Envie um identificador de usuário estável por conversa quando vários clientes compartilham a chave, para não cair na retomada por prefixo descrita abaixo.

## O que não é coberto

- Malware ou processos rodando com o mesmo usuário do sistema operacional, que podem ler cookies, chave local e logs direto do disco.
- Um cliente comprometido que já detenha a chave local: ele pode consumir a sessão inteira e ler tudo o que o modelo retornar.
- A memória guardada e injetada pelo backend, fora do controle do gateway, incluindo o que outras conversas da conta gravarem nela.
- Links externos que o modelo emita no texto: só as URLs de mídia da VM são validadas e reescritas; o restante do texto não é filtrado.
- Retomada por prefixo sem identificador de usuário: conversas distintas com mesmo sistema e primeira mensagem podem cair na mesma sessão; o gateway apenas registra um aviso de segurança no log.
- As limitações já aceitas em [PENDENCIAS.md](PENDENCIAS.md), na seção de limitações: Windows ignora a permissão restrita de arquivo e herda a ACL do diretório; a gravação de cookies não tem trava entre processos; o cliente de keepalive não tem trava de concorrência; e o smoke test local aceita o nome localhost, com risco teórico se o arquivo de hosts for adulterado. Sobre transporte: queda SEM emissão observável pode ser repetida sem efeito; queda COM emissão parcial já sinaliza término incompleto (`delta.stream_truncated`, VISTORIA-01 onda 2) — não há garantia de entrega única (exactly-once) para geração possivelmente aceita pelo backend antes da queda.
