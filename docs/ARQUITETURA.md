# Arquitetura (Arquiteto)

Fonte única: `docs/spec/opendelivery-1.7.1.yaml` (Open Delivery **v1.7.1**). Nada da 2.0.
Escopo e histórias: [PLANO.md](PLANO.md), [BACKLOG.md](BACKLOG.md). Tarefas: [TAREFAS.md](TAREFAS.md).
Estado: **implementada** (MVP). Decisões do usuário na seção 12.

> **Modo hub (H12):** o consumidor é um só, com uma credencial, um polling e um webhook para todas
> as lojas. Desvios D1–D3 na §5; desenho em [DISCOVERY-autenticacao.md](DISCOVERY-autenticacao.md).

## 1. Visão geral

```mermaid
flowchart LR
  subgraph OA["Ordering Application :8100"]
    API["API Open Delivery /oauth e /v1/*"]
    SIM["Simulador /sim/* (fora da spec)"]
    WK["Workers: webhook e avanço automático"]
    DB[("SQLite")]
  end
  CLI["make / python -m app.cli"] -->|HTTP localhost| SIM
  SS["Software Service testado"] -->|"token, onboarding, polling, ack, ações"| API
  API -->|GET /v1/merchant + X-API-KEY| SS
  WK -->|POST newEvent assinado| SS
  API --- DB
  SIM --- DB
  WK --- DB
```

- A API implementa só as rotas que a spec atribui à **Ordering Application** (tabela "Development" da spec).
- O `make` não mexe no banco: chama o simulador `/sim/*` na API em execução. Assim, a criação de
  eventos e o envio do webhook ficam num só lugar.
- O processamento das ações do Software Service é **síncrono**: a ação muda o estado, gera o evento
  e responde `202`. Ação repetida ou fora de ordem responde `422` (a spec prevê isso para
  processamento síncrono).

## 2. Stack

| Item | Escolha | Motivo |
|---|---|---|
| Linguagem | Python 3.14, gerido com `uv` | versão atual |
| Web | FastAPI + Uvicorn, porta **8100** | pedido do usuário |
| Banco | SQLite via SQLAlchemy 2 (async, `aiosqlite`) | simples; `create_all` na subida, **sem Alembic** (banco descartável, `make reset`) |
| HTTP de saída | `httpx` | leitura do cardápio e webhook |
| Validação | Pydantic v2 nos contratos + `openapi-schema-validator` com o próprio YAML | conformidade medida contra a spec, sem copiar schema à mão |
| Config | `pydantic-settings`, prefixo `OA_`, arquivo `.env`; variável ausente ou vazia usa o padrão | |
| Testes | `pytest`, `pytest-asyncio`, `respx` (Software Service falso) | |
| Lint | `ruff` | |

Sem dependência de outros projetos (nem import, nem caminho, nem dados).

## 3. Estrutura de pastas

