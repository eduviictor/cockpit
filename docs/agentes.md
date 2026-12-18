# Agentes no cockpit

O cockpit mostra, numa seção própria, os agentes que você roda por fora dele: um vigia de
mensagens, um robô que confere uma fila, uma rotina agendada. Para ele, **um agente é um programa
seu que roda fora do cockpit e deixa dois arquivos**: um que o descreve (o descritor) e um que conta
o que ele fez (o estado). Opcionalmente, um terceiro, de regras, que você edita pela tela e o agente
relê.

O cockpit não roda, não liga nem desliga o agente. Só lê esses arquivos.

## O descritor

Um arquivo JSON por agente, em `~/.config/agents/<id>.json`. O `<id>` usa só letras minúsculas,
números e hífen (`edith`, `conferencia-nf`). Para usar outra pasta, defina `COCKPIT_AGENTS_DIR`
antes de subir a API você mesmo. O serviço instalado (`make service`) sempre usa
`~/.config/agents`. Mantenha essa pasta gravável só por você: quem escreve nela decide o que o
cockpit lê e edita. Sem nenhum descritor, a seção Agentes não aparece.

| Campo | Obrigatório | Padrão | O que é |
|---|---|---|---|
| `name` | sim | | Nome mostrado na tela. |
| `state` | sim | | Caminho do arquivo de estado. |
| `description` | não | `""` | Uma frase sobre o que o agente faz. |
| `rules` | não | sem regras | Caminho do arquivo de regras. Sem ele, a página Regras não edita nada. |
| `settings` | não | sem configurações | Caminho do arquivo de valores das configurações (ver "Configurações"). Sem ele, a página Configurações não aparece. |
| `settings_sections` | não | `[]` | Esquema do formulário de configurações, em blocos. |
| `rules_hint` | não | `""` | Uma linha de ajuda mostrada sob o título Regras (ex.: `Um título ## #canal por canal vigiado.`). |
| `interval_minutes` | não | `15` | De quantos em quantos minutos o agente deveria rodar (inteiro, 1 ou mais). |

Os caminhos precisam ser absolutos ou começar com `~` (a sua pasta pessoal); caminho relativo
invalida o descritor. Descritor inválido (JSON quebrado, sem `name` ou `state`, caminho ruim) é ignorado, com um aviso no log do cockpit, e não derruba os outros agentes.

```json
{
  "name": "Edith",
  "description": "Vigia o Slack do trabalho e avisa no Telegram.",
  "state": "~/.local/share/edith/state.json",
  "rules": "~/.config/edith/regras.md",
  "interval_minutes": 15
}
```

## O arquivo de estado

Um JSON que o **agente escreve** a cada rodada. Datas em ISO 8601 com fuso (`2026-12-18T09:30:00-03:00`).

| Campo | O que é |
|---|---|
| `last_run` | Quando a última rodada terminou. |
| `failing_since` | Desde quando o agente falha. `null` (ou ausente) quando está tudo bem. |
| `items` | Objeto: a chave é o id do item, o valor é o item. |

Cada item:

| Campo | Obrigatório | O que é |
|---|---|---|
| `sent_at` | sim | Quando a coisa original aconteceu (ex.: a mensagem foi enviada). |
| `alerted_at` | não | Quando o agente avisou você sobre ela. Só itens com isso são "avisos". |
| `seen_at` | não | Quando o agente viu o item, avisando ou não. |
| `author`, `place`, `link`, `summary` | não | Quem, onde, link e resumo, em texto. |
| `category` | não | Texto livre. `incident` aparece como "Incidente", em vermelho; `needs_you` como "Pedido", em âmbar; qualquer outro valor aparece como escrito, em âmbar. |

```json
{
  "last_run": "2026-12-18T09:30:00-03:00",
  "failing_since": null,
  "items": {
    "C123-1734524100": {
      "sent_at": "2026-12-18T09:15:00-03:00",
      "seen_at": "2026-12-18T09:30:00-03:00",
      "alerted_at": "2026-12-18T09:30:02-03:00",
      "author": "Maria",
      "place": "#plantao",
      "link": "https://exemplo.slack.com/archives/C123/p1734524100",
      "summary": "Fila de pagamentos parada desde as 9h.",
      "category": "incident"
    }
  }
}
```

