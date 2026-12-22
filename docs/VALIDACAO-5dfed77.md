# Revisão local após `5dfed77`

## Identidade e fronteiras

- Base: `5dfed77375689835f92c9491744b710463ac3591`.
- Conferência inicial: HEAD local, `origin` consultado com `git ls-remote`
  e branch remoto `main` apontavam para essa base.
- Ambiente: Windows, Python 3.12.10, Node v26.13.1.
- Escopo: edição e validação sintética no workspace. Sem push, publicação,
  deploy, alteração de contas/permissões ou acesso a conversas reais.
- O SHA do disco não identifica o processo eventualmente em execução.
- PNG e plano não rastreados preexistentes são trabalho do usuário, fora
  do escopo de stage. SHA-256 inicial do PNG:
  `F7017D602408AA5C8D97678D4BC5D6B3E51F1D3F9C1BB38545EEB1BFAD641489`.

## Como interpretar a evidência

Resultados históricos do plano não são novas execuções. Os testes ASGI
usam motor/aplicação reais com backend simulado, sem conta Muse real.
Checksum verifica consistência com o manifest, não autenticidade do backup,
continuidade funcional do serviço ou validade temporal das credenciais.

Os resultados desta revisão serão registrados abaixo após integração.
Até esse registro, A01–A09 não estão declarados aprovados por este relatório.

### Reprodução independente na base

`tests/test_backup_review_adversarial.py` carrega, com
`MUSE_TEST_BACKUP_BASE=1`, o código de
`git show 5dfed77375689835f92c9491744b710463ac3591:scripts/backup_state.py`
em memória. Não faz checkout nem altera o código de produção para testar.

- Comando: `python -m pytest tests/test_backup_review_adversarial.py -q -ra`
  com a variável acima apenas durante o comando.
- Resultado na base: **8 failed, 1 passed**, exit **1**, **1,35 s**.
- Falhas observadas: banco canônico raw de zero bytes aceito como
  `sqlite=ok`; aliases DOS com sobrescritos, `aux` e ponto final aceitos;
  espaço final/ADS recusados incidentalmente mas com staging residual;
  membro ZIP não inventariado ignorado.
