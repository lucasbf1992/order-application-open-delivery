# Discovery: autenticação e merchant com um único consumidor (Arquiteto)

Estado: **análise**, sem código alterado. Base: commit `a2a257e` e spec `docs/spec/opendelivery-1.7.1.yaml`.

## Cenário do usuário

A Ordering Application (OA) será consumida **sempre por uma única API**, que funciona como um hub.
Pergunta: dá para simplificar a autenticação? Precisamos de merchant?

## Como está hoje

1. `make merchant` cria um merchant e gera `clientId`/`clientSecret` aleatórios.
2. O usuário copia esses valores para o sistema consumidor.
3. O consumidor chama `POST /oauth/token` e usa o token Bearer nas rotas.
4. Cada token pertence a um merchant: polling, pedidos e ações são isolados por merchant.

Código envolvido: `services/tokens.py` (39 linhas), `api/deps.py` (40), `services/merchants.py` (175),
tabelas `merchants` e `tokens`.

## O que a spec 1.7.1 obriga (e não dá para tirar)

| Ponto | Onde na spec | Consequência |
|---|---|---|
| OAuth2 client credentials em `POST /oauth/token` e Bearer nas rotas da OA | `securitySchemes.OAuth2`, `getToken` | o token continua; trocar por chave fixa sai do padrão |
| Credencial **por merchant**, mesmo que vários merchants usem o mesmo Software Service | `securitySchemes.OAuth2`, "Parametrizations" | um hub com N lojas precisa de N credenciais na 1.7.1 |
| `x-polling-merchants`: "only return data from the authenticated merchant, since authentication occurs per merchant" | `pollingEvents` | não existe, na 1.7.1, um token que veja várias lojas |
| `Order.merchant.id` e `merchant.name` obrigatórios | schema `Order` | todo pedido precisa de um merchant |
| Webhook com `X-App-MerchantId` e assinatura HMAC com o `client_secret` | `newEvent`, "Webhook Headers" | o merchant e o segredo continuam existindo |
| Cardápio por merchant (`GET /v1/merchant`, uma URL por loja) | `getMerchant` | os itens do pedido vêm do merchant |

**Conclusão:** o merchant não pode sumir; ele faz parte do contrato. O que dá para simplificar é
**como ele é criado e configurado**.

## Opções

| Opção | Como fica | Segue a 1.7.1 | Esforço |
|---|---|---|---|
| **A. Manter** | `make merchant` gera credencial aleatória; vários merchants possíveis | ✓ | nenhum |
| **B. Merchant fixo por configuração** (recomendada se for uma loja) | o `.env` define `OA_CLIENT_ID`, `OA_CLIENT_SECRET`, `OA_MERCHANT_ID`, `OA_MERCHANT_NAME` e, se quiser, a URL do cardápio e do webhook. Na subida, a OA cria ou atualiza esse merchant. Os dois lados usam valores que você escolhe; sem `make merchant` e sem copiar segredo gerado | ✓ | pequeno: 1 tarefa |
| C. Sem OAuth (chave fixa ou sem autenticação) | o consumidor chama as rotas direto | — (quebra o padrão; seu sistema não seria testado no fluxo de token) | pequeno, mas descartada pela regra "seguir o padrão" |
| D. Um token para várias lojas (hub) | uma credencial enxerga todos os merchants | — (a 1.7.1 diz que a autenticação é por merchant) | médio; descartada |

### Detalhe da opção B

- `config.py`: novos campos opcionais `client_id`, `client_secret`, `merchant_id`, `merchant_name`,
  `merchant_url`, `orders_webhook_url` (a `merchant_api_key` já existe).
- `merchants.py`: uma função `ensure_configured()` chamada no `lifespan` que cria ou atualiza o merchant
  com esses valores. Se as variáveis não estiverem definidas, nada muda (o fluxo atual continua).
- `tokens.py`, `deps.py`, polling, pedidos e webhook: **sem mudança**. O isolamento por merchant continua.
- O onboarding (`PUT /v1/merchantOnboarding`) continua funcionando e pode sobrescrever URL e webhook.
- `MERCHANT=` nos comandos `make` já é opcional quando há um só merchant.
- Sem interface nova nem camada nova (regra da §3.1).
- Testes: subir com as variáveis e obter token com a credencial do `.env`; subir sem elas e manter o comportamento atual; reiniciar sem duplicar.

## Dúvida que decide o caminho

**A API que consome a OA representa uma loja só ou várias lojas (hub de verdade)?**

- **Uma loja:** opção B. Fica bem mais simples e continua no padrão.
- **Várias lojas:** pela 1.7.1, cada loja precisa da sua credencial e do seu token. Dá para simplificar
  a configuração do mesmo jeito (lista de merchants no `.env` ou num arquivo), mas não dá para ter um token só.

## Recomendação inicial

Opção B, se for uma loja. Implementação: 1 tarefa pequena, depois Revisor, QA e PO, num branch com PR.

## Requisitos do usuário: modo hub (decisão final, substitui as opções E e B)

Requisitos dados pelo usuário:
- R1. O webhook vai **sempre para a mesma URL**, de qualquer loja.
- R2. O polling devolve eventos de **todas as lojas, independentemente do token**.