O cockpit lê só esses campos e **ignora o resto**: guarde no mesmo arquivo o que o seu agente
precisar. Um item inválido (por exemplo, sem `sent_at`) é pulado, e os outros continuam valendo.

## Como o estado (ok, falhando, parado) é calculado

Nesta ordem:

1. **Falhando**: `failing_since` está preenchido, ou o arquivo de estado não existe ou não dá para ler.
2. **Parado**: `last_run` está ausente, ou é mais velho que 2 × `interval_minutes`.
3. **Ok**: qualquer outro caso.

Por isso o agente deve gravar `last_run` toda rodada, mesmo quando não achou nada.

Motivos comuns para aparecer "Falhando":

- `failing_since` preenchido e nunca limpo (`null`) depois que o agente voltou.
- O arquivo de estado não existe (caminho errado no descritor, agente nunca rodou), não é um
  arquivo comum ou passa de 10 MB.
- Datas sem fuso, como o `datetime.now().isoformat()` do Python (`2026-12-18T09:30:00`): ponha o
  fuso (`-03:00` ou `Z`).
- `items` que não é um objeto (por exemplo, uma lista).

"Hoje" é desde a meia-noite do relógio do computador onde o cockpit roda. A Visão geral conta
quantos itens têm `alerted_at` (avisos) e `seen_at` (vistos) de hoje; a página Avisos lista os de
hoje ou dos últimos 7 dias (desde a meia-noite de seis dias atrás), os mais novos primeiro.

## As regras

Se o descritor tem `rules`, o cockpit mostra esse arquivo na página Regras e deixa você editar.
É texto livre: o formato é o que o seu agente entender (uma lista de palavras a ignorar, um
prompt, o que for). O agente **relê o arquivo a cada rodada**, então a mudança vale na próxima.

- O arquivo é lido e sobrescrito como está, com as suas permissões de usuário, e o texto aparece
  para quem abrir o cockpit (também no celular, pela tailnet). Aponte para um arquivo só do agente,
  nunca para configuração de shell, chaves ou outro arquivo seu.
- Link simbólico é seguido: o link continua e o destino recebe o texto. As permissões do arquivo
  são mantidas (um arquivo novo nasce só seu, `600`).
- Se o arquivo não puder ser lido (não é arquivo comum, sem permissão, não é UTF-8 ou passa de
  20 KB), a página Regras mostra um erro e não deixa editar, para não sobrescrever o arquivo.
- Se o arquivo ainda não existe, a página abre vazia e a pasta é criada ao salvar.
- O limite é 20 KB.
- Salvar substitui o arquivo inteiro; se duas pessoas editarem ao mesmo tempo, a última vence.

## Configurações

Se o descritor tem `settings`, cada agente ganha a página **Configurações**. O cockpit monta o
formulário a partir do esquema `settings_sections` do descritor e não sabe o que cada campo
significa: grava os valores num arquivo JSON, que o agente **relê a cada rodada**. A página Regras
continua para orientação em texto livre.

O esquema é uma lista de **blocos**; cada bloco tem campos.

| Campo do bloco | Obrigatório | O que é |
|---|---|---|
| `key` | sim | Identificador do bloco: `^[a-z][a-z0-9_]{0,39}$`, único entre os blocos. |
| `title` | sim | Título mostrado na tela. |
| `help` | não | Uma linha de ajuda sob o título. |
| `source` | não | `true` = **bloco de fonte**: ganha um liga/desliga no topo, guardado como `enabled`. Nesse bloco, `enabled` é reservado e não pode ser chave de campo. |
| `fields` | sim | Lista de campos. |

Cada campo tem `key` (mesma regra, única dentro do bloco), `label` (obrigatório), `help` (opcional),
`type` e, se quiser, `"optional": true` (o valor pode ser `null`). Tipos e a forma do valor:

