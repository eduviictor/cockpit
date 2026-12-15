# ADR-0001: Sessões pelo Claude Agent SDK, API local com SSE

- **Status:** Aceito
- **Data:** 2026-12-05

## Contexto

O cockpit pilota várias sessões do Claude Code ao mesmo tempo, em duas contas
(trabalho em `~/.claude-work`, pessoal em `~/.claude`). Cada sessão precisa de
três coisas que o terminal dá: mandar mensagem, ver a resposta chegando e
responder pedidos de permissão. Tudo roda numa máquina só, para uma pessoa.

## Decisão

- **Claude Agent SDK (Python)** abre cada sessão. O `can_use_tool` do SDK vira
  o cartão de Permitir/Negar; `resume` retoma a sessão com a memória dela.
  Descartado: rodar `claude` num pseudo-terminal e ler a tela (frágil, sem
  estrutura) e chamar a API da Anthropic direto (perde ferramentas, hooks e
  configurações do Claude Code, e cobra fora da assinatura).
- **Conta por variável de ambiente:** trabalho recebe
  `CLAUDE_CONFIG_DIR=~/.claude-work`; pessoal não recebe nada, porque apontar
  para `~/.claude` explicitamente dispara o onboarding.
- **FastAPI em 127.0.0.1:8787**, estado em memória com um JSON em
  `$XDG_DATA_HOME/cockpit/sessions.json`. Sem banco: são dezenas de sessões.
- **SSE** (`/api/events`) para empurrar status e mensagens ao front. Descartado
  WebSocket: o fluxo servidor→tela é de mão única e as ações já são POST.
- **Só local:** middleware recusa `Host` fora de 127.0.0.1/localhost, `Origin`
  fora do front em :3000 e POST sem `application/json`. Isso fecha DNS
  rebinding e CSRF de outra aba sem precisar de login.

## Consequências

- A permissão segue as configurações de cada conta: com `Bash(*)`, `Edit(*)` e
  afins liberados, o cartão aparece só para o resto (MCP, por exemplo), igual
  ao terminal.
- Comando perigoso (`rm -rf`, `push --force`, `reset --hard`, `drop table`)
  pede segundo toque mesmo liberado na tela; a checagem mora em `core/danger.py`.
- Ao subir, sessão que não estava pausada vira pausada: o processo do Claude
  morreu junto com o servidor anterior.
- `get_session_messages` do SDK lê `CLAUDE_CONFIG_DIR` do processo; o
  histórico troca a variável em volta da chamada, que é síncrona. Se virar
  assíncrona, isso quebra.
- O servidor apaga `CLAUDE_CONFIG_DIR`, `CLAUDECODE` e
  `CLAUDE_CODE_ENTRYPOINT` ao subir; herdados de um terminal do Claude Code,
  eles misturavam as contas.
- No caminho: falha ao abrir o CLI ou ao mandar mensagem deixava a sessão
  "rodando" para sempre. Agora vira "caiu", com Retomar.
- Acesso pelo celular fica fora: exige autenticação, que este desenho não tem.
