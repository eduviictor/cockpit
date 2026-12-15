# ADR-0003: Serviço roda uma cópia publicada da main, com volta automática e vigia

- **Status:** Aceito
- **Data:** 2026-12-06
- **Altera:** o ADR-0002 (o serviço rodava a pasta de desenvolvimento com `next dev`)

## Contexto

O cockpit virou a forma de trabalhar pelo celular. Rodando direto da pasta de
desenvolvimento, uma troca de branch ou uma atualização pela metade derrubou o
app duas vezes, e só voltava com alguém no PC.

## Decisão

- **Cópia separada:** `scripts/deploy.sh` monta a `origin/main` em
  `~/.local/share/cockpit/releases/<sha>` (dependências e `next build`), aponta
  `current` para ela, reinicia e confere a API e a página por até 90 s. Se não
  responder, volta para a versão anterior. Só a versão que passou vira `good`.
- **Vigia:** `cockpit-watchdog.timer` roda a cada minuto uma cópia própria do
  vigia (`~/.local/share/cockpit/bin`). Com cerca de um minuto sem resposta, ele
  volta para `good`, ou reinicia se já estiver nela. Respeita a trava do deploy.
- **Front em produção:** `next start` ouvindo só em 127.0.0.1, executado direto
  (o `npm` não repassa o SIGTERM e cada reinício esperava 90 s).
- **Botão Atualizar** no app dispara o deploy numa unit própria do systemd, que
  sobrevive ao reinício da API.

## Consequências

- Mudança de tela não aparece mais sozinha: o caminho é PR, merge e Atualizar.
- Ficam guardadas as três versões mais novas, além de `current` e `good`.
- Teste que derruba o serviço é feito numa cópia separada, nunca no serviço em uso.
