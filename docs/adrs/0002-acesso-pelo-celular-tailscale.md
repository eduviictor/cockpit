# ADR-0002: Acesso pelo celular via Tailscale, serviço do systemd

- **Status:** Aceito
- **Data:** 2026-12-06
- **Substitui:** a consequência "acesso pelo celular fica fora" do ADR-0001

## Contexto

A conta da empresa não tem remote control; pilotar as sessões pelo celular, de
qualquer lugar, é o principal motivo do cockpit. Quem abre o cockpit roda
comando no PC com as permissões das contas, então ele não pode ficar exposto.
O Tailscale já estava instalado no PC e no iPhone.

## Decisão

- **`tailscale serve` na porta 10000** publica o front (`127.0.0.1:3000`) só
  dentro da tailnet, com HTTPS. A API e o Next continuam ouvindo só em
  loopback; nada abre para a rede local ou para a internet.
- **Login é a identidade do Tailscale.** O serve põe `Tailscale-User-Login` na
  requisição; o middleware aceita acesso remoto só com o `x-forwarded-host` do
  nome da máquina na tailnet, esse login igual ao dono e `Origin` ausente ou
  igual à origem remota. Dono e nome saem de `tailscale status --json` quando
  `COCKPIT_REMOTE_PORT` está definido. Descartado: login com senha (mais
  segredo para guardar e tela a manter) e Cloudflare Tunnel (endereço público).
- **Serviço do systemd de usuário** (`make service`): API e web sobem com o PC
  (`loginctl enable-linger`) e voltam sozinhos se caírem (`Restart=always`).
- **Reiniciar pela tela:** `POST /api/restart` encerra a API com SIGTERM e o
  systemd sobe de novo; fora do systemd devolve 404 `not_supervised`. O web roda
  `next dev`, então mudança no front entra sem reiniciar.

## Consequências

- Reiniciar pausa as sessões abertas pelo cockpit; elas voltam com Retomar.
- O desligamento espera no máximo 3 s pelos streams SSE abertos.
- Outro usuário compartilhado na tailnet chega na página, mas a API recusa.
- `next dev` permanente gasta mais memória que `next start`; troca possível se
  pesar.
