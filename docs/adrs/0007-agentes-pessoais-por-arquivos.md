# ADR-0007: Agentes pessoais aparecem no cockpit por contrato de arquivos

- **Status:** Aceito
- **Data:** 2026-12-18

## Contexto

O cockpit ganha uma seção "Agentes" para programas pessoais do dono que rodam
fora dele. O primeiro é a Edith, que vigia o Slack e avisa no Telegram. Cada
agente aparece no menu com Visão geral, Avisos e Regras. O repositório do
cockpit é público e os agentes são pessoais, então nenhum código ou dado de
agente pode morar nele. Na mesma entrega o esqueleto do web passou para o estilo
da Oficina (menu de navegação separado da coluna de sessões); isso é tela e não
entra na decisão.

## Decisão

O contrato é por arquivos, documentado em `docs/agentes.md`:

- **Descritor:** um JSON por agente em `~/.config/agents/<id>.json`, com nome,
  descrição, caminho do arquivo de estado, caminho opcional do arquivo de
  regras, intervalo e dica das regras.
- **Estado:** um JSON que o próprio agente escreve, com `last_run`,
  `failing_since` e `items` (cada um com `sent_at`, `seen_at`, `author`,
  `place`, `link`, `summary`, `category`, `alerted_at`).
- **O cockpit só lê** esses arquivos. A única escrita é no arquivo de regras
  declarado: atômica, segue symlink, mantém o modo e aceita no máximo 20 KB.
- **Validação na borda:** o `id` passa por `^[a-z0-9-]+$` antes de tocar o
  disco; caminhos precisam ser absolutos ou começar com `~`.

Por que arquivos: o agente pode ser em qualquer linguagem e rodar por cron,
launchd ou systemd; o cockpit não precisa saber o que é Slack; não há processo
extra nem dependência. Pelo ADR-0002, quem abre o cockpit já tem os poderes do
dono da máquina, então escrever num caminho que o próprio dono declarou não
amplia o acesso.

Descartado:

- **Plugin carregado pelo cockpit.** Poria código de terceiro dentro do processo
  da API.
- **Endpoint HTTP exposto por cada agente.** Cada agente viraria um servidor,
  com porta, ciclo de vida e autenticação próprios.
- **Agentes dentro do repo do cockpit.** O repo é público e os agentes são
  pessoais.

## Consequências

- Agente novo não exige mudança no cockpit: basta o descritor e o arquivo de
  estado.
- O formato do estado é um contrato que só cresce de forma aditiva; mudar um
  campo existente quebra todos os agentes, que o cockpit não controla.
- O cockpit mostra o que o agente escreveu e não sabe se ele está vivo além de
  `last_run` e `failing_since`. Um agente que parou sem escrever aparece como
  "Parado" quando o `last_run` passa de duas vezes o intervalo, não como "Falhando".
- O arquivo de regras é a única superfície de escrita fora do próprio cockpit.
  Daí o limite de 20 KB, a validação do `id` e a exigência de caminho absoluto
  ou com `~`.
- As configurações de cada agente são um esquema de blocos no descritor, e o
  cockpit monta o formulário genérico a partir dele, sem conhecer os campos;
  o arquivo de valores é a segunda superfície de escrita, validada contra o
  esquema e limitada a 64 KB.
