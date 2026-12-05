# Order Application Open Delivery

API que faz o papel de **Ordering Application** (app de pedidos) no padrão
**Open Delivery v1.7.1**, para testar um **Software Service** (PDV/ERP/sistema de loja ou um **hub** de várias lojas).
Python 3.14, FastAPI e SQLite. É uma ferramenta de teste local, não um serviço de produção.

## Subir

Precisa do [uv](https://docs.astral.sh/uv/).

```bash
make setup
cp .env.example .env   # opcional: sem .env, valem os padrões
make run               # http://localhost:8100  (Swagger em /docs)
```

> **Vindo da versão anterior?** Rode `make reset` antes de subir: o banco antigo não é migrado, e a
> API se recusa a subir com ele, avisando.

## Modo hub

O consumidor é um só (o hub) e atende qualquer loja:

- **uma credencial** (`OA_CLIENT_ID` e `OA_CLIENT_SECRET` no `.env`) para todas as lojas, mantida
  mesmo após `make reset`; ao trocá-la, reinicie a API e peça um token novo: os anteriores passam a
  dar 401;
- o **polling**, o ack, a consulta de pedido e as ações valem para todas as lojas; o cabeçalho
  `x-polling-merchants` filtra o polling;
- **um webhook** (`OA_WEBHOOK_URL`) recebe os eventos de todas, assinado com `OA_CLIENT_SECRET`;
  a loja vem em `X-App-MerchantId`;
- a loja é criada pelo `PUT /v1/merchantOnboarding` do hub ou por `make merchant`.

### Desvios da spec 1.7.1

| # | Aqui | Na spec |
|---|---|---|
| D1 | uma credencial e um polling para todas as lojas | uma credencial por loja |
| D2 | `POST /v1/menuUpdated?merchantId=` (dispensável com uma só loja) | a loja vem do token |
| D3 | `ordersWebhookURL` do onboarding é ignorado | webhook informado por loja |

O formato de pedido, evento e cabeçalhos é o da 1.7.1.

## Configuração

Vem do ambiente ou do `.env`. O valor definido sempre prevalece; variável ausente ou vazia usa o padrão.

| Variável | Padrão |
|---|---|
| `OA_CLIENT_ID` | `hub-local` |
| `OA_CLIENT_SECRET` | `hub-local-secret` |
| `OA_WEBHOOK_URL` | sem padrão: vazia = sem webhook |
| `OA_MERCHANT_API_KEY` | sem padrão: vazia = sem API key |
| `OA_PORT` | `8100` |
| `OA_PUBLIC_BASE_URL` | `http://localhost:8100` |
| `OA_DB_PATH` | `data/oa.sqlite` |
| `OA_TOKEN_TTL` | `3600` (segundos) |
| `OA_WEBHOOK_ENABLED` | `true` |
| `OA_WEBHOOK_TIMEOUT` | `5` (segundos) |
| `OA_WEBHOOK_RETRIES` | `3` (tentativas) |
| `OA_MERCHANT_TIMEOUT` | `10` (segundos) |
| `OA_TAXA_ENTREGA` | `5.00` |
| `OA_AUTO_AVANCO` | `false` |
| `OA_AUTO_INTERVALO` | `10` (segundos) |
| `OA_SIM_ENABLED` | `true` |

> ⚠️ A credencial padrão está em repositório público. Enquanto `OA_CLIENT_SECRET` for o padrão, o
> token e as rotas `/v1/*` **só aceitam chamadas desta máquina**; as demais recebem 403. Além disso,
> **em todas as rotas** (inclusive `/sim/*`, `/health` e `/docs`) o cabeçalho `Host` precisa ser
> `localhost`, `127.0.0.1` ou `[::1]`, com ou sem porta: isso impede que um site aberto no navegador
> alcance a API apontando o próprio nome para a sua máquina (DNS rebinding). O `make run` escuta
> somente IPv4; use `localhost` ou `127.0.0.1`. Para acessar de outra máquina, de um contêiner, pelo
> IP de rede ou por outro nome, **defina um `OA_CLIENT_SECRET` seu**: com ele, qualquer `Host` é aceito. Faça o mesmo antes de expor a API por túnel ou proxy local: para ela,
> essas chamadas chegam desta máquina.

## Roteiro para testar seu sistema

Deixe o `make run` aberto e use outro terminal.

1. **Configure no seu sistema** a URL base `http://localhost:8100` e a credencial (`OA_CLIENT_ID` e `OA_CLIENT_SECRET`; veja os padrões acima).
   O `X-App-Id` aparece no `make merchant`.

2. **Crie as lojas**, de um destes jeitos:
   - seu sistema chama `PUT /v1/merchantOnboarding?merchantId=<id da loja>`; ou
   - `make merchant [MERCHANT_ID=<id>] [NOME=] [URL=<URL completa do GET /v1/merchant>]`. Sem
     `MERCHANT_ID`, um id é gerado. A API key do seu sistema, se houver, vai em
     `OA_MERCHANT_API_KEY` no `.env`.

3. **Leia o cardápio** de cada loja: o onboarding já lê; `make cardapio MERCHANT=<id>` força a
   leitura. Sem cardápio válido na spec, os pedidos saem do
   [cardápio de exemplo](src/oa/data/cardapio_exemplo.json), com ids próprios.

4. **Gere pedidos** (`make pedido MERCHANT=<id>`) e deixe seu sistema agir (`confirm`, `dispatch`
   etc.). Sem `MERCHANT` e com várias lojas, uma das abertas é sorteada e mostrada.

## Comandos

| Comando | Efeito |
|---|---|
| `make pedido [TIPO=DELIVERY\|TAKEOUT\|INDOOR] [ENTREGA=MERCHANT\|MARKETPLACE] [PAGAMENTO=CREDIT\|CASH\|PIX]` | gera um pedido e o evento `CREATED` |
| `make pedidos N=10 [TIPO=]` | gera vários |
| `make status [PEDIDO=]` | pedidos, eventos, ack e envios de webhook |
| `make concluir PEDIDO=` | conclui |
| `make entregue PEDIDO=` | entregue, quando a entrega é do marketplace |
| `make cancelar PEDIDO= [MODO=handshake\|direto]` | o cliente cancela |
| `make aceitar-cancelamento PEDIDO=` | aceita o cancelamento pedido pelo seu sistema |
| `make negar-cancelamento PEDIDO= [CODIGO=DISH_ALREADY_DONE\|OUT_FOR_DELIVERY] [MOTIVO=]` | nega |
| `make auto` | sobe a API com avanço automático |
| `make reset` | apaga o banco de teste |
| `make test` / `make lint` | testes e lint |

`PEDIDO` aceita o UUID ou o número curto (`0001`). Como o número recomeça em cada loja, use o UUID
quando ele se repetir. `make cardapio` pede `MERCHANT=<id>` quando há várias lojas.

## Comportamentos que podem surpreender

- **O webhook só avisa.** O evento só sai do polling com o ack, mesmo que o webhook tenha chegado.
  Descarte repetidos pelo `eventId`.
- ⚠️ **Filtrar o polling por `eventType` confirma automaticamente os outros tipos** (regra da spec):
  eles não voltam em consultas futuras. Para não perder eventos, consulte sem filtro.
- Os pedidos são sempre em reais (`BRL`); cardápio em outra moeda não é tratado.
- O que seu sistema envia em `confirm`, `dispatch` e no cancelamento aparece em
  `make status PEDIDO=`.
- **Ações opcionais fora do previsto são recusadas com 422**: `preparing` e `pickedUp` só em
  retirada (`TAKEOUT`); `delivered` só em entrega feita pela loja.
- O avanço automático só conclui pedidos entregues ou retirados e marca a entrega do marketplace.
  Nunca age pelo seu sistema nem mexe em cancelamento.
- Webhook: assinado em `X-App-Signature` (HMAC-SHA256 do corpo com `OA_CLIENT_SECRET`), 3 tentativas.
- As rotas `/sim/*` (usadas pelo `make`) são fora da spec e só aceitam chamadas da própria máquina.

## Documentação

[Plano](docs/PLANO.md) · [Backlog](docs/BACKLOG.md) · [Arquitetura](docs/ARQUITETURA.md) ·
[Tarefas](docs/TAREFAS.md) ·
especificação usada: [Open Delivery 1.7.1](docs/spec/opendelivery-1.7.1.yaml), publicada pela
[Abrasel](https://abrasel-nacional.github.io/opendelivery/).
