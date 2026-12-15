# Padrão visual

Vale para toda tela em `web/`. Leia antes de criar ou mudar interface. A
estrutura e as regras daqui não mudam entre projetos; a marca muda (seção
"Marca do projeto").

As telas de referência implementam este documento. **Tela nova começa copiando
a referência mais próxima**, não do zero.

## Direção

Ferramenta de precisão. O dado é o conteúdo; o resto sai do caminho.

- Uma coisa por tela é a mais importante, e ela aparece primeiro e maior. Na
  visão geral é o número que responde "posso confiar neste mês?".
- Superfícies quietas: papel e tinta, linhas finas, espaço. A cor da marca
  aparece na ação principal e na série principal do gráfico, e quase em mais
  nada.
- Densidade alta sem aperto: tabela com linhas de 40px, números alinhados à
  direita, texto secundário em `text-muted-foreground`.
- Ousadia num lugar só por página: o número grande da visão geral, a demo do
  produto no topo da landing. O resto é disciplinado.

## Marca do projeto

Projeto novo troca só isto, e mantém o resto:

| O quê                                        | Onde                                     |
| -------------------------------------------- | ---------------------------------------- |
| Nome e frase                                 | `src/lib/brand.ts`                       |
| Cores (papel, tinta, marca, status, gráfico) | `src/app/globals.css`, `:root` e `.dark` |
| Fontes (display, corpo, código)              | `src/app/layout.tsx`                     |
| Raio base                                    | `--radius` em `globals.css`              |
| Marca gráfica                                | `src/components/brand-mark.tsx`          |
| Textos e dados de exemplo                    | páginas e `src/lib/mock/`                |

Escolha a marca a partir do assunto do produto (skill `frontend-design`): quem
usa, o que faz, o vocabulário do setor. Paleta em 4 a 6 cores com nome, uma
família de display e uma de corpo bem distintas. Antes de aplicar, compare com
os padrões genéricos da lista "Proibido"; se a escolha cair num deles sem o
briefing pedir, troque.

## Tokens

Cor só por token semântico. O ESLint bloqueia cor literal (hex, `rgb()`,
`oklch()`) e classe de paleta (`text-blue-500`, `bg-white`) fora de
`src/components/ui/`.

| Token                                 | Uso                                                          |
| ------------------------------------- | ------------------------------------------------------------ |
| `background` / `foreground`           | página e texto principal                                     |
| `card`                                | superfície de objeto discreto: tabela, painel, item de lista |
| `muted` / `muted-foreground`          | fundo de apoio, texto secundário, legenda                    |
| `primary`                             | a ação principal da tela e a série principal do gráfico      |
| `accent`                              | fundo de destaque leve (avatar, ícone de item, hover forte)  |
| `success` / `warning` / `destructive` | status: resolvido, aguardando, precisa de alguém             |
| `ink` / `ink-foreground`              | a única faixa invertida que uma página pode ter              |
| `chart-1` a `chart-5`                 | séries de gráfico, nessa ordem                               |
| `border` / `input` / `ring`           | linhas, campos, foco                                         |

Status usa ponto colorido + texto (`StatusBadge`), nunca só cor. Fundo de
status é a cor com opacidade (`bg-destructive/10`), nunca uma cor nova.

## Tipografia

| Papel                 | Classe                                                             |
| --------------------- | ------------------------------------------------------------------ |
| Título da landing     | `font-heading text-5xl sm:text-7xl font-semibold tracking-tighter` |
| Número protagonista   | `font-heading text-6xl sm:text-7xl tabular-nums`                   |
| Título de página (h1) | `text-2xl sm:text-3xl font-semibold`                               |
| Título de seção (h2)  | `text-lg font-semibold`                                            |
| Corpo                 | `text-base`, linha de no máximo ~70 caracteres (`max-w-prose`)     |
| Apoio                 | `text-sm text-muted-foreground`                                    |

`h1`, `h2` e `h3` já saem em `font-heading` com `text-balance`. Todo número
que se compara (dinheiro, contagem, data em tabela) usa `tabular-nums`.
Monoespaçada só para código de verdade (id de transação, chave), nunca como
enfeite de rótulo.

## Layout

- **App:** menu lateral recolhível + barra do topo com busca (Ctrl K ou ⌘K) e tema;
  conteúdo em `max-w-6xl`, seções separadas por `space-y-10`. Ver
  `src/app/dashboard/layout.tsx`.
- **Site:** conteúdo em `max-w-6xl`, seções com `py-20` e `border-t`, no
  máximo uma faixa `bg-ink`. Ver `src/app/page.tsx`.
- **Card é para objeto discreto**, não para embrulhar seção. Seção se separa
  por espaço e linha fina. Grupo de métricas é uma faixa só, dividida por
  linhas (`gap-px bg-border`), não N cards iguais.
- **Alinhamento à esquerda** por padrão. Centralizar só estado vazio, erro e
  CTA isolado.
