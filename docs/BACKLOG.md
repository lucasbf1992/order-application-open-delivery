# Backlog (prioridade de cima para baixo)

## H1. Autenticar o Software Service
Como integrador, quero obter um token para chamar a API.
- Credencial válida em `POST /oauth/token` devolve token no formato da spec.
- Credencial inválida devolve 401; rota protegida sem token válido devolve 401.
- Um token não acessa dados de outro merchant.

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
- Só aparecem eventos do merchant autenticado.

## H5. Entregar eventos por webhook
- Cada evento é enviado a `POST /v1/newEvent` com os cabeçalhos da spec e assinatura HMAC correta.
- Falha no envio fica registrada e o evento continua disponível no polling.

## H6. Consultar o pedido
- `GET /v1/orders/{orderId}` devolve o pedido completo; pedido inexistente ou de outro merchant devolve 404.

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
