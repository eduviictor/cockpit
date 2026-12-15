# ADR-0005: Sessões vivem num serviço separado da API

- **Status:** Aceito
- **Data:** 2026-12-07

## Contexto

Cada sessão é um processo do `claude` que nascia como filho da API. Um deploy
reinicia a API, e o systemd mata junto todo o grupo de processos dela: toda
sessão no meio de um turno perdia o turno e ficava pausada. Na prática, mexer
no cockpit derrubava o trabalho em curso em outros projetos (site-institucional,
loja-api), que não tinham nada a ver com a mudança. Em 06/12, três deploys
seguidos pausaram as mesmas sessões três vezes.

A mitigação anterior (sessão parada esperando o usuário reabre sozinha na
próxima mensagem) resolvia só as ociosas.

## Decisão

Um serviço próprio, `cockpit-host`, segura os processos do `claude`. A API
conversa com ele por um socket unix e, ao reiniciar, se reconecta às sessões
que continuam vivas.

- **O serviço é burro de propósito.** Só biblioteca padrão, um arquivo
  (`api/src/cockpit/host/server.py`). Ele inicia o processo com o comando e o
  ambiente que a API manda, repassa as linhas de stdin e stdout e guarda a saída
  enquanto nenhuma API está conectada. Toda a regra (permissões, estados,
  histórico) continua na API.
- **O corte é no transporte do SDK.** O `ClaudeSDKClient` aceita um `Transport`
  próprio. O `HostTransport` troca o subprocesso pelo socket, e o SDK do lado da
  API funciona igual. Testei antes de decidir: um segundo cliente reinicializa
  um `claude` já rodando e a conversa continua.
- **O deploy copia o arquivo para fora das versões** (`~/.local/share/cockpit/bin/`)
  e roda com o Python do sistema. O serviço só reinicia quando esse arquivo
  muda, e nesse caso o deploy espera nenhuma sessão estar rodando (até 30 min),
  para a API, reinicia o serviço e sobe a API.
- **Pergunta de permissão sobrevive ao restart.** O serviço guarda os
  `control_request` sem resposta e os reenvia na reconexão; a API os trata como
  pergunta nova.

Descartado:

- **Deploy esperar as sessões ficarem livres, sem serviço novo.** Mais simples,
  mas qualquer deploy ficaria refém do trabalho em outros projetos.
- **`KillMode=process` na unidade da API.** Os processos sobreviveriam, mas
  presos a pipes que ninguém mais lê; sem como reconectar.
- **Mover o registry inteiro para o serviço.** O serviço passaria a mudar a
  cada feature, e cada mudança dele derruba as sessões. O ganho some.

## Consequências

- Deploy de API e web não interrompe sessão nenhuma. Mudar o `server.py`
  ainda interrompe, depois de esperar as sessões ficarem livres.
- O comando do `claude` sai de um método privado do SDK
  (`SubprocessCLITransport._build_command`). Um teste roda contra o SDK
  instalado: um upgrade que mude isso quebra lá primeiro.
- Se a API cair no instante em que uma linha está no socket, essa linha se
  perde. A janela é de milissegundos; ficou assim.
- Sem o `COCKPIT_HOST_SOCKET` (desenvolvimento, e2e), a API volta a iniciar o
  `claude` ela mesma, como antes.
- O próprio deploy agora instala as unidades do systemd a partir da versão
  publicada; `make service` só chama o deploy.
- O deploy espera também sessão com pergunta pendente ou com shell ou subagente em
  segundo plano, porque reiniciar o serviço mataria esse trabalho.
- Encerrar uma sessão encerra o grupo de processos do `claude`: servidores MCP e
  shells que ele abriu saem junto.
- Na reconexão, o serviço só reenvia a saída guardada depois que o `claude`
  responde ao `initialize` da API. O SDK guarda até 100 mensagens antes dessa
  resposta; uma saída maior travaria a reconexão.
- Ao subir, a API encerra o `claude` das sessões que ela não vai reconectar
  (pausadas ou apagadas); senão ficariam rodando sem ninguém ver.
- O rollback reinstala as unidades do systemd da versão anterior. Exceção
  conhecida: voltar para uma versão de antes deste ADR com sessões no serviço
  faz a API antiga não enxergar essas sessões. Elas ficam pausadas, e retomar
  abre um segundo `claude` na mesma conversa até o serviço reiniciar.
- Defeito achado em uso (07/12): o serviço passava o próprio `COCKPIT_HOST_SOCKET`
  para cada `claude`. A suíte de testes rodada de dentro de uma sessão achou o
  serviço real, e o teste da subida da API encerrou as sessões do usuário. Agora o
  serviço não repassa essa variável e os testes a apagam.
- Defeito achado no caminho: ao desligar com a API conectada, o serviço
  esperava para sempre as conexões fecharem. Agora encerra as sessões antes,
  e isso fecha as conexões.
- Defeito achado no caminho: o primeiro ensaio com o Claude de verdade apareceu
  no painel do usuário como sessão de terminal. Ensaio passou a usar um
  `claude` falso.
