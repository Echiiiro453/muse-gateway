# Backup e restore de estado

O ZIP contém credenciais e cookies quando selecionados. Mantenha-o privado;
nunca o publique. A seleção não é um snapshot completo do código-fonte:
consulte o docstring de `scripts/backup_state.py` para exclusões por nome,
diretório e sufixo. Código aninhado em diretório genérico pode entrar.

## Operações básicas

```powershell
python scripts/backup_state.py --state-dir ESTADO --out BACKUPS --label ensaio
python scripts/backup_state.py --verify BACKUP.zip
python scripts/backup_state.py --restore BACKUP.zip --into ESTADO-NOVO
```

Sem `--state-dir`, usa `MUSE_STATE_DIR` ou a raiz do repositório, como o
serviço. `MUSE_RESPONSES_DB` e `--extra-file CAMINHO` selecionam também
arquivos configurados fora desse diretório. Use `--extra-db CAMINHO`
(repetível) para declarar explicitamente o papel de banco. Extras genéricos
podem ser cookies legítimos não SQLite: modo raw, sozinho, não significa
corrupção. Deduplicar um caminho não apaga seus papéis: o manifest conserva
a associação de cada papel com o membro já incluído.

`--verify` confere o inventário, o manifest e os bytes contra seus próprios
checksums. Não autentica o autor do ZIP, não roda `quick_check` nem prova
continuidade funcional. Restore acrescenta validações SQLite/estado antes
de publicar. Contagens SQLite acima de 200.000 linhas por tabela são
omitidas (`null` e `row_counts_omitidas`), não contagens exatas.
Banco canônico ou declarado como banco é validado antes da publicação,
mesmo se tiver nome não canônico e tiver sido preservado em raw.
Se inválido, fica preservado no ZIP como evidência, mas o restore recusa
a retomada. Isso não impede restaurar um cookie raw sem papel de banco.

Os avisos das fontes ausentes ou de bancos degradados para raw viajam no
manifest. Verify e restore os reapresentam em `avisos_backup`, separados de
`avisos_operacao` da operação atual. Sidecar omitido por colisão fica visível
nos avisos e em `sidecars_colididos`.

## Cópia externa explicitamente autorizada

```powershell
python scripts/backup_state.py --restore BACKUP.zip --into ESTADO-NOVO `
  --restaurar-externo 'banco-local.db=C:\recuperacao\banco.db' --servico-parado
```

O membro precisa constar em `externos` e no inventário do ZIP. Repita
`--restaurar-externo MEMBRO=CAMINHO` para cada associação. Um arquivo
existente é recusado sem `--sobrescrever-externos`; `--force` não implica
essa autorização. Para banco externo, `--servico-parado` é uma declaração
operacional do operador, **não detecção de serviço parado**. Pare o serviço
antes e não misture principal com sidecars ativos.

**Migração:** `--restaurar-externos-na-origem` não copia mais nada: retorna
recusa com orientação para o mapeamento explícito. Nenhum valor de
`externos[].origem` é usado como destino implícito.

## Formato e publicação

Os nomes são relativos com `/`, sem `.`/`..`, componentes vazios, `\`,
drive/UNC, ADS, controles, nomes reservados Windows ou ponto/espaço final.
Colisões portáteis de caixa/Unicode, duplicatas, conflitos arquivo/diretório,
entradas ZIP não regulares e membros não inventariados são recusados. Isso
pode recusar backups antigos exóticos; não há renomeação “corretiva”.

Staging e destino são conferidos por resolução real; links, junctions e
reparse points preexistentes no caminho de publicação são recusados.
É proteção **check-then-use**, não defesa contra outro processo trocando
links simultaneamente. Execute em diretório controlado, sem escritores
concorrentes. A ferramenta não configura ACLs. Arquivos novos/substituídos
podem herdar as regras do diretório; não há promessa de restaurar permissões
da máquina que produziu o ZIP. Revise o diretório de recuperação antes de
usá-lo com credenciais reais.

Para destino novo, publica o diretório validado por rename no mesmo volume.
Para destino existente, guarda os objetos originais por rename no mesmo
volume de cada alvo e faz rollback arquivo a arquivo; assim o rollback não
reescreve através de hardlinks e preserva streams NTFS e metadados do
original. Não é atomicidade do conjunto. Consulte sempre `estado_publicacao`,
`arquivos_publicados`, `externos_restaurados`, `erro_rollback`, `limpeza` e
`erro_limpeza`; recusa de validação não equivale a falha durante publicação.
Se o próprio rollback falhar, `estado_publicacao=parcial`,
`alvos_nao_revertidos`, `originais_preservados` e `journal_recuperacao`
permitem identificar os artefatos mantidos para recuperação manual.
Não apague esses arquivos antes de recuperar o estado. Falha de limpeza
após publicação retorna `ok=false`/exit `1` com `estado_publicacao=publicado`,
não uma afirmação de que nada foi escrito.

## Exit codes

- `0`: concluído, possivelmente com avisos.
- `1`: recusa de dados/falha operacional ou dependência semântica inválida.
  Por compatibilidade, restore sem `--into` e a flag antiga também usam `1`.
- `2`: argumento inválido segundo `argparse`.

## Segurança operacional

- Prefira sempre `--into` novo e serviço parado para a retomada.
- `--force` é somente autorização para o destino principal: não autoriza
  destinos externos gravados dentro de um manifest.
- `externos[].origem` é informação histórica, não autorização de escrita.
  No restore padrão os arquivos ficam em `--into`; siga a lista e a
  instrução de reapontamento da saída.
- Snapshots da backup API SQLite são autossuficientes; não combine com
  WAL/SHM antigos. Raw com sidecars é evidência para recuperação, não
  promessa de um banco utilizável.
- Não execute serviço restaurado apontando a cookies, ledger ou banco
  ativos de outra instância.
- Memória, ledger de evidências de revisão, conexões e validade temporal
  dos cookies não são restaurados pelo ZIP.

Os contratos de caminhos, publicação, externos e exit codes desta revisão,
com suas evidências e limites, estão em
[VALIDACAO-5dfed77.md](archive/reviews/VALIDACAO-5dfed77.md). Consulte também
`python scripts/backup_state.py --help` para a CLI implementada.