```
order-application-open-delivery/
├── Makefile
├── pyproject.toml / uv.lock
├── .env.example
├── app/                       # pacote da aplicação (sem pasta src)
│   ├── main.py                # cria o FastAPI, middlewares, rotas e lifespan
│   ├── __main__.py            # `make run`: confere o banco e sobe o uvicorn
│   ├── cli.py                 # cliente do make: chama /sim na API em execução
│   ├── api/                   # camada HTTP
│   │   ├── deps.py            # Depends: sessão, autenticação, serviços (cadeia)
│   │   ├── network.py         # guarda do segredo padrão (origem e Host)
│   │   ├── presenters.py      # formato das respostas a partir dos modelos
│   │   └── routes/            # auth, merchant, events, orders, simulator (só HTTP)
│   ├── services/              # regras de negócio (sem FastAPI, sem httpx, sem SQL)
│   │   ├── auth_service.py    # credencial do hub, tokens e chave derivada
│   │   ├── merchant_service.py# loja: cadastro, onboarding, status, menuUpdated
│   │   ├── menu_service.py    # leitura de GET /v1/merchant e registro das tentativas
│   │   ├── order_creation.py  # gera pedidos de teste a partir do cardápio (H3, H12)
│   │   ├── order_service.py   # consulta e ações do pedido (máquina de estados)
│   │   ├── event_service.py   # cria, publica, polling e ack de eventos
│   │   ├── webhook_service.py # fila por pedido, assinatura, tentativas, registro
│   │   ├── auto_advance.py    # avanço automático (H10), nunca cancelamento (Q5)
│   │   ├── simulator_service.py # consultas do /sim (pedido, webhooks, corpos recebidos)
│   │   ├── startup.py         # app_id gerado uma vez
│   │   ├── catalog.py         # navega serviço→menu→categoria→oferta→item/opções
│   │   ├── order_factory.py   # monta o Order a partir do cardápio
│   │   └── state_machine.py   # transições como tabela de dados
│   ├── repositories/          # acesso ao banco: consultas e gravações, sem regra
│   ├── clients/               # HTTP de saída: cardápio (GET /v1/merchant) e webhook
│   ├── models/                # tabelas SQLAlchemy, um arquivo por assunto
│   ├── schemas/               # Pydantic: corpos recebidos (spec) e do simulador
│   ├── core/                  # config, database, errors, security, spec, clock
│   └── data/cardapio_exemplo.json   # Merchant válido na spec
├── tests/
│   ├── conftest.py            # fixtures: app, cliente, SS falso (respx)
│   ├── unit/                  # sem rotas: catálogo, fábrica, máquina, spec, cli, camadas
│   └── integration/           # rotas com a API e o SS falso
└── data/oa.sqlite             # gerado, fora do git
```

Dependências permitidas (testadas em `tests/unit/test_layers.py`):

```
api/routes → api/deps → services → repositories → models
                      ↘ clients        ↘ core
```

- `routes` não importa repositórios, clientes HTTP nem SQL; só recebe um serviço pelo `Depends`.
- `services` não importa FastAPI nem `httpx`. Consultas ficam em `repositories`.
- Só `clients/` e `cli.py` usam `httpx`; só `repositories/`, `models/` e `core/database.py` fazem consultas.
- Recursos de vida longa (banco, cliente HTTP, webhook) são criados no `lifespan` e expostos em
  `app.state`; configuração vem de `get_settings()` (cacheada). Testes trocam a configuração por
  `app.dependency_overrides`.

### 3.1 Princípios de código (regra do usuário)

Código limpo, SOLID aplicado com bom senso, simples de entender e de manter.
**Não criar interface/abstração sem necessidade justificada.**

| Princípio | Como aplicar aqui | O que evitar |
|---|---|---|
| Responsabilidade única (S) | Rotas só traduzem HTTP ↔ serviço (validar entrada, chamar um serviço, montar resposta). Regra de negócio fica em `services/`, um módulo por assunto; consultas, em `repositories/`. | Regra de negócio dentro da rota; SQL dentro do serviço; módulo "utils" genérico. |
| Aberto/fechado (O) | Transições ficam numa **tabela de dados** em `state_machine.py`; nova ação = nova linha, não novo `if`. | Hierarquia de classes de estado (padrão State) para 10 estados. |
| Liskov (L) e segregação (I) | Só se aplicam se surgir herança ou contrato com mais de uma implementação real. | Classes base "para o futuro". |
| Inversão de dependência (D) | Serviços recebem a sessão e os clientes pelo construtor; as rotas recebem serviços por `Depends`. Nos testes, a configuração é trocada por `dependency_overrides`, o SS falso é o `respx` e o banco é um arquivo temporário. | `Protocol`/ABC na frente de repositório, cliente HTTP ou sessão: há uma só implementação. |

Regras práticas:
- **Funções quando bastam.** Classe quando há dependências a receber (serviços, repositórios, clientes) ou estado a guardar (modelos, Settings).
- **Repositórios e clientes são classes concretas**, sem interface: cada um tem uma única implementação.
- **Interface (`Protocol`/ABC) só com justificativa escrita** no PR: pelo menos duas implementações reais
  em uso. Teste não é justificativa (usamos `respx` e SQLite temporário).
- **Sem camada de repositório**: os serviços usam a sessão SQLAlchemy direto; consultas repetidas viram
  função no próprio módulo do assunto.