- **Responsivo** em 390, 768 e 1440. Em 390: uma coluna, nada corta, tabela
  esconde colunas secundárias (`hidden md:table-cell`) em vez de rolar de lado.

## Referências: de onde copiar

| Preciso de                                        | Copie de                                    |
| ------------------------------------------------- | ------------------------------------------- |
| Página de app com cabeçalho e ações               | `src/app/dashboard/page.tsx` + `PageHeader` |
| Número protagonista + divisão por status          | `components/app/reconciliation-strip.tsx`   |
| Gráfico de série temporal                         | `components/app/volume-chart.tsx`           |
| Lista de pendências acionáveis                    | `components/app/to-resolve.tsx`             |
| Tabela com filtro, ordenação, paginação e estados | `components/app/records-table.tsx`          |
| Formulário de configurações                       | `components/app/settings-form.tsx`          |
| Landing (hero com demo, passos, preços, FAQ)      | `src/app/page.tsx`, `components/site/`      |
| Login                                             | `src/app/login/page.tsx`                    |
| Vazio e erro                                      | `components/app/states.tsx`                 |

Componente base vem do shadcn (`npx shadcn@latest add <nome>`), em
`src/components/ui/`. Não edite esses arquivos para estilizar uma tela: estilo
de tela fica na tela; mudança global fica nos tokens.

## Regras de UX

- **Toda lista tem quatro estados:** carregando (esqueleto com o formato do
  conteúdo), vazio de primeiro uso (o que fazer para começar), vazio por filtro
  (limpar filtros) e erro (o que aconteceu e "Tentar de novo"). Na referência,
  `?estado=carregando|vazio|erro` mostra cada um.
- **Filtro, busca, ordem e página moram na URL.** Link compartilhado abre a
  mesma visão; voltar no navegador desfaz o filtro. Exceção no cockpit: a busca
  do painel e do menu é estado local, porque filtra um painel ao vivo por um
  instante e ninguém compartilha esse link.
- **Dado leva à ação.** Métrica clica para a lista filtrada que a explica;
  pendência tem o botão que resolve.
- **Uma ação primária por tela** (`Button` padrão). As outras são `outline`,
  `ghost` ou link.
- **Destrutivo pede confirmação** e diz o que se perde.
- **Texto:** botão é verbo e diz o que acontece ("Salvar ajustes", não
  "Enviar"); o aviso usa o mesmo verbo ("Ajustes salvos"). Erro diz o que
  houve e o que fazer, sem pedir desculpa. Frase com inicial maiúscula só na
  primeira palavra.
- **Acessibilidade:** foco visível (já vem dos componentes), `aria-label` em
  botão só de ícone, contraste AA nos dois temas, `prefers-reduced-motion`
  respeitado, alvo de toque de pelo menos 24px (WCAG 2.2 AA; a base do shadcn tem 32px) e `size="lg"` na ação principal isolada no celular.
- **Movimento:** um momento orquestrado por página, no máximo (a demo da
  landing). Animação que responde a um clique (abrir, expandir, confirmar) é
  bem-vinda.
- **Datas** chegam em UTC e aparecem no fuso de São Paulo
  (`src/lib/format.ts`). Dinheiro trafega em centavos inteiros.

## Proibido

São os sinais de tela gerada sem escolha. Só entram se o briefing pedir.

- Grade de cards idênticos com a mesma sombra; sombra cinza em tudo.
- Gradiente decorativo (roxo-azul, "aurora"), vidro fosco como enfeite.
- Rótulo em CAIXA ALTA espaçada acima de todo título.
- Destacar uma palavra do título em outra cor ou itálico.
- `→` no fim de botão ou link; metadado com " · " entre itens.
- Numeração 01/02/03 em conteúdo que não é sequência.
- Fade-and-slide em cada seção ao rolar; hover animado em todo card.
- Emoji como ícone. Ícone decorativo sem função ao lado de todo título.
- Fundo creme com serifa e acento terracota; preto com um único acento neon.
- Doze KPIs do mesmo tamanho sem hierarquia.
- Placeholder no lugar de label. Texto "Lorem ipsum" ou "Item 1, Item 2".

## Revisão visual (antes de mostrar)

```bash
npm run shots     # .shots/<página>-<largura>-<tema>.png, 390/768/1440, claro e escuro
```

Abra os prints e confira, nesta ordem. Corrija e tire de novo até passar.

1. Em cada tela, a coisa mais importante é a primeira que o olho encontra.
2. Nada corta, sobrepõe ou rola de lado em 390.
3. Tema escuro tem a mesma hierarquia do claro (nada some, nada grita).
4. Números alinhados à direita e com `tabular-nums`; valores formatados em pt-BR.
5. Os quatro estados de cada lista existem e dizem o que fazer.
6. Uma ação primária por tela.
7. Nenhum item da lista "Proibido".
8. Textos curtos, no vocabulário de quem usa, sem jargão de sistema.

Página nova entra em `e2e/shots.spec.ts` (rotas) e em `e2e/pages.spec.ts`
(renderiza sem erro nos dois temas).
