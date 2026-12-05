# Refatoração: estrutura em camadas (Arquiteto)

Estado: **concluída no branch `refactor/camadas`** (sem mudança de comportamento; aguarda Revisor, QA e PO). A estrutura real está em ARQUITETURA §3. Começa **depois que a H12 (modo hub) estiver concluída** (Revisor, QA e PO) e
mesclada na `main`, para não conflitar com o trabalho em andamento.

Pedido do usuário: não gostou da organização atual; num FastAPI simples não precisa da pasta `src`;
separar em camadas é boa prática.

## Regra da refatoração

- **Só muda a organização, não o comportamento.** Mesmas rotas, mesmas respostas, mesmos comandos `make`.
- Os testes atuais são a rede de segurança: passam antes e depois de cada passo, só com imports ajustados.
- Continua valendo a ARQUITETURA §3.1: camada sim, **interface (`Protocol`/ABC) não**, sem justificativa.
  Cada camada é código concreto.

## Hoje × alvo

Hoje: `src/oa/` com `api/`, `services/` (regra de negócio e acesso ao banco misturados), `sim/`, e soltos na raiz
`models.py`, `schemas.py`, `db.py`, `errors.py`, `spec.py`, `config.py`, `context.py`, `clock.py`, `cli.py`.

Alvo (pacote `app` na raiz do projeto, sem `src`):

```
app/
├── main.py                 # cria o FastAPI, registra rotas, lifespan
├── core/                   # infraestrutura transversal
│   ├── config.py           # Settings (OA_*)
│   ├── database.py         # engine, sessão, create_all
│   ├── errors.py           # exceções de negócio + handlers problem+json
│   ├── security.py         # hash de token, HMAC do webhook
│   ├── spec.py             # validação contra o YAML 1.7.1
│   └── clock.py
├── models/                 # SQLAlchemy, um arquivo por tabela/assunto
│   ├── merchant.py  order.py  event.py  token.py  webhook_delivery.py ...
├── schemas/                # Pydantic (entrada/saída HTTP)
│   ├── auth.py  merchant.py  order.py  event.py  simulator.py
├── repositories/           # acesso ao banco: consultas e gravação, sem regra de negócio
│   ├── merchant_repository.py  order_repository.py  event_repository.py  token_repository.py
├── services/               # regra de negócio, sem FastAPI e sem SQL direto
│   ├── auth_service.py  merchant_service.py  menu_service.py  order_service.py
│   ├── order_factory.py  state_machine.py  event_service.py  auto_advance.py
├── clients/                # HTTP de saída para o Software Service
│   ├── merchant_client.py  # GET /v1/merchant
│   └── webhook_client.py   # POST do webhook (assinatura, tentativas)
├── api/
│   ├── deps.py             # Depends: sessão, autenticação, serviços
│   └── routes/             # só HTTP: valida entrada, chama serviço, monta resposta
│       ├── auth.py  merchant.py  events.py  orders.py  simulator.py
├── cli.py                  # cliente usado pelo make
└── data/cardapio_exemplo.json
tests/
├── unit/                   # services, state_machine, order_factory, catalog
└── integration/            # rotas com SS falso (respx)
```

## Responsabilidade de cada camada

| Camada | Faz | Não faz | Exemplo |
|---|---|---|---|
| `api/routes` | recebe HTTP, valida com schema, chama um serviço, devolve status e corpo | regra de negócio, SQL, `httpx` | `POST /v1/orders/{id}/confirm` chama `order_service.act(...)` e devolve 202 |
| `schemas` | formato de entrada e saída (Pydantic) | lógica | `OrderConfirmed`, `AckEvent` |
| `services` | regras de negócio e fluxo: transição de estado, geração de pedido, quando gerar evento | conhecer HTTP ou SQL | confirmar só se o estado permite; gerar `CONFIRMED` |
| `repositories` | ler e gravar no banco | decidir regra | `OrderRepository.get(id)`, `EventRepository.pending(...)` |
| `clients` | chamar o Software Service (cardápio, webhook) | decidir quando chamar | `WebhookClient.send(event)` assina e envia |
| `models` | tabelas do banco (SQLAlchemy) | lógica | `Order`, `Event` |
| `core` | configuração, conexão com o banco, erros, segurança, validação da spec | regra do domínio | `Settings`, `sign()` |

## Boas práticas do FastAPI (pedido do usuário)

### Injeção de dependências com `Depends`

Hoje existe um objeto `Context` (em `context.py`) guardado em `app.state` com settings, sessões, cliente HTTP,
webhook e `app_id`, e as rotas recebem esse pacote inteiro. Isso esconde do que cada rota depende.
Na refatoração, cada peça vira uma dependência própria e as camadas são montadas em cadeia:

