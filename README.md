# cockpit

Painel para pilotar várias sessões do [Claude Code](https://docs.claude.com/en/docs/claude-code/overview)
numa tela só, no computador ou no celular.

Você abre sessões em pastas diferentes, acompanha todas num painel e responde a
qualquer uma: aprova permissões, manda mensagem enquanto ela trabalha, vê o que
mudou no código e o estado do PR. As sessões rodam na sua máquina, com o seu
login do Claude Code.

## O que ele faz

- **Painel:** todas as sessões com o estado de cada uma (rodando, esperando
  você, pausada), busca, renomear e arquivar.
- **Conversa ao vivo:** a resposta chega enquanto o Claude escreve, com as
  ferramentas que ele usou dobradas numa linha.
- **Permissões:** pedido de permissão vira um cartão Permitir/Negar, com
  confirmação extra para comando perigoso. Plano e pergunta de múltipla escolha
  também.
- **Fila de mensagens:** o que você manda com a sessão ocupada espera na fila;
  dá para tirar da fila, forçar a leitura agora ou cortar o turno e mandar já.
- **Controles da sessão:** modo de permissão, modelo, esforço, comandos `/`,
  mandar o comando em execução para segundo plano.
- **Imagens:** anexe prints; o que o Claude lê de imagem aparece em miniatura.
- **Citar trecho:** selecione um texto da conversa e responda citando.
- **Trabalho:** arquivos alterados, PR aberto e CI, com atalho para abrir o PR
  ou a pasta no VS Code. Sessão nova pode nascer numa cópia isolada (git
  worktree).
- **Celular:** notificação quando uma sessão precisa de você (Web Push) e
  acesso pela sua rede Tailscale.
- **Várias contas:** sessões da conta pessoal (`~/.claude`) e de uma segunda
  conta (`~/.claude-work`) lado a lado. Se o único login da máquina é o de
  trabalho, em `~/.claude`, exporte `COCKPIT_DEFAULT_ACCOUNT=work` antes do
  `make dev`; no macOS, rode `COCKPIT_DEFAULT_ACCOUNT=work make service` uma vez
  e a escolha fica guardada.

## Antes de instalar: segurança

O cockpit roda o Claude Code com acesso ao seu computador. **Quem abre o
cockpit pode mandar o Claude executar comandos na sua máquina.**

- A API e a web só escutam em `127.0.0.1`. A API recusa origem estranha e
  ataque de DNS rebinding.
- **Não há login.** O acesso pelo celular depende da Tailscale: só aparelhos
  da sua tailnet chegam nele.
- **Nunca exponha a porta fora da tailnet** (Tailscale Funnel, port forwarding,
  túnel público). Isso é dar um terminal da sua máquina para a internet.
- As sessões seguem os seus `settings.json` do Claude Code: o que já é
  liberado lá roda direto, o resto pede permissão no painel.

## Requisitos

- Linux com systemd de usuário ou macOS com launchd, sem admin (o modo serviço;
  o modo `make dev` roda em qualquer lugar com as ferramentas abaixo)
- [Claude Code](https://docs.claude.com/en/docs/claude-code/setup) instalado e
  logado
- Python 3.13+ com [uv](https://docs.astral.sh/uv/)
- Node.js 24+
- [Tailscale](https://tailscale.com/), só para usar no celular
- `git` e, para o estado do PR, o [GitHub CLI](https://cli.github.com/) logado

O uso do plano (a barra de limite de 5 h e semanal) lê o token de login do
Claude Code em `~/.claude/.credentials.json`, só para leitura, e consulta um
endpoint que a Anthropic não documenta. Pode parar de funcionar sem aviso; o
resto do painel não depende dele.

## Começando

```bash
git clone <este repositório> cockpit
cd cockpit
make install    # dependências do Python e do front, e o pre-commit
make dev        # API em 127.0.0.1:8787 + web em http://localhost:3000
```

Para deixar rodando como serviço (sobe com o computador, e o deploy não
derruba as sessões abertas):

```bash
make service    # instala os serviços (systemd ou launchd) e publica na tailnet, porta 10000
make deploy     # publica a origin/main; volta sozinho para a versão anterior se não responder
make unservice  # desfaz tudo
```

## Como funciona

```
celular / navegador ──► web (Next.js, :3000) ──► API (FastAPI, :8787) ──► cockpit-host ──► claude (CLI)
                              ◄────── eventos ao vivo (SSE) ──────┘
```

- **`api/`**: Python. Fala com o Claude Code pelo
  [Agent SDK](https://docs.claude.com/en/api/agent-sdk/overview), guarda o
  estado das sessões e manda os eventos para o front.
- **`cockpit-host`**: um serviço à parte que segura os processos do `claude`.
  Assim um deploy da API não mata as sessões no meio do trabalho.
- **`web/`**: Next.js + Tailwind + shadcn/ui. Instalável como app no celular.
- **`docs/adrs/`**: as decisões de arquitetura e o porquê de cada uma.

## Contribuindo

Contribuição é bem-vinda: bug, melhoria de tela, suporte a outro sistema.
Para mudança grande, abra uma issue antes e conte o problema que ela resolve.

### Antes de começar

Leia o [`AGENTS.md`](AGENTS.md). Ele tem a arquitetura, as convenções e as
regras de teste, e vale tanto para pessoas quanto para agentes de código.
Mudança de tela segue também o [`web/DESIGN.md`](web/DESIGN.md).

### O essencial

- **Arquitetura ports & adapters.** `core/` tem modelos e portas, sem nada de
  fora; `app/` tem os casos de uso; os adaptadores ficam em pastas com o nome
  do papel. O `import-linter` quebra o CI se uma camada importar a errada.
- **Dado estruturado é Pydantic**, nunca `dataclass`. Tudo tipado, com
  `mypy --strict`.
- **Teste:** classe por unidade (`class TestCreateUser:`), métodos
  `test_should_<comportamento>`, o objeto testado numa fixture `sut`. O pytest
  só coleta esse formato.
- **Idioma:** código, comentários, logs e commits em inglês; documentação e
  texto da interface em português do Brasil.
- **Commits** em [Conventional Commits](https://www.conventionalcommits.org/)
  (`feat:`, `fix:`, `refactor:`...), curtos.

### Rodando as checagens

```bash
make fast      # lint, formato, tipos e arquitetura: segundos
make test      # testes do Python e e2e do front (Playwright)
make verify    # o anterior + cobertura, segurança, código morto e complexidade
```

Durante o trabalho, rode só o que a mudança afeta:

```bash
cd api && uv run pytest tests/app/test_registry.py
cd web && npx playwright test e2e/pages.spec.ts -g "fila"
```

**Teste vermelho não vira commit.** Se a mudança quebrou um teste, entenda qual
dos dois está errado, o código ou o teste, antes de mexer.

### Mudou tela?

```bash
cd web && npm run shots    # prints em .shots/: 390, 768 e 1440 px, claro e escuro
```

Abra os prints e passe a revisão visual do `web/DESIGN.md` antes de abrir o PR.
No PR, anexe os prints da tela que mudou: celular (390) e computador (1440).
Tela nova entra em `web/e2e/pages.spec.ts` e `web/e2e/shots.spec.ts`.

### O pull request

1. Abra como **rascunho**. O CI roda o rápido: lint, tipos, arquitetura e
   testes.
2. Com ele verde, marque como pronto para revisão. Aí roda o pesado:
   segurança, complexidade e **teste de mutação** nas funções que você mudou.
   A nota mínima é 95%: se um mutante sobreviver, falta um teste que perceba
   aquela mudança.
3. Descreva o que muda para quem usa e, se tiver tela, anexe os prints.

### Decisão de arquitetura

Se o PR muda uma decisão registrada em `docs/adrs/`, ou toma uma nova
(dependência, serviço, formato de dado), escreva um ADR no formato do
[`docs/adrs/README.md`](docs/adrs/README.md).

## Licença

[MIT](LICENSE)
