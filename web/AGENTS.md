<!-- BEGIN:nextjs-agent-rules -->

## This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` (resolved from this file's directory; in monorepos the `next` package may not be visible from the repo root) before writing any code. Heed deprecation notices.

This block is written and re-added by `next dev` — verify at `node_modules/next/dist/server/lib/generate-agent-files.js`. Removing it from a diff only re-creates the uncommitted change; committing it with your work keeps the tree clean.

<!-- END:nextjs-agent-rules -->

# web — contexto para agentes

Next.js (App Router, Cache Components) + Tailwind v4 + shadcn (Radix). Padrão
visual e regras de UX: [`DESIGN.md`](DESIGN.md). **Leia antes de mexer em
tela.**

## Comandos

```bash
npm run dev          # servidor local (porta 3000)
npm run check        # lint (inclui a regra de tokens), tipos e formato
npm run lint:fix     # corrige o que o eslint consegue
npm run format       # prettier, com ordenação das classes do Tailwind
npm run build        # build de produção
npm run test:e2e     # Playwright: páginas, estados e atalhos
npm run shots        # prints para a revisão visual (DESIGN.md)
```

Da raiz do repositório, `make fast` roda o `check` e `make dev` sobe o front. O e2e local sobe (ou reaproveita) um `npm run dev` na porta 3456, porque a 3000 é do serviço instalado. Em Linux recém-instalado, se o Chromium reclamar de biblioteca: `npx playwright install --with-deps chromium`.

## Estrutura

```
src/app/                 rotas: page.tsx é a landing, dashboard/ é o app, login/
src/components/ui/       shadcn: base gerada pelo CLI, não estilize tela aqui
src/components/app/      peças do app (shell, tabela, estados, gráfico)
src/components/site/     peças do site público
src/lib/brand.ts         nome e frase do produto
src/lib/format.ts        dinheiro, datas e números em pt-BR
src/lib/mock/            dados falsos determinísticos (seed fixa)
e2e/                     testes Playwright e o roteiro de prints
```

## Convenções

- Server Component por padrão. `"use client"` só no componente que precisa de
  estado, efeito ou evento, o mais fundo possível na árvore.
- Leitura de `useSearchParams` fica dentro de `<Suspense>` (exigência do Cache
  Components). Estado de filtro mora na URL.
- Dado falso sai de `src/lib/mock/`, com seed fixa e "agora" fixo: o mesmo no
  servidor e no cliente. Quando a API existir, troque o módulo, não a tela.
- Dinheiro em centavos inteiros; data em ISO UTC; formatação só em
  `src/lib/format.ts`.
- Texto da interface em português do Brasil; código e comentários em inglês.
- Componente novo do shadcn: `npx shadcn@latest add <nome>`.
- Página nova: rota em `e2e/pages.spec.ts` e em `e2e/shots.spec.ts`.
- Pronto = `npm run check` verde, e2e verde e a revisão visual do `DESIGN.md`
  feita com `npm run shots`.

<!-- BEGIN:nextjs-agent-upgrade -->

## Next.js upgrade reminders

Upgrade reminders emitted by this project's installed Next.js CLI during `next dev` or `next build` are part of the `experimental.agentUpgrade` workflow. Follow these reminders' instructions while respecting user instructions declining upgrades.

<!-- END:nextjs-agent-upgrade -->
