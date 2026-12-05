# Tarefas técnicas (Arquiteto)

Ordem de execução de cima para baixo. Cada tarefa entrega código + testes e deixa `make test` e
`make lint` verdes e segue os princípios de código da ARQUITETURA §3.1 (simples, SOLID com bom senso,
nenhuma interface sem justificativa). Referências: [ARQUITETURA.md](ARQUITETURA.md) (seção entre parênteses) e
[BACKLOG.md](BACKLOG.md) (história). **Estado: T01–T32 concluídas** (revisão, QA e conferência do PO no commit c128106).

## Fase 0 – Base

| # | Tarefa | Pronto quando | Hist. |
|---|---|---|---|
| T01 | Esqueleto: `pyproject.toml` (uv, Python 3.14, dependências da §2), `src/oa`, `GET /health`, Makefile com `setup`, `run` (porta 8100), `test`, `lint` | `make run` sobe em :8100 e `/health` responde 200 | base |
| T02 | `config.py` (OA_*), `.env.example`, `db.py`, `models.py` (§4), `create_all` na subida, `app_id` persistido, `make reset` | banco criado na subida; `app_id` igual entre reinícios | base |
| T03 | `errors.py`: respostas `application/problem+json` (`Error`, `CancellationError`); erro de validação vira 400 | teste: corpo inválido → 400 no formato `Error` | base |
| T04 | `spec.py`: carrega o YAML e valida um JSON contra `components/schemas/<Nome>` | teste valida o exemplo `merchantExample` da spec e recusa um JSON quebrado | base |

## Fase 1 – Autenticação e merchant (H1, H2, H11)

| # | Tarefa | Pronto quando | Hist. |
|---|---|---|---|
| T05 | `/sim/merchants` + `make merchant` (MERCHANT_ID, NOME, URL, WEBHOOK; API key só por `OA_MERCHANT_API_KEY`); `/sim` só de 127.0.0.1 | comando mostra clientId/clientSecret/X-App-Id; segundo merchant recebe credencial diferente | H1, H11 |
| T06 | `POST /oauth/token` (form-urlencoded) | credencial válida → `TokenResponse` válido na spec; inválida → 401 | H1 |
| T07 | Dependência Bearer (hash do token, validade) + regra de isolamento (403 merchantId diferente; 404 recurso de outro merchant) | testes 401 sem token, token vencido, token de outro merchant | H1 |
| T08 | `PUT /v1/merchantOnboarding` (201 primeiro cadastro com `orderingAppMerchantId`, 204 atualização, 403) | dados gravados; leitura disparada | H2 |
| T09 | Leitor de `GET /v1/merchant`: `X-API-KEY`, timeout, validação contra `Merchant`, PROCESSING/SUCCESS/FAIL, TTL; `make cardapio` | testes com respx: sucesso, 403/404/timeout do SS e JSON inválido → FAIL com `moreInfo` | H2 |
| T10 | `GET /v1/merchantStatus` | devolve `MerchantStatus` válido; 404 se nunca lido; 403 merchant diferente | H2 |
| T11 | `POST /v1/menuUpdated` + alias `/v1/merchantUpdate`: vazio → relê; só `merchantStatus` → grava; parcial → relê | 204 nos três casos; `entityType` sem `updatedObjects` → 400 | H2 |

## Fase 2 – Pedidos e eventos (H3, H4, H5, H6)

| # | Tarefa | Pronto quando | Hist. |
|---|---|---|---|
| T12 | `cardapio_exemplo.json` (Merchant válido, DELIVERY/TAKEOUT/INDOOR, grupo de opção obrigatório, SUM/MAX/AVG) | passa na validação da spec | H3 |
| T13 | `catalog.py`: serviço → menu → categorias → ofertas → itens/opções disponíveis | testes com o cardápio de exemplo e com um sem o tipo pedido | H3 |
| T14 | `order_factory.py`: itens, opções (min/max, priceMethod), totais, taxa, pagamento, cliente, endereço, bloco por tipo, flags `send*` (§8) | para os 3 tipos e 3 pagamentos: `Order` válido na spec e totais/pagamentos batem; caso do exemplo de priceMethod da spec = 70,50 | H3 |
| T15 | `events.py`: cria evento, atualiza `lastEvent`, agenda entrega; `Event` válido na spec com `orderURL` | teste de contrato por tipo de evento | H3, H4 |
| T16 | `/sim/pedidos` + `make pedido` / `make pedidos N=`; usa cardápio válido (relê se TTL venceu) ou o de exemplo, avisando | pedido gravado com evento `CREATED`; tipo não oferecido → erro claro | H3 |
| T17 | `GET /v1/events:polling` (200/204, ordem, limite 1000, `eventType` com auto-ack dos demais, `x-polling-merchants`) | testes dos filtros e do isolamento | H4 |
| T18 | `POST /v1/events/acknowledgment` (até 100, idempotente, desconhecidos ignorados) | evento confirmado não volta; >100 → 400 | H4 |
| T19 | `webhook.py`: corpo compacto, cabeçalhos, HMAC, fila por pedido, 3 tentativas, registro em `webhook_deliveries` | teste confere assinatura com o `client_secret`; falha registrada e evento segue no polling | H5 |
| T20 | Regra webhook × polling (Q1 decidida): webhook só avisa, evento só sai do polling com ack | teste: evento enviado com sucesso por webhook continua no polling até o ack | H5 |
| T21 | `GET /v1/orders/{orderId}` | 200 com `Order`; inexistente/outro merchant → 404 | H6 |