- **Nomes do domínio da spec** (`order`, `event`, `merchant`, `ack`) no código; mensagens ao usuário em português.
- Funções curtas, um nível de abstração por função; sem comentário que repete o código; docstring só onde
  a regra vem da spec (citar a seção ou o item A1–A12).
- Sem código especulativo: nada do "Depois do MVP" entra antes da hora.
- Tipagem em tudo (`ruff` + anotações); erros de negócio por exceções próprias poucas e claras
  (`NotFound`, `InvalidTransition`, `Forbidden`), convertidas em `errors.py`.
- O Revisor usa esta seção como checklist.

## 4. Modelo de dados (SQLite)

| Tabela | Campos principais | Observação |
|---|---|---|
| `app_config` | `key`, `value` | guarda `app_id` (UUID gerado uma vez; vai em `X-App-Id` e `sourceAppId`) |
| `merchants` | `id` (merchantId do SS, 36–100), `ordering_app_merchant_id` (UUID nosso), `name`, `get_merchant_url`, `api_key`, `status` (AVAILABLE/UNAVAILABLE), `created_at` | a loja é só um dado, sem credencial própria (H12) |
| `merchant_reads` | `merchant_id`, `started_at`, `last_read`, `status` (PROCESSING/SUCCESS/FAIL), `more_info`, `ttl`, `payload_json`, `valid` | histórico de leituras; a última válida é o cardápio em uso |
| `tokens` | `token_hash` (HMAC-SHA256), `expires_at` | token em claro nunca é guardado; a chave do HMAC fica em `app_config` (`token_key`) |
| `orders` | `id` (UUID), `merchant_id`, `display_id`, `type`, `status`, `last_event`, `cancel_pending` (null/`SS`/`APP`), `cancel_request_json`, `payload_json` (Order completo), `created_at`, `updated_at` | o Order é guardado como documento; colunas só para filtro e estado |
| `events` | `event_id` (UUID), `order_id`, `merchant_id`, `event_type`, `created_at`, `metadata_json`, `origin` (APP/SS/AUTO), `acked_at` | fonte do polling e do webhook; só `acked_at` tira o evento do polling (envios ficam em `webhook_deliveries`) |
| `received_bodies` | `id`, `order_id`, `action`, `body`, `received_at` | corpos enviados pelo SS, vistos no `make status` |
| `webhook_deliveries` | `id`, `event_id`, `url`, `attempt`, `status_code`, `error`, `sent_at`, `duration_ms` | cada tentativa (H5, H9) |
| `display_seq` | contador por merchant | `displayId` curto e legível |

## 5. Autenticação

- `POST /oauth/token`: corpo `application/x-www-form-urlencoded` com `client_id`, `client_secret`,
  `grant_type=client_credentials`. Resposta `TokenResponse`: `access_token` (aleatório, 32 bytes),
  `token_type: "bearer"`, `expires_in` (padrão 3600, `OA_TOKEN_TTL`). Vários tokens podem valer ao mesmo tempo.
- Credencial inválida ou `grant_type` diferente: `401` com `Error` (a spec só lista 401/503 nessa rota).
- **Modo hub (H12, desvio D1):** uma só credencial, `OA_CLIENT_ID`/`OA_CLIENT_SECRET` (padrões
  `hub-local`/`hub-local-secret`; o log avisa quando o padrão público está em uso). O token não
  pertence a loja nenhuma.
- Enquanto o segredo for o padrão, `/oauth/token` e `/v1/*` só atendem conexões de loopback (`403`
  para as demais). A origem é a da conexão (`proxy_headers` desligado), nunca `X-Forwarded-For`.
- Também com o segredo padrão, todas as rotas exigem `Host` igual a `localhost`, `127.0.0.1` ou
  `[::1]`, com ou sem porta (`403` para os demais ou sem `Host`), contra DNS rebinding. É um
  middleware próprio (`api/network.py`), e não o `TrustedHostMiddleware`, para responder no schema
  `Error`, dizer como liberar e registrar a recusa. Com segredo próprio, não há filtro de `Host`.