### Desenho (o mais simples que atende)

- **Uma credencial só**, no `.env`: `OA_CLIENT_ID`, `OA_CLIENT_SECRET`. O fluxo de token da spec
  (`POST /oauth/token` + Bearer) continua igual para o hub. O token não pertence a nenhuma loja.
- **Loja vira dado**, sem credencial própria: é criada pelo onboarding (`PUT /v1/merchantOnboarding?merchantId=`
  com qualquer id válido) ou por `make merchant`. O cardápio continua por loja.
- **Sem isolamento por loja**: polling, ack, consulta de pedido, ações e `merchantStatus` valem para qualquer loja.
  `x-polling-merchants` (cabeçalho que já existe na 1.7.1) filtra as lojas quando enviado.
- **Webhook único**: `OA_WEBHOOK_URL`, assinatura HMAC com `OA_CLIENT_SECRET`, `X-App-MerchantId` = loja do evento.
- `make pedido MERCHANT=<id>`; sem `MERCHANT` e com várias lojas, sorteia uma e mostra qual (escolha minha).
- Some código: credencial por loja, `own_merchant` e filtros por loja. Nada de camada ou interface nova.

### Desvios da 1.7.1 (aceitos por serem requisitos)

| # | Desvio | Na spec |
|---|---|---|
| D1 | Uma credencial para todas as lojas e polling de todas | credencial por merchant; `x-polling-merchants` "só devolve o merchant autenticado" nesta versão |
| D2 | `POST /v1/menuUpdated` recebe `?merchantId=` (sem ele, só quando há uma loja) | a rota não tem `merchantId`: a loja vinha do token |
| D3 | `ordersWebhookURL` do onboarding é ignorado | a URL do webhook é informada por loja |

O formato de todas as mensagens (Order, Event, cabeçalhos, assinatura) **não muda**.

### Efeito no backlog (PO)

Critérios de H1 ("um token não acessa outra loja"), H4 ("só eventos do merchant autenticado") e H6
("pedido de outro merchant → 404") deixam de valer e precisam ser reescritos na nova história H12.

## Resposta do usuário: várias lojas (histórico)

O consumidor é um hub e pode trazer **qualquer loja** do Software Service. A opção B (loja fixa) não
serve. Sem sair da 1.7.1, o hub continua pegando **um token por loja**. O que muda é que a loja
**não precisa ser cadastrada antes**.

### Opção E (recomendada): loja criada no primeiro token

- O `.env` ganha `OA_HUB_CLIENT_SECRET` e, se você quiser, `OA_HUB_WEBHOOK_URL`. Sem essas variáveis, tudo fica como hoje.
- O hub pede o token com `client_id = merchantId da loja` e `client_secret = OA_HUB_CLIENT_SECRET`.
- Se a loja ainda não existir, a OA cria a loja nesse momento (id = `client_id`, com as mesmas regras da spec:
  36–100 caracteres, só ASCII) e emite o token **daquela loja**.
- Daí para frente é o fluxo normal da spec, por loja: onboarding com URL do cardápio e webhook,
  `merchantStatus`, polling, ack e ações. O isolamento entre lojas continua.
- O webhook usa o webhook da loja (onboarding) ou, sem ele, `OA_HUB_WEBHOOK_URL`, sempre com
  `X-App-MerchantId` da loja e assinatura com o segredo.
- Pedidos: `make pedido MERCHANT=<id>`. Sem `MERCHANT` e com várias lojas, a OA **sorteia** uma loja e mostra
  qual foi (escolha minha, ajustável). O nome da loja no pedido vem do cardápio dela, ou do de exemplo.
- `make merchant` continua existindo para quem quiser credencial própria e aleatória.

**Por que segue a 1.7.1:** para o hub, nada muda no contrato: um `clientId` por loja, token por loja,
polling só da loja autenticada. A única concessão é interna: o **segredo é o mesmo** para todas as lojas.
Para uma ferramenta de teste local isso é aceitável. Se precisar de segredo diferente por loja, volta a ser
cadastro prévio (`make merchant`).

**O que não dá na 1.7.1:** um token só, enxergando todas as lojas. O próprio `x-polling-merchants` diz que
hoje a autenticação é por loja e que esse uso fica para versões futuras.

### Impacto no código (pequeno, sem abstração nova)

| Arquivo | Mudança |
|---|---|
| `config.py` | `hub_client_secret`, `hub_webhook_url` (opcionais) |
| `services/tokens.py` | em `issue`, se o `client_id` não existe e o segredo bate com o do hub, cria a loja e segue |
| `services/merchants.py` | reaproveita `create` (validação do id já existe); `find` sorteia quando há várias lojas sem `MERCHANT` |
| `services/webhook.py` | usa `hub_webhook_url` quando a loja não tem webhook próprio |
| testes | token cria loja; segunda chamada não duplica; segredo errado → 401; id inválido → 401; isolamento entre duas lojas; webhook com `X-App-MerchantId` certo |
| README / `.env.example` | roteiro do hub |

Estimativa: 1 tarefa (H12), depois Revisor, QA e PO, num branch com PR para você fazer o merge.
