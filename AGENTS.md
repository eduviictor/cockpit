# cockpit — contexto para agentes

O que é: painel local para pilotar várias sessões do Claude Code (contas trabalho e pessoal) numa tela só. API em 127.0.0.1:8787 (Agent SDK), web em :3000 com proxy de /api.

Decisões: [`docs/adrs/`](docs/adrs/)

## Comandos

```bash
make install   # uv sync em api/ + registra o pre-commit (em worktree, usa o do principal)
make lint      # ruff check --fix + ruff format
make fast      # lint, formato, mypy e arquitetura: segundos, roda no Stop hook
make test      # suíte inteira (Python e, se houver web/, o e2e do front)
make check     # fast + test
make verify    # check + cobertura, segurança, código morto e complexidade
make service   # API + web + sessões como serviços (systemd no Linux, launchd no macOS, ADR-0006), main publicada, tailnet :10000
               # as sessões vivem no cockpit-host (ADR-0005): deploy de API/web não as derruba
make deploy    # publica a origin/main: monta à parte, troca e volta sozinho se não responder
               # o vigia (cockpit-watchdog.timer) confere a cada minuto e volta para a última versão boa
make unservice # desfaz o make service
```

O Python mora em `api/`: os alvos rodam lá dentro (`cd api && uv run ...`). Durante o trabalho, rode só os testes afetados
(`cd api && uv run pytest <caminho>`). A
verificação roda no CI de cada PR e comenta a tabela nele: em draft só lint, tipos,
arquitetura e testes; o resto (segurança, complexidade, mutação) quando o PR sai
de draft. A mutação roda só nas funções alteradas, com catraca em
`MUTATION_MIN_SCORE`; a completa é manual (`gh workflow run mutation.yml`).

## Antes de commitar

**Teste vermelho não vira commit. Nunca.** Não existe "commito e conserto
depois", não existe "esse teste já estava quebrado".

1. Rode os testes afetados pela mudança e **leia a última linha**, não só o
   código de saída. `1 failed, 40 passed` sai parecido com `41 passed` para
   quem passa o olho.
2. Só então `git add` e `git commit`.
3. `--no-verify` é para emergência de infraestrutura, não para pressa. Se usar,
   diga na mesma mensagem que usou e por quê.

O pre-commit roda ruff, mypy e arquitetura. A suíte inteira roda no CI do PR ou
quando alguém pedir (`make test`); nunca a cada commit.

Se a mudança quebrou um teste, decidir **antes** de commitar qual dos dois está
errado: o código ou o teste. Ajustar teste para ficar verde sem entender o que
mudou é pior que o commit vermelho.

**Dublê de porta copia a assinatura da porta.** Um fake sem um parâmetro que o
`Protocol` declara passa verde até o dia em que alguém chama com ele. Estado de
módulo (cache, singleton) é limpo por fixture `autouse` em `conftest.py`; sem
isso a suíte fica dependente de ordem e mente.

## Arquitetura: Ports & Adapters

```
api/src/<pacote>/
core/       modelos e portas (Protocol). Não importa nada de fora.
app/        casos de uso. Orquestram sem conhecer CLI, bot ou banco.
<papel>/    adaptadores, com o nome do papel: sources/, storage/, channels/...
```

**Pasta nasce com a primeira peça dela.** O pacote começa vazio de propósito.
O `import-linter` (`[tool.importlinter]` no `api/pyproject.toml`) é exaustivo:
pasta nova de adaptador entra na camada de cima, ou o CI quebra.

**Abstração só quando existe uma segunda implementação real ou uma fronteira de
processo real.** Sem event bus, sem container de injeção, sem plugin system.

**Adaptador de entrada não contém lógica.** CLI, bot ou API recebe, chama um
caso de uso e formata a resposta. Se duas entradas respondem diferente à mesma
pergunta, algo vazou de `app/`.

## Convenções

- Estilo é do `ruff` e do `mypy --strict`, não de revisão. `make lint` formata.
- Dado estruturado é `pydantic.BaseModel`, nunca `dataclass`; `dict` só em
  último caso. Conjunto fixo de strings é `enum.StrEnum`.
- `__init__.py` só quando exporta algo; nunca vazio. Exceção: o do pacote raiz.
- Ferramenta MCP (`mcp/tools/`) tem docstring descrevendo a ferramenta e cada
  parâmetro (`Args:`): o SDK manda ela ao agente.
- Rota fina: converte o request, chama o caso de uso, devolve a resposta.
  Endpoint novo exige o usuário autenticado, salvo se for público de propósito.
- Caso de uso começa com verbo (`CreateUser`, `ListInvoices`), um por arquivo.
- Teste: classe por unidade (`class TestCreateUser:`), métodos
  `test_should_<comportamento>`, SUT na fixture `sut`. O pytest só coleta esse
  formato.
- Decisão de arquitetura fechada vira ADR em `docs/adrs/`, no formato do
  README de lá.
- Segredos só por variável de ambiente. `.env` fica fora do git.
<!-- web -->
## Front <!-- web -->
<!-- web -->
O front fica em `web/` (Next.js + Tailwind + shadcn); `make dev` sobe ele, e os alvos do `make` rodam a parte dele junto com a do Python. Regras em `web/AGENTS.md`; padrão visual, regras de UX e revisão por prints em `web/DESIGN.md`. Tela nova começa copiando a referência mais próxima. <!-- web -->
