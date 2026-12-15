# ADR-0004: Notificações por Web Push

- **Status:** Aceito
- **Data:** 2026-12-06

## Contexto

Quem usa o cockpit pilota as sessões pelo iPhone e precisa saber, com o app fechado,
quando uma sessão passa a esperar por ele ou cai. No iPhone, notificação com o
app fechado só chega pelo serviço de push da Apple.

## Decisão

- **Web Push (VAPID)** a partir do ícone do Cockpit na Tela de Início (iOS 16.4+).
  Não precisa instalar nenhum app. O conteúdo vai criptografado de ponta a ponta,
  e o serviço de push só entrega.
  - Descartado: ntfy. Seria mais um app no celular, e pelo servidor público
    ntfy.sh o texto passa legível; evitar isso exigiria hospedar o ntfy aqui.
- **Biblioteca `pywebpush`** monta a criptografia e o cabeçalho VAPID. Ela é
  mantida e puxa `cryptography`, `aiohttp`, `http-ece` e `py-vapid`.
- **Chave VAPID** criada uma vez em `~/.config/cockpit/vapid.pem` (0600). As
  inscrições dos aparelhos ficam em `~/.local/share/cockpit/push.json`, uma por
  endpoint: inscrever de novo substitui, não duplica.
- **Quando avisa:** a sessão termina a vez, pede permissão ou cai. A notificação
  usa o id da sessão como tag, então uma nova substitui a anterior da mesma
  sessão. Tocar nela abre a conversa.
- **Falha de envio não afeta a sessão:** o envio roda em segundo plano. Uma
  inscrição que o serviço diz não existir mais (404/410) é apagada; qualquer
  outra falha só vai para o log.

## Consequências

- O interruptor fica no rodapé do menu e só aparece com o app aberto pelo ícone
  da Tela de Início. No Safari comum, o rodapé mostra uma dica.
- Os avisos param de chegar se o aparelho desativar o interruptor ou se a
  inscrição expirar. Nesse caso o interruptor volta a aparecer desligado.
- A chave VAPID é segredo do servidor: trocar a chave invalida todas as
  inscrições.
