# ADR-0006: O cockpit roda também no macOS, com launchd

- **Status:** Aceito
- **Data:** 2026-12-15

## Contexto

O cockpit nasceu só para o PC Linux: o `make service`, o deploy (ADR-0003), o
vigia e o host de sessões (ADR-0005) chamam `systemctl --user`, `systemd-run`,
`flock`, `mv -T` e `find -printf`. Para rodar também num Mac, inclusive num gerenciado
(MDM, sem admin), o cockpit precisa de outro gerenciador de serviços. O PC
continua usando o mesmo repositório e se atualiza pela `main`. Por isso o porte
não pode mudar nada do que roda no Linux.

## Decisão

Os mesmos quatro serviços viram agentes do launchd do usuário
(`~/Library/LaunchAgents/com.eduviictor.cockpit-{host,api,web,watchdog}.plist`,
domínio `gui/<uid>`). Agentes de usuário não pedem admin. O desenho continua o
mesmo: versão montada à parte, troca por symlink, host separado, vigia a cada
minuto e tailnet em :10000.

- **`scripts/service.sh` concentra a diferença.** `deploy.sh` e `watchdog.sh`
  chamam funções (`svc_restart`, `lock_wait`, `swap_link`...). No Linux, cada
  uma roda exatamente o comando de antes. Isso foi provado no PC: rodei os
  scripts antigos e os novos lado a lado, com `systemctl` falso e tudo em
  `/tmp`. Saíram as mesmas chamadas, as mesmas units e os mesmos links. O
  teste `tests/deploy/test_service_sh.py` fixa isso no CI.
- **Reiniciar no launchd é `bootout` seguido de `bootstrap`.** O launchd só lê
  o plist novo quando o agente é carregado. Assim o plist que veio com a
  versão vale no próximo restart, como no `daemon-reload` do systemd.
- **O deploy disparado pela API sai num processo em sessão nova**
  (`start_new_session`), e o agente da API tem `AbandonProcessGroup`. É o papel
  que o `systemd-run` cumpre no Linux: o deploy reinicia a API e precisa
  sobreviver a ela.
- **O lock usa flock(2) via `python3`.** O macOS não tem `flock(1)`. O lock
  pertence ao arquivo aberto no fd 9, que o shell mantém. Por isso ele continua
  valendo depois que o `python3` sai.
- **O que no Linux vem de `/proc` e de `.credentials.json` vem de `ps`/`lsof` e
  do Keychain.** É o caso da sessão aberta no terminal e do token para o
  painel de uso.

Descartado:

- **Scripts separados para o macOS.** Seriam duas cópias da lógica de deploy e
  rollback para manter em sincronia, e a regra de rollback é a parte que mais
  doeu (ADR-0003).
- **Dependências do Homebrew (`flock`, bash 5).** O Mac não tem admin, e o bash
  3.2 do sistema basta: `service.sh` é escrito para ele.
- **`psutil` para ler processos nos dois sistemas.** Seria uma dependência nova
  e trocaria o caminho do Linux, que já funciona.

## Consequências

- O primeiro deploy do PC depois deste porte é feito pelo `deploy.sh` antigo.
  Ele copia o `watchdog.sh` novo sem o `service.sh`. Foi achado na revisão:
  o vigia ficaria quebrado até o deploy seguinte. Por isso o vigia usa o
  `service.sh` da versão em uso enquanto não tiver a própria cópia.
- Num Mac cujo único login é o de trabalho, em `~/.claude`, o agente da API
  recebe `COCKPIT_DEFAULT_ACCOUNT=work` (do ambiente no `make service`, depois do
  próprio agente instalado): a pasta padrão do CLI vira a conta de trabalho, e o
  cockpit só oferece as contas que a máquina tem (`GET /api/accounts`). Sem a
  variável, `~/.claude` continua sendo a conta pessoal.
- O Mac é um notebook: com a tampa fechada, o cockpit some do celular. Não
  há nada que o mantenha acordado.
- O vigia do Mac só pega mudanças no próprio plist quando o `make service`
  roda de novo. O systemd lê a unit nova no `daemon-reload` do deploy.
