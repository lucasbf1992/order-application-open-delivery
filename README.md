# Order Application Open Delivery

API que faz o papel de **Ordering Application** (app de pedidos) no padrão
**Open Delivery v1.7.1**, para testar um **Software Service** (PDV/ERP/sistema de loja).
Python 3.14, FastAPI e SQLite. É uma ferramenta de teste local, não um serviço de produção.

## Subir

Precisa do [uv](https://docs.astral.sh/uv/).

```bash
make setup
cp .env.example .env   # opcional
make run               # http://localhost:8100  (Swagger em /docs)
```

## Roteiro para testar seu sistema

Deixe o `make run` aberto e use outro terminal.

1. **Crie o merchant** (a loja). Sem `MERCHANT_ID`, um id é gerado e seu sistema precisa usá-lo.

   ```bash
   make merchant MERCHANT_ID=<id da loja no seu sistema>
   ```

2. **Configure no seu sistema** a URL base `http://localhost:8100`, o `clientId`, o `clientSecret`
   e o `X-App-Id` mostrados.

3. **Ligue o cardápio e o webhook**, de um destes jeitos:
   - seu sistema chama `PUT /v1/merchantOnboarding`; ou
   - você informa na criação: `make merchant ... URL=<URL completa do GET /v1/merchant>`
     `WEBHOOK=<URL completa do newEvent>`. A API key do seu sistema, se houver, vai em
     `OA_MERCHANT_API_KEY` no `.env`.

   `make cardapio` força a leitura e mostra o resultado. Sem cardápio válido na spec, os pedidos
   saem do [cardápio de exemplo](src/oa/data/cardapio_exemplo.json), com ids próprios.

4. **Gere pedidos** e deixe seu sistema agir (`confirm`, `dispatch` etc.).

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

`PEDIDO` aceita o UUID ou o número curto (`0001`). Com mais de um merchant, use `MERCHANT=<id>`.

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
- Webhook: assinado em `X-App-Signature` (HMAC-SHA256 do corpo com o `clientSecret`), 3 tentativas.
- As rotas `/sim/*` (usadas pelo `make`) são fora da spec e só aceitam chamadas da própria máquina.

## Documentação

[Plano](docs/PLANO.md) · [Backlog](docs/BACKLOG.md) · [Arquitetura](docs/ARQUITETURA.md) ·
[Tarefas](docs/TAREFAS.md) ·
especificação usada: [Open Delivery 1.7.1](docs/spec/opendelivery-1.7.1.yaml), publicada pela
[Abrasel](https://abrasel-nacional.github.io/opendelivery/).