| `type` | Valor | Extra no campo | Exemplo do valor |
|---|---|---|---|
| `text` | texto, até 200 caracteres | | `"Caixa de entrada"` |
| `longtext` | texto, até 4000 caracteres | | `"Avisa só quando for cobrança."` |
| `number` | número | `min`, `max` opcionais | `2.5` |
| `toggle` | `true` ou `false` | | `true` |
| `choice` | um dos `options[].value` | `options: [{"value", "label"}]` | `"daily"` |
| `multi` | lista de `options[].value`, sem repetir | `options` | `["unread", "starred"]` |
| `tags` | lista de textos (cada um até 100 caracteres, até 50) | | `["Banco", "Fisco"]` |
| `time_window` | `{"start": "HH:MM", "end": "HH:MM"}`; fim menor ou igual ao início atravessa a meia-noite | | `{"start": "22:00", "end": "07:00"}` |
| `weekdays` | lista de `mon`, `tue`, `wed`, `thu`, `fri`, `sat`, `sun`, sem repetir | | `["mon", "fri"]` |
| `list` | lista (até 100) de objetos com as chaves de `item` | `item`: lista de campos, sem `list` dentro | `[{"folder": "Contas", "rule": "..."}]` |

`choice` e `multi` exigem `options`; `list` exige `item`. Esquema inválido (chave fora do padrão ou
repetida, tipo desconhecido, `options` ou `item` faltando, `list` dentro de `list`) invalida o
descritor: ele é ignorado, com aviso no log, como qualquer descritor inválido.

### O arquivo de valores

Um JSON objeto: uma chave por bloco e, dentro dela, uma por campo; o bloco de fonte também tem
`enabled`. Campo ou bloco ausente = o agente usa o padrão dele. Arquivo inexistente = `{}`. O
cockpit grava o arquivo inteiro ao salvar (caminho absoluto ou `~`, troca atômica, link simbólico
seguido, permissões mantidas, até 64 KB), e só as chaves que o esquema declara.

- **Valor inválido**: ao salvar, qualquer valor fora do esquema (tipo errado, opção inexistente,
  texto ou lista acima do limite, hora que não existe, dia repetido, chave desconhecida, `null` em
  campo não opcional, `enabled` fora de bloco de fonte) devolve `invalid_settings` (400) com o
  caminho do campo, como `mail.folders.0.rule`, e nada é gravado.
- **Arquivo ilegível**: se o arquivo existe mas não é um arquivo comum, não pode ser lido, não é
  JSON objeto ou passa de 64 KB, o cockpit mostra os campos vazios, avisa na tela e registra o motivo
  no log. Ele não conserta o arquivo; salvar o substitui.
- **Sem `settings`**: a página não aparece e a API responde `settings_not_supported` (409).

### Exemplo completo

O agente inventado "Vigia" confere caixas de e-mail e agendas.

```json
{
  "name": "Vigia",
  "state": "~/.local/share/vigia/state.json",
  "settings": "~/.config/vigia/settings.json",
  "settings_sections": [
    {"key": "when", "title": "Quando roda", "help": "Vale para todas as fontes.", "fields": [
      {"key": "active_days", "label": "Dias em que roda", "type": "weekdays",
       "help": "Nenhum marcado = todos os dias."},
      {"key": "active_hours", "label": "Horário", "type": "time_window", "optional": true},
      {"key": "frequency", "label": "Resumo", "type": "choice",
       "options": [{"value": "instant", "label": "Na hora"}, {"value": "daily", "label": "Diário"}]},
      {"key": "max_alerts", "label": "Avisos por rodada", "type": "number", "min": 1, "max": 20},
      {"key": "sound", "label": "Tocar", "type": "toggle"}
    ]},
    {"key": "mail", "title": "E-mail", "source": true, "fields": [
      {"key": "watch", "label": "O que vigiar", "type": "multi",
       "options": [{"value": "unread", "label": "Não lidos"}, {"value": "starred", "label": "Com estrela"}]},
      {"key": "account", "label": "Conta", "type": "text"},
      {"key": "folders", "label": "Pastas", "type": "list", "item": [
        {"key": "folder", "label": "Pasta", "type": "text"},
        {"key": "senders", "label": "Só destes remetentes", "type": "tags", "optional": true},
        {"key": "rule", "label": "O que avisa", "type": "longtext"}
      ]}
    ]},
    {"key": "calendar", "title": "Agenda", "source": true, "fields": [
      {"key": "lead", "label": "Antecedência (min)", "type": "number", "min": 0}
    ]}
  ]
}
```

