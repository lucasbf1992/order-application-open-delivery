# Backlog (prioridade de cima para baixo)

## H1. Autenticar o Software Service
Como integrador, quero obter um token para chamar a API.
- Credencial válida em `POST /oauth/token` devolve token no formato da spec.
- Credencial inválida devolve 401; rota protegida sem token válido devolve 401.
- ~~Um token não acessa dados de outro merchant.~~ Substituído pela H12.

## H2. Vincular merchant e ler cardápio
- `merchantOnboarding` guarda URL e API key do merchant.
- Após onboarding ou `menuUpdated`, a API lê `GET /v1/merchant` e valida contra a spec.
- `merchantStatus` mostra o resultado, inclusive o erro quando a leitura falha.

## H3. Gerar pedidos
- `make pedido` cria um pedido válido no schema `Order`, com itens e preços do cardápio lido e totais coerentes.
- Aceita tipo DELIVERY, TAKEOUT ou INDOOR (somente os que o merchant oferece).
- Gera o evento `CREATED`.
- Merchant sem cardápio lido usa o cardápio de exemplo e avisa isso na saída.

## H4. Entregar eventos por polling
- Eventos pendentes voltam no polling até receberem ack; depois não voltam.
- Sem eventos, resposta conforme a spec; filtros `eventType` e `x-polling-merchants` funcionam.
- ~~Só aparecem eventos do merchant autenticado.~~ Substituído pela H12.

## H5. Entregar eventos por webhook
- Cada evento é enviado a `POST /v1/newEvent` com os cabeçalhos da spec e assinatura HMAC correta.
- Falha no envio fica registrada e o evento continua disponível no polling.

## H6. Consultar o pedido
- `GET /v1/orders/{orderId}` devolve o pedido completo; pedido inexistente devolve 404 (o isolamento por merchant saiu na H12).

## H7. Mudar status do pedido
- Cada ação válida muda o status e gera o evento correspondente.
- Transição inválida é recusada com o erro previsto na spec, sem mudar o pedido.

## H8. Cancelamento
- Software Service pede cancelamento: o app aceita (`CANCELLED`) ou nega (`CANCELLATION_REQUEST_DENIED`).
- Cliente pede (`make cancelar`): gera `ORDER_CANCELLATION_REQUEST`; o aceite gera `CANCELLED`, a recusa gera `CANCELLED_DENIED`.

## H9. Acompanhar o teste
- `make status` mostra pedido, histórico de eventos, ack e envios de webhook.
- Teste automatizado percorre um pedido de `CREATED` a `CONCLUDED` e um cancelamento.

## H10. Avanço automático (opcional)
- Desligado por padrão; ligado, executa os eventos do lado do app em intervalos configuráveis (ex.: concluir após entregue).
- Nunca executa ações que cabem ao Software Service (ex.: `confirm`).

## H11. Independência do alvo
- Qualquer Software Service conforme a spec funciona só com configuração (credencial, URL, API key).

## H12. Modo hub (requisito do usuário)
Como consumidor único (hub) de várias lojas, quero uma só credencial e um só webhook, para testar sem
cadastrar credencial por loja. Desenho: [DISCOVERY-autenticacao.md](DISCOVERY-autenticacao.md); tarefas T33–T37.

Credencial
- `OA_CLIENT_ID` e `OA_CLIENT_SECRET` no `.env` valem em `POST /oauth/token` e continuam valendo após `make reset`.
- Credencial errada ou rota protegida sem token válido devolve 401.
- Enquanto o segredo em uso for o padrão público, `/oauth/token` e as rotas protegidas (inclusive onboarding) só aceitam chamadas da própria máquina; remoto recebe 403 com mensagem clara. Com segredo definido pelo usuário, o acesso pela rede é permitido. `X-Forwarded-For` não conta.
- Ainda com o segredo padrão, todas as rotas (inclusive o simulador usado pelo `make`) só aceitam o cabeçalho `Host` `localhost`, `127.0.0.1` ou `[::1]`, com ou sem porta; os demais recebem 403 com mensagem clara (proteção contra DNS rebinding). Com segredo definido pelo usuário, qualquer `Host` é aceito.
- Ao mudar `OA_CLIENT_ID` ou `OA_CLIENT_SECRET` e subir a API de novo, os tokens emitidos antes passam a dar 401, mesmo que depois se volte à credencial antiga. Reiniciar sem mudar a credencial mantém os tokens. O banco e o log não guardam segredo nem token em texto.
- Banco da versão anterior com as mesmas tabelas continua servindo, sem `make reset`; na primeira subida os tokens antigos deixam de valer.
- Onboardings simultâneos da mesma loja: exatamente um responde 201.
- Sem `OA_CLIENT_ID` e/ou `OA_CLIENT_SECRET` (ausentes ou vazias), a API sobe com os padrões `hub-local` e `hub-local-secret` e avisa no log que está usando padrão, sem imprimir segredo definido pelo usuário; valor definido sempre prevalece.
- As demais configurações seguem a mesma regra (variável vazia usa o padrão); `OA_WEBHOOK_URL` e `OA_MERCHANT_API_KEY` não têm padrão: vazias significam sem webhook e sem API key.

Lojas
- `merchantOnboarding` com id válido ainda desconhecido cria a loja, sem duplicar se repetido; `make merchant` cria loja sem gerar credencial.
- Cada loja mantém o próprio cardápio; sem cardápio válido, usa o de exemplo e avisa.
- `make pedido MERCHANT=<id>` gera para a loja indicada; id desconhecido dá mensagem clara. Sem `MERCHANT` e com várias lojas, uma é sorteada e mostrada.
- `make pedido`/`make pedidos` sem `MERCHANT` sorteiam só entre lojas abertas (`AVAILABLE`); com todas fechadas, a mensagem diz isso. Com `MERCHANT` de loja fechada, a mensagem identifica a loja.
- Sem nenhuma loja, `make pedido` explica como criar uma.
- `menuUpdated` usa `?merchantId=`; só é dispensável quando há uma única loja, e com várias e sem o parâmetro é recusado.

Acesso a todas as lojas
- Com um único token, o polling devolve eventos de todas as lojas; `x-polling-merchants`, quando enviado, filtra.
- Ack, consulta do pedido, ações de status e cancelamento e `merchantStatus` funcionam para qualquer loja.
- Eventos continuam no polling até o ack.

Webhook
- Eventos de todas as lojas vão para `OA_WEBHOOK_URL`, assinados com `OA_CLIENT_SECRET` e com `X-App-MerchantId` da loja do evento.
- `ordersWebhookURL` do onboarding é ignorado. Sem `OA_WEBHOOK_URL`, há só polling.

Entrega
- O formato de pedido, evento e cabeçalhos continua o da 1.7.1; README e `.env.example` descrevem o modo hub e os desvios D1–D3.
- Banco da versão anterior: a API não sobe e avisa para rodar `make reset` (o README também); sem migração e sem apagar dados sozinha.
- H2–H11 continuam passando, salvo os critérios substituídos acima.
