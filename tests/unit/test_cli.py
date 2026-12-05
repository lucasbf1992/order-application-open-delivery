import httpx
import pytest
import respx
from app import cli
from app.core.config import Settings


def test_make_variables_become_requests(monkeypatch):
    monkeypatch.setenv("TIPO", "takeout")
    monkeypatch.setenv("PEDIDO", "0001")
    monkeypatch.setenv("MODO", "direto")
    settings = Settings(_env_file=None)

    _, path, options = cli.build_request("pedido", settings)
    assert (path, options["json"]) == ("/sim/pedidos", {"quantity": 1, "type": "TAKEOUT"})
    assert cli.build_request("cancelar", settings)[1] == "/sim/acoes/cancelar-direto"


@pytest.mark.parametrize("value", ["abc", "0", "501", "-1", "1.5"])
def test_invalid_quantity_has_a_clear_message(monkeypatch, capsys, value):
    monkeypatch.setenv("N", value)

    assert cli.main(["pedidos"]) == 1
    assert "N deve ser um número inteiro de 1 a 500" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("command", "path"),
    [
        ("merchant", "/sim/merchants"),
        ("cardapio", "/sim/cardapio"),
        ("pedidos", "/sim/pedidos"),
        ("status", "/sim/status"),
        ("concluir", "/sim/acoes/concluir"),
        ("entregue", "/sim/acoes/entregue"),
        ("cancelar", "/sim/acoes/cancelar-handshake"),
        ("aceitar-cancelamento", "/sim/acoes/aceitar-cancelamento"),
        ("negar-cancelamento", "/sim/acoes/negar-cancelamento"),
    ],
)
def test_every_make_command_has_a_route(command, path):
    assert cli.build_request(command, Settings(_env_file=None))[1] == path


ORDER = {
    "id": "x",
    "merchantId": "m",
    "displayId": "0001",
    "type": "DELIVERY",
    "status": "CREATED",
    "lastEvent": "CREATED",
    "cancelPending": "SS",
    "total": 10.5,
}


@pytest.mark.parametrize(
    ("data", "text"),
    [
        ({"merchantId": "m", "X-App-Id": "a"}, "X-App-Id: a"),
        ({"merchant": {"merchantId": "m", "name": "Loja"}}, "Loja: m  Loja"),
        ({"status": "FAIL", "lastRead": "agora", "moreInfo": "HTTP 500"}, "HTTP 500"),
        ({"event": "CANCELLED", "order": ORDER}, "Evento gerado: CANCELLED"),
        ({"merchants": [{"merchantId": "m", "status": "AVAILABLE", "name": "L"}]}, "merchant m"),
        ({"orders": [ORDER], "warnings": ["cuidado"]}, "cancelamento pendente (SS)"),
        (
            {
                "events": [
                    {
                        "createdAt": "t",
                        "eventType": "CREATED",
                        "origin": "APP",
                        "ackedAt": None,
                        "webhook": [{"attempt": 1, "result": 204}],
                    }
                ]
            },
            "webhook: 1: 204",
        ),
        ({}, "Nada para mostrar"),
    ],
)
def test_render(data, text):
    assert text in cli.render(data)


@pytest.mark.parametrize(
    ("answer", "code", "text"),
    [
        (httpx.Response(200, json={"orders": []}), 0, "Nada para mostrar"),
        (
            httpx.Response(
                404, json={"title": "sumiu"}, headers={"content-type": "application/problem+json"}
            ),
            1,
            "Erro: sumiu",
        ),
        (httpx.ConnectError("x"), 1, "make run"),
    ],
)
def test_main_reports_the_result(capsys, answer, code, text):
    with respx.mock as router:
        route = router.get(url__regex=r".*/sim/status.*")
        if isinstance(answer, Exception):
            route.mock(side_effect=answer)
        else:
            route.mock(return_value=answer)

        assert cli.main(["status"]) == code
    assert text in capsys.readouterr().out
