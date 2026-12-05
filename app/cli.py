"""Cliente usado pelo make: lê as variáveis do ambiente e chama /sim na API em execução."""

import json
import os
import sys
from typing import Any

import httpx

from app.core.config import Settings


def _env(name: str) -> str | None:
    return os.environ.get(name) or None


def _upper(name: str, default: str | None = None) -> str | None:
    value = _env(name)
    return value.upper() if value else default


def _compact(body: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in body.items() if value is not None}


def _quantity() -> int:
    value = _env("N") or "10"
    if not value.isdecimal() or not 1 <= int(value) <= 500:
        raise ValueError(f"N deve ser um número inteiro de 1 a 500 (recebido: {value})")
    return int(value)


def build_request(command: str, settings: Settings) -> tuple[str, str, dict[str, Any]]:
    """Traduz um comando do make em (método, caminho, parâmetros)."""
    merchant = {"merchantId": _env("MERCHANT")}
    order = {"order": _env("PEDIDO")}
    if command == "merchant":
        body = {
            "merchantId": _env("MERCHANT_ID"),
            "name": _env("NOME"),
            "getMerchantURL": _env("URL"),
            "apiKey": settings.merchant_api_key or None,
        }
        return "POST", "/sim/merchants", {"json": _compact(body)}
    if command == "cardapio":
        return "POST", "/sim/cardapio", {"json": _compact(merchant)}
    if command in ("pedido", "pedidos"):
        body = merchant | {
            "quantity": _quantity() if command == "pedidos" else 1,
            "type": _upper("TIPO", None if command == "pedidos" else "DELIVERY"),
            "deliveredBy": _upper("ENTREGA"),
            "payment": _upper("PAGAMENTO"),
        }
        return "POST", "/sim/pedidos", {"json": _compact(body)}
    if command == "status":
        return "GET", "/sim/status", {"params": _compact(order)}
    if command == "cancelar":
        command = f"cancelar-{(_env('MODO') or 'handshake').lower()}"
    body = order | {"reason": _env("MOTIVO"), "code": _upper("CODIGO")}
    return "POST", f"/sim/acoes/{command}", {"json": _compact(body)}


def render(data: dict[str, Any]) -> str:
    lines = [f"AVISO: {warning}" for warning in data.get("warnings", [])]
    if "X-App-Id" in data:
        lines.append("Loja criada (o hub usa a credencial OA_CLIENT_ID/OA_CLIENT_SECRET do .env):")
        lines += [f"  {key}: {value}" for key, value in data.items()]
    if "merchant" in data:
        store = data["merchant"]
        lines.append(f"Loja: {store['merchantId']}  {store['name']}")
    if "lastRead" in data:
        lines.append(f"Leitura do cardápio: {data['status']} em {data['lastRead']}")
        lines += [data["moreInfo"]] if data.get("moreInfo") else []
    if "event" in data:
        lines.append(f"Evento gerado: {data['event']}")
        data = {**data, "orders": [data["order"]]}
    for item in data.get("merchants", []):
        lines.append(f"merchant {item['merchantId']}  {item['status']}  {item['name']}")
    for item in data.get("orders", []):
        pending = (
            f"  cancelamento pendente ({item['cancelPending']})" if item["cancelPending"] else ""
        )
        lines.append(
            f"#{item['displayId']}  {item['id']}  loja {item['merchantId']}"
            f"  {item['type']:<8}  {item['status']:<16}"
            f"  último: {item['lastEvent']}  R$ {item['total']:.2f}{pending}"
        )
    for item in data.get("events", []):
        webhook = ", ".join(f"{w['attempt']}: {w['result']}" for w in item["webhook"]) or "-"
        lines.append(
            f"  {item['createdAt']}  {item['eventType']:<26}  {item['origin']:<4}"
            f"  ack: {item['ackedAt'] or 'pendente'}  webhook: {webhook}"
        )
    for item in data.get("received", []):
        body = json.dumps(item["body"], ensure_ascii=False)
        lines.append(f"  recebido em {item['action']}: {body}")
    return "\n".join(lines) or "Nada para mostrar"


def main(argv: list[str] | None = None) -> int:
    command = (argv or sys.argv[1:])[0]
    settings = Settings()
    try:
        method, path, options = build_request(command, settings)
    except ValueError as error:
        print(f"Erro: {error}")
        return 1
    try:
        response = httpx.request(
            method, f"http://127.0.0.1:{settings.port}{path}", timeout=120, **options
        )
    except httpx.ConnectError:
        print(f"A API não está rodando na porta {settings.port}: execute `make run`")
        return 1
    if response.is_error:
        is_problem = "problem+json" in response.headers.get("content-type", "")
        print(f"Erro: {response.json()['title'] if is_problem else response.text}")
        return 1
    print(render(response.json()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