E um arquivo de valores válido para ele:

```json
{
  "when": {
    "active_days": ["mon", "tue", "wed", "thu", "fri"],
    "active_hours": {"start": "08:00", "end": "19:00"},
    "frequency": "instant",
    "max_alerts": 5,
    "sound": true
  },
  "mail": {
    "enabled": true,
    "watch": ["unread"],
    "account": "trabalho",
    "folders": [
      {"folder": "Contas", "senders": ["Banco"], "rule": "Avisa só quando houver cobrança."}
    ]
  },
  "calendar": {"enabled": false}
}
```

## Onde aparece na tela

- **Menu Agentes** (à esquerda, no PC): um item por agente, com o estado. Cada agente tem até quatro
  páginas: **Visão geral** (estado, última rodada, contagens de hoje), **Avisos** (Hoje ou 7 dias),
  **Regras** e **Configurações** (só se o descritor tem `settings`).
- **No celular**: Ajustes tem a entrada Agentes; as páginas viram abas no topo.

## O que o cockpit lê e escreve

Lê o descritor, o arquivo de estado, o de regras e o de configurações. **Escreve apenas os arquivos de
regras e de configurações declarados no descritor** (seguindo link simbólico, se houver), e só quando você salva pela tela. No mesmo lugar
cria um arquivo temporário por instantes, para a troca ser atômica. Não apaga nada.

## Exemplo mínimo em shell

Um agente que, a cada execução, confere uma coisa e registra o resultado. Precisa de `jq`.

```bash
#!/usr/bin/env bash
set -euo pipefail

ID=exemplo
STATE="$HOME/.local/share/$ID/state.json"
RULES="$HOME/.config/$ID/regras.md"
mkdir -p "$(dirname "$STATE")" "$HOME/.config/agents"

cat > "$HOME/.config/agents/$ID.json" <<JSON
{"name": "Exemplo", "description": "Confere o disco.", "state": "$STATE",
 "rules": "$RULES", "interval_minutes": 15}
JSON

now() { date +%Y-%m-%dT%H:%M:%S%z | sed 's/\(..\)$/:\1/'; }
[ -f "$STATE" ] || echo '{"items": {}}' > "$STATE"

# Regras: o texto que você edita no cockpit. Aqui, o limite de uso do disco em %.
LIMIT=$(cat "$RULES" 2>/dev/null || echo 90)
USED=$(df -P / | awk 'NR==2 {gsub("%",""); print $5}')

if [ "$USED" -ge "$LIMIT" ]; then
  TS=$(now)
  jq --arg ts "$TS" --arg key "disk-$(date +%s)" --arg msg "Disco em ${USED}%" \
    '.last_run = $ts | .failing_since = null
     | .items[$key] = {sent_at: $ts, seen_at: $ts, alerted_at: $ts,
                       place: "/", summary: $msg, category: "incident"}' \
    "$STATE" > "$STATE.tmp"
else
  jq --arg ts "$(now)" '.last_run = $ts | .failing_since = null' "$STATE" > "$STATE.tmp"
fi
mv "$STATE.tmp" "$STATE"
```

Rode a cada 15 minutos (cron, launchd, systemd timer). Se o agente quebrar, grave
`failing_since` com a hora do primeiro erro e apague (`null`) quando voltar a funcionar. Grave o
estado por arquivo temporário e `mv`, como acima, para o cockpit nunca ler um arquivo pela metade.