- O caso com `\` recusou na base por divergência incidental entre nomes ZIP
  e manifest; esse passe isolado não demonstrava política portátil.
- Artefato reproduzível: o próprio arquivo de testes, com bytes sintéticos
  e asserts de sentinelas internas/externas e limpeza.
- Limite: essa reprodução cobre nove casos dirigidos, não toda a matriz.

Uma décima regressão independente foi acrescentada durante a integração:
`test_raw_zip_filename_nul_is_not_silently_truncated`. O atributo
`ZipInfo.filename` esconde o sufixo após NUL, enquanto `orig_filename` o
preserva. Um header bruto `safe.txt\0hidden` era aceito como `safe.txt`.
Executado com `MUSE_TEST_BACKUP_BASE=1` e `-k raw_zip_filename_nul`:
**1 failed, 9 deselected**, exit **1**, **0,40 s**. Também falhou no primeiro
patch, evitando declarar fechamento só pelos testes do autor.

O mesmo arquivo passou a cobrir rollback com hardlink e metadados NTFS:

- `-k failed_publication` contra a base: **1 failed, 10 deselected**,
  exit **1**, **0,52 s**; o primeiro arquivo permanecia com bytes novos após
  erro na segunda publicação.
- `-k rollback_preserves_original` contra a base: **1 failed,
  12 deselected**, exit **1**, **0,34 s**, pelo mesmo motivo.
- Esses testes também verificam mtime da sentinela externa, identidade do
  hardlink não substituído, timestamp do original e, no Windows/NTFS,
  stream alternativo e atributo HIDDEN.
- A regressão de alias 8.3 testa a nova CLI de mapeamento externo; não se
  aplica à base, que ainda não tinha essa CLI. O revisor reproduziu o
  overwrite indevido no primeiro patch, hash SHA-256 do script
  `37c9b69f7f2a45b91a6481820daedccaeab725949bb3b00b9a6189c494e5599b`.

Para repetir no PowerShell sem manter a seleção da base para a suíte:

```powershell
$env:MUSE_TEST_BACKUP_BASE = '1'
try {
    python -m pytest tests/test_backup_review_adversarial.py -q -ra
    # Exit 1 e as falhas acima são esperados SOMENTE neste controle negativo.
} finally {
    Remove-Item Env:MUSE_TEST_BACKUP_BASE -ErrorAction SilentlyContinue
}
python -m pytest tests/test_backup_review_adversarial.py -q -ra
# Aqui é obrigatória a aprovação contra a implementação atual.
```

O revisor independente também acrescentou
`tests/test_review_adversarial_independent.py` antes da correção:

- Comando: `python -m pytest tests/test_review_adversarial_independent.py -q -ra`.
- Fonte então conferida sem diff de `server.py` contra a base.
- Resultado registrado pelo revisor: **4 failed**, exit **1**, **1,13 s**.
- Casos: surrogate no meio do lote e além do teto perdia os vizinhos
  válidos; quebras de linha forjavam itens/cabeçalho; reintrodução declarava
  “2 itens omitidos” apesar de um deles já estar presente.
- Artefato: regressões versionadas com estado global isolado e inspeção do
  prompt, sem conta/rede. O integrador ainda deve executar esses testes
  contra a implementação corrigida; esse resultado negativo não é aceite.

### Integração de backup e revisão independente posterior

O primeiro patch passou nos testes do autor, mas a integração encontrou
NUL em `ZipInfo.orig_filename`, rollback in-place através de hardlink e
perda de ADS/atributos/mtime. As regressões independentes foram mantidas e
passaram após correção, não relaxadas para aceitar perda.

O revisor independente encontrou ainda interrupção durante cópia de externo
que apagava os originais no cleanup (script então com SHA-256
`7e1d97e0de1599915b88c63c67f12ceaee1b0a5c0abc41d63665fb4a67edc3aa`).
Foram acrescentados testes de interrupção antes da troca, imediatamente após
o rename do original, em externo e em sidecar. O diário agora é preparado
antes do rename e identifica o objeto original; rollback verifica a
identidade/existência, não declara reversão com backup ausente. Erros
inesperados são propagados depois do rollback, não mascarados como dados
inválidos. `KeyboardInterrupt` durante publicação recebe recusa operacional.

Última execução dirigida desta integração:

```text
python -m pytest tests/test_backup_security.py tests/test_backup_review_adversarial.py -q -ra
95 passed, 1 skipped; exit 0; 7,51 s
```

O skip é criação de symlink sem privilégio no Windows. Junction real,
hardlink, ADS, atributo HIDDEN e alias 8.3 foram executados, não pulados.
Esse resultado dirigido não substitui a suíte completa final.

Limites adicionais: não há promessa de durabilidade/fsync do diário em
queda de energia ou kill abrupto. O ZIP é lido em memória, sem quotas de
descompressão; esta rodada não comprovou resistência a exaustão de recursos.

## Erratas dos planos históricos

- **Seleção de código:** exclusões são por nomes de diretório e sufixos na
  raiz, com `casefold()`, não uma classificação universal de código. Um
  `sub/server.py` em subdiretório genérico pode entrar no backup; um arquivo
  de estado `.md` na raiz pode ser excluído. Extras são seleção explícita.
- **P10 “11 testes”:** contagem histórica, não o tamanho atual nem uma prova
  de fechamento. Usar os comandos/resultados desta revisão.
- **P1/P2 anteriores:** recusar ledger global não ligado/legado continua
  necessário; isso sozinho não comprova preservar resultados do request.
- **P3 anterior:** `omitidos_total` conta eventos cumulativos de expulsão,
  não itens distintos atualmente ausentes. Reintrodução pode incrementar
  novamente o histórico. LRU inteiro exige nota de indisponibilidade.
- **P5 anterior:** uma recusa pré-publicação pode preservar o destino;
  falha no meio da publicação é uma categoria diferente. Vários
  `os.replace` não são uma transação atômica do conjunto.
- **P6/P7 anteriores:** overflow sem calls não cobre o retorno antecipado
  com calls; testes de consumidor com resultado fake não inspecionam
  necessariamente a composição final do prompt.
- **SQLite:** checksum, `quick_check`, contagem de linhas e continuidade
  funcional são garantias distintas. Acima de 200.000 linhas por tabela,
  a contagem é `null` e `row_counts_omitidas` declara a omissão;
  `null == null` não detecta variações acima do limiar.
- **Compactação:** retenção em memória exige identidade válida da
  instância e a mesma `conv_key`. Preservar a primeira mensagem user no
  teste não comprova migração quando a compactação substitui esse prefixo.
- **Raw:** cookies/extras não SQLite legítimos podem viajar normalmente
  como bytes raw. Raw de arquivo com papel de banco é evidência de
  recuperação, não promessa de banco válido para retomada.

## Limites operacionais preservados

A10 permanece fora do escopo autorizado: cliente instalado, compactação que
substitui a primeira mensagem e muda `conv_key`, conta real, concorrência
real com cancelamento, consumidor real de `gateway_task` e carga de
30/60/150 minutos. Não foram executados CI remoto, push, deploy ou sonda
contra serviço vivo nesta rodada.

Testes locais Windows não substituem execução Linux da matriz de CI.
Skips não comprovam o comportamento pulado. Revisões e testes sintéticos
não são garantia de inexistência de outros defeitos.
