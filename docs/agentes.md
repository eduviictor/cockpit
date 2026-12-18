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

## Onde aparece na tela

- **Menu Agentes** (à esquerda, no PC): um item por agente, com o estado. Cada agente tem três
  páginas: **Visão geral** (estado, última rodada, contagens de hoje), **Avisos** (Hoje ou 7 dias)
  e **Regras**.
- **No celular**: Ajustes tem a entrada Agentes; as três páginas viram abas no topo.

## O que o cockpit lê e escreve

Lê o descritor, o arquivo de estado e o de regras. **Escreve apenas o arquivo de regras declarado no
descritor** (seguindo link simbólico, se houver), e só quando você salva pela tela. No mesmo lugar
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