- Troca de credencial: a chave dos tokens é derivada de `OA_CLIENT_ID` e `OA_CLIENT_SECRET` (scrypt
  com sal) e guardada com o sal. Na subida, se a credencial não confere, gera-se sal e chave novos:
  os tokens anteriores passam a dar `401`. Quem tiver o arquivo do banco pode tentar adivinhar um
  segredo fraco; use um longo e aleatório.
- Banco de versão anterior (tabelas diferentes): a API não sobe e manda rodar `make reset`.
- Demais rotas: `Authorization: Bearer <token>`; ausente, inválido ou vencido → `401`.
- Sem isolamento por loja: polling, ack, pedidos, ações e `merchantStatus` valem para todas.
- Loja criada pelo `merchantOnboarding` (id desconhecido e válido) ou por `make merchant`.
- D2: `menuUpdated` recebe `?merchantId=`, dispensável só com uma loja. D3: `ordersWebhookURL` é ignorado.
- `GET /v1/merchant` do SS: envia `X-API-KEY` quando houver `apiKey` no onboarding.
- `/sim/*`: sem token, mas só aceita chamadas de `127.0.0.1`; desligável com `OA_SIM_ENABLED=false`.

## 6. Rotas da spec implementadas (MVP)

| Rota | Sucesso | Erros principais | História |
|---|---|---|---|
| `POST /oauth/token` | 200 | 401 | H1 |
| `PUT /v1/merchantOnboarding?merchantId=` | 201 (primeiro cadastro, cria a loja se preciso; devolve `MerchantAPIInfo` + `orderingAppMerchantId`) / 204 (atualização) | 400, 401 | H2, H12 |
| `GET /v1/merchantStatus?merchantId=` | 200 `MerchantStatus` | 401, 404 (loja desconhecida ou nunca lida) | H2 |
| `POST /v1/menuUpdated?merchantId=` (+ alias `/v1/merchantUpdate`) | 204 | 400, 401, 404 | H2, H12 |
| `GET /v1/events:polling` | 200 lista de `Event` (máx. 1000) / 204 | 400, 401 | H4 |
| `POST /v1/events/acknowledgment` | 202 | 400 (>100 itens ou corpo inválido), 401 | H4 |
| `GET /v1/orders/{orderId}` | 200 `Order` | 401, 404 | H6 |
| `POST /v1/orders/{id}/confirm` · `preparing` · `readyForPickup` · `pickedUp` · `dispatch` · `delivered` | 202 | 400, 401, 404, 422 | H7 |
| `POST /v1/orders/{id}/requestCancellation` | 202 | 422 `CancellationError` | H8 |
| `POST /v1/orders/{id}/acceptCancellation` · `denyCancellation` | 204 | 422 | H8 |

Erros sempre `application/problem+json` no schema `Error` (`title`, `status`). Corpo inválido → `400`
(o padrão 422 do FastAPI é trocado, porque na spec 422 significa "estado não permite").

**Depois do MVP:** `validateCode`, `tracking`, `PATCH /details`, `/v1/versions/orderingApp`,
`PREPARATION_REQUESTED` (pedido `ONDEMAND`), `PICKUP_AREA_ASSIGNED`, pedido `SCHEDULED`,
`menuUpdated` parcial com mescla por id, cenários de falha.

## 7. Merchant e cardápio

1. A loja é criada pelo onboarding (id desconhecido) ou por `make merchant [MERCHANT_ID=]`; sem
   `MERCHANT_ID`, gera um UUID. Opcional: `URL=`; a API key vem de `OA_MERCHANT_API_KEY` no ambiente,
   nunca da linha de comando. O id tem 36–100 caracteres ASCII.
2. Onboarding (`PUT /v1/merchantOnboarding`) grava `getMerchantURL.baseURL` (tratado como **URL completa**
   do endpoint, como a spec descreve: "the URL for accessing the endpoint") e `apiKey` (`ordersWebhookURL` é ignorado, D3),
   e dispara a leitura em segundo plano.
3. Cardápio de outro merchant (`id` diferente) também é recusado. Leitura: `GET <url>` com `X-API-KEY`, timeout 10 s. Status `PROCESSING` → `SUCCESS` ou `FAIL`
   (`moreInfo` com o HTTP ou os primeiros erros de schema). O JSON é validado contra `Merchant` da spec.
   Cardápio que não segue a spec **não é usado** (decisão do usuário, Q4).