## Fase 3 – Status e cancelamento (H7, H8)

| # | Tarefa | Pronto quando | Hist. |
|---|---|---|---|
| T22 | `state_machine.py`: tabela de transições (§9) recusando ações opcionais fora do previsto (Q2), sem I/O | testes de todas as transições válidas e de exemplos inválidos | H7 |
| T23 | Rotas `confirm`, `preparing`, `readyForPickup`, `dispatch`, `pickedUp`, `delivered` (corpos `OrderConfirmed`/`OrderDispatched`) | 202 + evento; repetida/fora de ordem → 422 sem mudar o pedido | H7 |
| T24 | Ações do app: `make concluir`, `make entregue` | `CONCLUDED`/`DELIVERED` só nos estados da §9 | H7 |
| T25 | `requestCancellation` (SS) → `CANCELLATION_REQUESTED`; 422 com `CancellationError` | testes: pedido final, pedido já pendente | H8 |
| T26 | `make aceitar-cancelamento` / `make negar-cancelamento` → `CANCELLED` / `CANCELLATION_REQUEST_DENIED` | metadata conforme A3 | H8 |
| T27 | `make cancelar` (handshake → `ORDER_CANCELLATION_REQUEST`; direto → `CANCELLED`) | eventos com code `CONSUMER_CANCELLATION_REQUESTED` | H8 |
| T28 | `acceptCancellation` / `denyCancellation` (SS) → `CANCELLED` / `CANCELLED_DENIED` | 204; sem pedido do app pendente → 422 | H8 |

## Fase 4 – Acompanhamento, automação e entrega (H9, H10, H11)

| # | Tarefa | Pronto quando | Hist. |
|---|---|---|---|
| T29 | `GET /sim/status` + `make status [PEDIDO=]` (aceita UUID ou displayId) | mostra estado, eventos com ack/webhook e tentativas | H9 |
| T30 | Testes ponta a ponta com SS falso: token → onboarding → leitura → pedido → polling/ack → confirm … → CONCLUDED (DELIVERY e TAKEOUT); cancelamento nos dois sentidos; webhook assinado | `make test` verde | H9 |
| T31 | `auto.py`: avanço automático (§11), `make auto` | desligado não faz nada; ligado conclui após entregue, nunca chama ação do SS e não toca em cancelamento (Q5) | H10 |
| T32 | README: roteiro para testar qualquer SS (o que configurar de cada lado), comandos, A5 e Q1; checagem de independência de outros projetos | roteiro executado do zero numa pasta limpa | H11 |

## Fase 5 – Modo hub (H12, requisito do usuário)

Desenho em [DISCOVERY-autenticacao.md](DISCOVERY-autenticacao.md), seção "Requisitos do usuário: modo hub".
Implementadas no branch `feat/modo-hub`; falta revisão, QA e conferência do PO.

| # | Tarefa | Pronto quando | Hist. |
|---|---|---|---|
| T33 | Credencial única: `OA_CLIENT_ID`, `OA_CLIENT_SECRET` (ausentes ou vazias usam o padrão); `/oauth/token` valida contra elas; tabela `tokens` sem `merchant_id`; colunas de credencial saem de `merchants` | token obtido com a credencial do `.env`; errada → 401 | H12 |
| T34 | Sem escopo por loja: polling e ack de todas as lojas (filtro opcional `x-polling-merchants`), pedido e ações de qualquer loja, `merchantStatus` de qualquer loja | testes com duas lojas: um token vê eventos e pedidos das duas | H12 |
| T35 | Loja como dado: onboarding cria a loja se não existir; `make merchant` só cria a loja (sem credencial); `menuUpdated` usa `?merchantId=` (D2), opcional quando há uma loja só | loja criada pelo onboarding recebe pedido | H12 |
| T36 | Webhook único: sempre `OA_WEBHOOK_URL`, assinado com `OA_CLIENT_SECRET`, `X-App-MerchantId` da loja do evento; `ordersWebhookURL` do onboarding é ignorado | teste confere URL, cabeçalho e assinatura para eventos de duas lojas | H12 |
| T37 | Ajustar testes de isolamento antigos (H1, H4, H6) aos novos critérios; README e `.env.example` com o roteiro do hub e os desvios D1–D3 | `make test` e `make lint` verdes; roteiro executado do zero | H12 |
| T38 | Sorteio de `make pedido(s)` só entre lojas abertas; mensagens para loja fechada e para todas fechadas | testes com loja fechada por `menuUpdated` e pela releitura do cardápio | H12 |
| T39 | Tokens anteriores deixam de valer quando a credencial muda | testes de troca, reinício sem troca e banco da versão anterior | H12 |

## Depois do MVP (não estimado)

`validateCode`, `tracking`, `PATCH /details`, `/v1/versions/orderingApp` (A10), pedido `ONDEMAND` +
`PREPARATION_REQUESTED`, `PICKUP_AREA_ASSIGNED`, pedido `SCHEDULED`, `menuUpdated` parcial com mescla
por id, respeito a `availabilities`, cenários de falha (evento duplicado, assinatura errada, atraso).
