# Plano (PO)

## Objetivo
Simular um app de pedidos fiel ao Open Delivery v1.7.1, para testar a integração de outra aplicação
(Software Service) de ponta a ponta, gerando pedidos e eventos por atalhos do `make`.

## Quem faz o quê
| Parte | Hospeda |
|---|---|
| Este projeto (Ordering Application) | token, onboarding do merchant, polling, ack, detalhe do pedido, ações de status e cancelamento |
| Aplicação testada (Software Service) | `GET /v1/merchant`, webhook `POST /v1/newEvent` |

## Escopo do MVP
- `POST /oauth/token` (client credentials, uma credencial por merchant)
- `PUT /v1/merchantOnboarding`, `GET /v1/merchantStatus`, recebimento de `menuUpdated`
- `GET /v1/events:polling`, `POST /v1/events/acknowledgment`
- Webhook `newEvent` para o Software Service, com assinatura `X-App-Signature` (HMAC-SHA256)
- `GET /v1/orders/{orderId}`
- Ações: `confirm`, `preparing`, `readyForPickup`, `pickedUp`, `dispatch`, `delivered`
- Cancelamento: `requestCancellation`, `acceptCancellation`, `denyCancellation`
- Gerador de pedidos e eventos via Makefile

## Depois do MVP
`validateCode`, `tracking`, `PATCH /details`, `GET /v1/merchant/{id}/status`, `/v1/versions/*`,
cenários de falha (evento duplicado, webhook com assinatura errada, atraso).

## Fora do escopo
Logística (`/v1/logistics/*`), pagamento real, tela web, versão 2.0 do padrão.

## Atalhos desejados (nomes provisórios)
| Comando | Efeito |
|---|---|
| `make setup` / `make run` | instala e sobe a API |
| `make merchant` | cria credencial de teste para um merchant |
| `make pedido TIPO=DELIVERY` | gera um pedido e o evento `CREATED` |
| `make pedidos N=10` | gera vários pedidos |
| `make cancelar PEDIDO=<id>` | cliente pede cancelamento |
| `make concluir PEDIDO=<id>` | conclui o pedido |
| `make status [PEDIDO=<id>]` | mostra pedidos, eventos e ack |

## Decisões do usuário
- Versão: **somente Open Delivery 1.7 (1.7.1)**; nada da 2.0. Fonte única: `docs/spec/opendelivery-1.7.1.yaml`.
- Alvo: **qualquer Software Service** que siga a especificação; nada pode depender de um sistema específico.
- Itens dos pedidos: cardápio lido em `GET /v1/merchant` do merchant; cardápio de exemplo se não houver um ligado.
- Eventos do lado do app: manual via `make` por padrão, com avanço automático opcional.

## Padrões adotados (ajustáveis)
- Porta 8100.
- Eventos por webhook e por polling; webhook pode ser desligado por configuração.
- Execução local com `make`; sem tela web (usa o Swagger em `/docs`).

## Definição de pronto
Uma tarefa de desenvolvimento só termina depois de, nesta ordem: revisão de código (Revisor),
aprovação nos testes (QA) e conferência final contra os critérios de aceite (PO).
Achados voltam ao Desenvolvedor e a entrega passa de novo pelas três etapas.