4. Releitura: no onboarding, em `menuUpdated` vazio, por `make cardapio`, e ao gerar pedido se o `TTL` venceu.
5. `menuUpdated` só com `merchantStatus`: grava o status sem reler. Com `entityType`/`updatedObjects`: no MVP
   relê o merchant inteiro (mescla parcial fica para depois).
6. Sem cardápio válido: usa `data/cardapio_exemplo.json` (ids próprios) e a saída do `make` avisa.

## 8. Geração do pedido (`Order`)

- Escolhe o `Service` `AVAILABLE` do tipo pedido (`TIPO=DELIVERY|TAKEOUT|INDOOR`); tipo não oferecido → erro no `make`.
- Caminho: `service.menuId` → `menu.categoryId` → `category.itemOfferId` → `itemOffer` → `item`.
  Só entidades `AVAILABLE`; `availabilities` são ignoradas no MVP (registrado).
- 1 a 3 itens, quantidade 1–2. Grupos de opção: escolhe ao menos `minPermitted`, no máximo `maxPermitted`;
  `optionsPrice` segue `priceMethod` (SUM/MAX/AVG, exemplo da spec vira teste).
- Preços em `Decimal`: `unitPrice` = `itemOffer.price.value`, `originalPrice` = `originalValue`,
  `totalPrice = quantity × (unitPrice + optionsPrice)`; `total.itemsPrice`, `otherFees`, `discount` (0),
  `orderAmount = itemsPrice + otherFees − discount`. Soma de `payments.methods` = `orderAmount`.
- Taxas: `DELIVERY_FEE` só em DELIVERY (`OA_TAXA_ENTREGA`, padrão 5.00, `receivedBy` MERCHANT). Moeda `BRL`.
- Pagamento (`PAGAMENTO=`): `PREPAID/CREDIT` (padrão), `PENDING/CASH` com `changeFor`, `PREPAID/PIX`.
- Por tipo: DELIVERY → `customer` + `delivery` (`deliveredBy` = `ENTREGA=MERCHANT|MARKETPLACE`, padrão MERCHANT,
  endereço de exemplo com coordenadas); TAKEOUT → `takeout` (mode DEFAULT); INDOOR → `indoor` (mode DEFAULT).
- `orderTiming=INSTANT`, `preparationStartDateTime = createdAt`, datas em UTC (`...Z`), `sourceAppId = app_id`,
  `category=FOOD`.
- Flags: `sendPreparing` e `sendPickedUp` = true só em TAKEOUT; `sendDelivered` = true só em DELIVERY com
  `deliveredBy=MERCHANT`; `sendTracking` = false (tracking fora do MVP).
- Ids: `items[].id` = `Item.id` do cardápio; `options[].id` = `Item.id` da opção (ver ambiguidade A6).
- Todo pedido gerado é validado contra `Order` da spec antes de ser gravado.

## 9. Máquina de estados e eventos

Estados = tipos de evento da spec. Eventos que o Software Service espera após cada ação vêm das
descrições das rotas ("It is expected to receive a `X` event after this action").

```mermaid
stateDiagram-v2
  [*] --> CREATED: app gera pedido
  CREATED --> CONFIRMED: SS confirm
  CONFIRMED --> PREPARING: SS preparing (TAKEOUT)
  CONFIRMED --> READY_FOR_PICKUP: SS readyForPickup
  PREPARING --> READY_FOR_PICKUP: SS readyForPickup
  CONFIRMED --> DISPATCHED: SS dispatch (DELIVERY)
  PREPARING --> DISPATCHED: SS dispatch (DELIVERY)
  READY_FOR_PICKUP --> DISPATCHED: SS dispatch (DELIVERY)
  READY_FOR_PICKUP --> PICKED_UP: SS pickedUp (TAKEOUT)
  DISPATCHED --> DELIVERED: SS delivered (deliveredBy MERCHANT) ou app (MARKETPLACE)
  DELIVERED --> CONCLUDED: app concluir
  PICKED_UP --> CONCLUDED: app concluir
  READY_FOR_PICKUP --> CONCLUDED: app concluir (TAKEOUT/INDOOR)
  CONCLUDED --> [*]
  CANCELLED --> [*]
```