```python
# app/api/deps.py (esboço)
SessionDep = Annotated[AsyncSession, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]


def get_order_repository(session: SessionDep) -> OrderRepository:
    return OrderRepository(session)


def get_order_service(
    orders: Annotated[OrderRepository, Depends(get_order_repository)],
    events: Annotated[EventService, Depends(get_event_service)],
) -> OrderService:
    return OrderService(orders, events)


OrderServiceDep = Annotated[OrderService, Depends(get_order_service)]


# app/api/routes/orders.py
@router.post("/{order_id}/confirm", status_code=status.HTTP_202_ACCEPTED)
async def confirm(
    order_id: UUID, body: OrderConfirmed, service: OrderServiceDep, _: AuthDep
) -> None:
    await service.confirm(order_id, body)
```

- Cadeia: `get_session` → repositório → serviço → rota. A rota declara só o serviço de que precisa.
- Serviços e repositórios recebem as dependências **pelo construtor** (classes concretas). Não conhecem
  `Depends` nem `Request`, então também funcionam fora do FastAPI (CLI, avanço automático, testes).
- Recursos de vida longa (engine, cliente `httpx`, sender do webhook) são criados no `lifespan` e
  expostos por funções `get_*` próprias. O `Context` genérico sai.
- `get_settings()` com `@lru_cache`. Nada lê variável de ambiente fora de `core/config.py`.
- Aliases `Annotated[..., Depends(...)]` (`SessionDep`, `AuthDep`, `OrderServiceDep`) para não repetir `Depends`.
- Nos testes, troca-se por `app.dependency_overrides` (banco temporário, settings de teste). O `respx`
  continua no lugar do sistema da loja. Nada de interface criada só para teste.

### Outras práticas

| Prática | Como aplicar |
|---|---|
| Um `APIRouter` por assunto | `prefix` e `tags` no router (`/v1/orders`, `/v1/events`, `/sim`), registrados em `main.py` |
| Contrato explícito | `response_model` ou tipo de retorno, `status_code` com `fastapi.status`, `responses=` para os erros previstos na spec |
| Tipos certos nos parâmetros | `orderId: UUID`, `Query`/`Header` com `Annotated` |
| Autenticação como dependência | `AuthDep` (`HTTPBearer` + validação do token), aplicada no router com `dependencies=[...]` |
| Erros | exceções de negócio em `core/errors.py` (`NotFound`, `InvalidTransition`, ...) convertidas por `exception_handler`; serviço nunca levanta `HTTPException` |
| Async de ponta a ponta | SQLAlchemy async e `httpx.AsyncClient`; nada bloqueante dentro de rota |
| Trabalho em segundo plano | `BackgroundTasks` para tarefas curtas da requisição; workers do `lifespan` para webhook e avanço automático |
| Ciclo de vida | `lifespan` (não `on_event`) cria e fecha engine, cliente HTTP e workers |
| Configuração | `pydantic-settings` (`Settings` com prefixo `OA_`) |

## Regras de dependência entre camadas

```mermaid
flowchart TD
  routes["api/routes"] --> services
  services --> repositories
  services --> clients
  repositories --> models
  routes --> schemas
  services --> core
  repositories --> core
```

- `routes` não acessa banco nem `httpx`; só chama serviço.
- `services` não importa FastAPI nem escreve SQL; usa repositórios e clients.
- `repositories` não decide regra; recebem a sessão e devolvem modelos.
- `clients` isolam o `httpx`; nos testes continuam trocados pelo `respx`.
- Nada importa de `api/` fora de `api/` e `main.py`.
- A regra antiga "sem camada de repositório" (§3.1) é substituída por esta: **repositório concreto, sem interface**.

## Tarefas (Fase 6, depois da H12)

| # | Tarefa | Pronto quando |
|---|---|---|
| R01 | Tirar o `src`: pacote `oa` vira `app/` na raiz; ajustar `pyproject.toml`, Makefile, imports e testes | `make test`, `make lint`, `make run` e os comandos `make` funcionam iguais |
| R02 | Criar `core/` (config, database, errors, security, spec, clock); remover `context.py` se ficar sem uso | testes verdes |
| R03 | Dividir `models.py` e `schemas.py` em pacotes por assunto | testes verdes |
| R04 | Criar `repositories/` e mover para lá todas as consultas e gravações que hoje estão em `services/` e `sim/routes.py` | nenhum `select(`/`session.` fora de `repositories/` e `core/database.py` |
| R05 | Criar `clients/` com a leitura do cardápio e o envio do webhook | nenhum `httpx` fora de `clients/` |
| R06 | `api/routes/` só HTTP, simulador incluído; regras do `sim/routes.py` vão para os serviços | rotas sem regra de negócio |
| R06b | Injeção de dependências: cadeia `get_session` → repositório → serviço em `api/deps.py`, aliases `Annotated`, `get_settings` com cache, autenticação aplicada no router; remover `Context`/`app.state` como caixa de dependências; testes com `dependency_overrides` | nenhuma rota recebe `Context`; serviços sem import de FastAPI |
| R07 | Separar `tests/unit` e `tests/integration`; teste simples que barra import proibido entre camadas | `make test` verde; cobertura não cai |
| R08 | Atualizar ARQUITETURA (§3, §3.1) e README com a nova estrutura | documentação bate com o código |

Branch próprio e um PR para o usuário fazer o merge; passa por Revisor, QA (regressão completa H1–H12) e PO.
