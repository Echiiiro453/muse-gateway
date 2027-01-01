# OpenCode V2: migrar e reverter a compactação em JSON e JSONC

Estes exemplos pressupõem que `muse/muse` já funciona no Gateway correto.
São recortes da configuração. Edite apenas os campos indicados no arquivo
ativo. Para instalar o provedor do zero, consulte o
[exemplo V2 completo](../../../opencode-v2.example.jsonc). Mantenha a V1 intacta.

1. Faça uma cópia do arquivo ativo. Confira também se há sobreposição de
   projeto ou outra configuração em `opencode.json`, `opencode.jsonc`,
   `config.json` ou `config.jsonc`. Anote o valor anterior de
   `agents.compaction.model` ou sua ausência e se o alias já existia.
2. Se outro provedor já faz os resumos, pare até decidir explicitamente
   se o Gateway pode receber esse histórico. Se o destino ou o perfil ativo
   for incerto, esclareça isso antes de editar.
3. Dentro de `providers.muse.models`, acrescente `muse-compaction` como
   irmão de `muse`, copiando os limites do modelo normal. Em
   `agents.compaction`, altere ou acrescente só o campo `model`.
   Preserve `package`, `settings`, referências de chave, demais modelos,
   agentes e provedores. Evite chaves duplicadas. O chat continua em `muse/muse`.

## JSON estrito: agente já configurado

Antes:

```json
{
  "providers": {"muse": {"models": {
    "muse": {"name": "Muse", "limit": {"context": 200000, "output": 32768}}
  }}},
  "agents": {"compaction": {"model": "muse/muse"}}
}
```

Depois:

```json
{
  "providers": {"muse": {"models": {
    "muse": {"name": "Muse", "limit": {"context": 200000, "output": 32768}},
    "muse-compaction": {"name": "Muse • somente resumo", "limit": {"context": 200000, "output": 32768}}
  }}},
  "agents": {"compaction": {"model": "muse/muse-compaction"}}
}
```

## JSONC: agente sem modelo explícito

Antes:

```jsonc
{
  "providers": {"muse": {"models": {
    // Modelo de uso diário
    "muse": {"name": "Muse", "limit": {"context": 200000, "output": 32768}}
  }}},
  "agents": {"compaction": {
    // Herdar as demais opções
  }}
}
```

Depois:

```jsonc
{
  "providers": {"muse": {"models": {
    // Modelo de uso diário
    "muse": {"name": "Muse", "limit": {"context": 200000, "output": 32768}},
    "muse-compaction": {"name": "Muse • somente resumo", "limit": {"context": 200000, "output": 32768}}
  }}},
  "agents": {"compaction": {
    // Herdar as demais opções
    "model": "muse/muse-compaction"
  }}
}
```

Confira o diff antes de recarregar o perfil. Em JSON estrito, retire
comentários e vírgulas finais de qualquer fragmento colado. Em JSONC,
preserve os comentários existentes. O arquivo `.exemplo.jsonc` gerado pelo
assistente serve para consulta e mesclagem manual.

## Reversão seletiva

1. Primeiro restaure `agents.compaction.model` ao valor anotado (`muse/muse`
   no JSON acima). Se o campo não existia, remova apenas `model`, como
   no JSONC acima. Remova objetos vazios somente se foram criados nesta
   migração. Preserve as outras opções do agente.
2. Confira se algum outro agente usa o alias. Se ele foi criado nesta
   migração e ficou sem referências, remova apenas
   `providers.muse.models["muse-compaction"]` e ajuste a vírgula anterior.
   Se o alias já existia, restaure a definição original.
3. Compare com o recorte “Antes”, mantenha as demais alterações legítimas
   e recarregue o perfil. O provedor `muse` e seu modelo de chat permanecem.