**Ações do Software Service**

| Ação | Estados de origem | Condição | Evento gerado |
|---|---|---|---|
| `confirm` (corpo `OrderConfirmed`) | CREATED | — | `CONFIRMED` (metadata vazio) |
| `preparing` | CONFIRMED | `sendPreparing` | `PREPARING` |
| `readyForPickup` | CONFIRMED, PREPARING | — | `READY_FOR_PICKUP` |
| `dispatch` (corpo `OrderDispatched`, opcional) | CONFIRMED, PREPARING, READY_FOR_PICKUP | tipo DELIVERY | `DISPATCHED` |
| `pickedUp` | READY_FOR_PICKUP | `sendPickedUp` | `PICKED_UP` |
| `delivered` | DISPATCHED | `sendDelivered` | `DELIVERED` |
| `requestCancellation` (corpo `RequestCancelled`) | qualquer não final, sem cancelamento pendente | — | `CANCELLATION_REQUESTED` (metadata = code/reason do pedido) |
| `acceptCancellation` | pendente do APP | — | `CANCELLED` |
| `denyCancellation` (corpo `RequestDenied`) | pendente do APP | — | `CANCELLED_DENIED` |

**Ações do app (make ou avanço automático)**

| Comando | Quando | Evento |
|---|---|---|
| `make pedido` | — | `CREATED` |
| `make concluir` | DELIVERED, PICKED_UP, READY_FOR_PICKUP (não DELIVERY) | `CONCLUDED` |
| `make entregue` | DISPATCHED com `deliveredBy=MARKETPLACE` | `DELIVERED` |
| `make aceitar-cancelamento` | pendente do SS | `CANCELLED` |
| `make negar-cancelamento` | pendente do SS | `CANCELLATION_REQUEST_DENIED` |
| `make cancelar` (`MODO=handshake`, padrão) | não final | `ORDER_CANCELLATION_REQUEST` (code `CONSUMER_CANCELLATION_REQUESTED`) |
| `make cancelar MODO=direto` | não final | `CANCELLED` (cancelamento obrigatório, previsto na spec) |

Regras gerais:
- `CONCLUDED` e `CANCELLED` são finais; qualquer ação depois → `422`.
- Ação repetida (ex.: segundo `confirm`) → `422` sem novo evento.
- `requestCancellation` em pedido final ou com pedido de cancelamento já decidido → `422` `CancellationError`
  com `cancellationStatus` (`CANCELLED` ou `CANCELLATION_REQUEST_DENIED`).
- Com cancelamento pendente, as ações de status continuam aceitas (a spec não proíbe; ver A8).
- Cada evento atualiza `Order.lastEvent`. Eventos de cancelamento levam `metadata.reason` e `metadata.code`.
- `orderURL` = `{OA_PUBLIC_BASE_URL}/v1/orders/{orderId}` (padrão `http://localhost:8100`).

## 10. Entrega de eventos

**Polling** (`GET /v1/events:polling`)
- Devolve os eventos não confirmados de **todas as lojas** (D1), em ordem de criação, até 1000. Nenhum → `204`.
- `eventType` (repetível): devolve só esses tipos e **confirma automaticamente os demais**, como a spec manda.
- `x-polling-merchants`: quando enviado, filtra as lojas; o auto-ack do `eventType` fica restrito a elas.
- **Decisão do usuário (Q1):** o webhook só avisa. O evento **só sai do polling com o ack**, mesmo que
  o webhook tenha sido entregue com sucesso. O SS precisa tratar duplicidade pelo `eventId`, como a spec pede.

**Ack** (`POST /v1/events/acknowledgment`): lista de `{id, orderId, eventType}`, até 100. Marca `acked_at`.
Ack repetido é aceito; ids desconhecidos são ignorados e registrados; resposta `202`.

**Webhook** (`POST {OA_WEBHOOK_URL}`, o mesmo para todas as lojas)
- Só se `OA_WEBHOOK_ENABLED=true` e houver `OA_WEBHOOK_URL`; sem ela, só polling.
- Corpo: o `Event` em JSON compacto; os bytes assinados são exatamente os bytes enviados.
- Cabeçalhos: `Content-Type: application/json`, `X-App-Id: <app_id>`, `X-App-MerchantId: <merchantId>`,
  `X-App-Signature: hex minúsculo de HMAC-SHA256(OA_CLIENT_SECRET, corpo)`.
- Sucesso: `200` ou `204`. Falha (outro status, timeout 5 s, erro de rede): até 3 tentativas
  (esperas de 1 s e 5 s), todas registradas em `webhook_deliveries`. Com sucesso ou falha, o evento continua no polling até o ack.
- Envio em tarefa de fundo: a ação do SS recebe o `202` sem esperar o webhook; a ordem dos eventos
  do mesmo pedido é mantida (fila por pedido).

## 11. Simulador, Makefile e configuração

Rotas `/sim/*` (tag "Simulador – fora da spec", visíveis no Swagger `/docs`): merchants, leitura do
cardápio, pedidos, ações do app e status. O `make` chama essas rotas via `python -m app.cli`.
`MERCHANT=` é opcional quando existe uma única loja; em `make pedido(s)` com várias, uma loja aberta é sorteada e mostrada.

| Comando | Efeito |
|---|---|
| `make setup` | `uv sync` |
| `make run` | sobe a API em `0.0.0.0:8100` |
| `make test` / `make lint` | testes / ruff |
| `make reset` | apaga `data/oa.sqlite` (só dados de teste locais) |
| `make merchant [MERCHANT_ID= NOME= URL=]` | cria a loja (sem credencial); mostra `merchantId` e `X-App-Id` |
| `make cardapio [MERCHANT=]` | força a leitura de `GET /v1/merchant` e mostra o resultado |
| `make pedido [TIPO=DELIVERY ENTREGA=MERCHANT PAGAMENTO=CREDIT MERCHANT=]` | gera pedido + `CREATED` |
| `make pedidos N=10 [TIPO=]` | gera N pedidos (tipo aleatório entre os oferecidos se `TIPO` vazio) |
| `make concluir PEDIDO=` · `make entregue PEDIDO=` | ações do app |
| `make cancelar PEDIDO= [MODO=handshake\|direto]` | cliente cancela |
| `make aceitar-cancelamento PEDIDO=` · `make negar-cancelamento PEDIDO=` | resposta do app ao pedido do SS |
| `make status [PEDIDO=]` | pedidos, estado, eventos (ack/webhook) e tentativas de webhook |
| `make auto` | sobe a API com avanço automático ligado |

`PEDIDO=` aceita o UUID ou o `displayId`.

Variáveis (`.env.example`): `OA_CLIENT_ID=hub-local`, `OA_CLIENT_SECRET=hub-local-secret`, `OA_WEBHOOK_URL` (sem padrão), `OA_PORT=8100`, `OA_PUBLIC_BASE_URL`, `OA_DB_PATH`, `OA_TOKEN_TTL=3600`,
`OA_WEBHOOK_ENABLED=true`, `OA_WEBHOOK_TIMEOUT=5`, `OA_WEBHOOK_RETRIES=3`, `OA_TAXA_ENTREGA=5.00`,
`OA_AUTO_AVANCO=false`, `OA_AUTO_INTERVALO=10`,
`OA_SIM_ENABLED=true`, `OA_MERCHANT_TIMEOUT=10`, `OA_MERCHANT_API_KEY` (sem padrão).

**Avanço automático (H10)**, desligado por padrão. Ligado, a cada `OA_AUTO_INTERVALO` segundos:
DELIVERED/PICKED_UP → CONCLUDED; DISPATCHED com MARKETPLACE → DELIVERED. Pedido com cancelamento pendente não avança. Nunca executa ações do SS
(`confirm`, `dispatch` etc.). **Não mexe em cancelamento** (decisão do usuário, Q5): não cancela pedido,
não aceita nem nega pedido de cancelamento; isso fica só nos comandos manuais do `make`.

## 12. Dúvidas respondidas pelo usuário

| # | Dúvida | Recomendação |
|---|---|---|
| Q1 | Evento entregue por webhook com sucesso (200/204) deve sair do polling? A spec diz que ack não se aplica a webhook, mas não diz se o evento continua no polling. | **Decidido pelo usuário: não sai.** O webhook só avisa; o evento só sai do polling com o ack. Sem configuração. |
| Q2 | Ações opcionais fora do previsto (`preparing` em DELIVERY, `pickedUp` fora de TAKEOUT, `delivered` com entrega MARKETPLACE): recusar ou aceitar? | **Decidido pelo usuário: recusar** (422). Sem configuração. |
| Q3 | Quem define o `merchantId`? | **Decidido pelo usuário:** vem do SS (onboarding) ou de `make merchant MERCHANT_ID=`; sem ele, a API gera um. |
| Q4 | Cardápio lido que não passa na validação da spec: usar assim mesmo ou não? | **Decidido pelo usuário: não usar**, tem que seguir a spec (status FAIL com os erros); pedidos usam o último válido ou o de exemplo. |
| Q5 | Pedido de cancelamento feito pelo SS, com avanço automático ligado: aceitar ou negar? | **Decidido pelo usuário: nenhum dos dois, por enquanto.** O automático não toca em cancelamento; o pedido fica esperando `make aceitar/negar-cancelamento`. |

## 13. Ambiguidades da spec 1.7.1 e como tratamos

| # | Ponto na spec | Tratamento |
|---|---|---|
| A1 | Tabela geral cita `POST /merchantUpdate`, mas a rota definida é `POST /v1/menuUpdated`. | Implementar `/v1/menuUpdated` e alias `/v1/merchantUpdate`. |
| A2 | `denyCancellation` diz que gera `CANCELLATION_DENIED`, que não existe no enum. | Gerar `CANCELLED_DENIED` (definido como recusa do SS ao pedido do app). |
| A3 | Metadata de `CANCELLED_DENIED` exige `code` do enum de cancelamento, que não tem os códigos de recusa (`DISH_ALREADY_DONE`, `OUT_FOR_DELIVERY`). | `code` = código do pedido original (`CONSUMER_CANCELLATION_REQUESTED`); `reason` = texto e código da recusa. Mesmo critério em `CANCELLATION_REQUEST_DENIED`. |
| A4 | Enum de `eventType` no polling não traz `PREPARATION_REQUESTED` (que existe em Event e Ack). | Aceitar o valor no filtro. |
| A5 | Filtro `eventType` "confirma automaticamente" os eventos não pedidos. | Seguir a spec literalmente; documentar no README, porque pode surpreender. |
| A6 | `Order.items[].id` é "unique identifier of the item" (uuid), sem dizer se é do cardápio ou da linha do pedido. | Usar `Item.id` do cardápio (coerente com `outOfStockItems`/`invalidItems` do cancelamento); `externalCode` também vai. |
| A7 | `getMerchantURL.baseURL` tem nome de base, mas a descrição diz URL do endpoint. | Usar como URL completa, sem acrescentar caminho. |
| A8 | Spec não diz se ações de status são aceitas com cancelamento pendente. | Aceitar. |
| A9 | `ack` lista 404, sem dizer quando. | Ignorar ids desconhecidos e responder 202 (ack é idempotente). |
| A10 | `/v1/versions/orderingApp` só tem versões até `1.6.0` no enum. | Fora do MVP; ao implementar, decidir com o usuário. |
| A11 | `/oauth/token` não lista 400. | Credencial ou `grant_type` inválidos → 401. |
| A12 | `preparing`/`pickedUp` descritos só para TAKEOUT; INDOOR não é citado. | Ligado a Q2: só onde a flag `send*` for true. |

## 14. Requisitos não funcionais

- Local, sem Docker; um processo; SQLite com WAL.
- Datas UTC RFC 3339; valores monetários `Decimal`, 2 casas.
- Logs no console: chamadas recebidas do SS (rota, merchant, status) e envios de webhook; sem segredos e sem token.
- Testes de contrato: todo `Order`, `Event`, `MerchantStatus`, `TokenResponse` produzido é validado contra o YAML.
- Desempenho: o necessário para `make pedidos N=100` em poucos segundos; sem meta formal.
