from oa.config import Settings
from oa.sim import cli


def test_make_variables_become_requests(monkeypatch):
    monkeypatch.setenv("TIPO", "takeout")
    monkeypatch.setenv("PEDIDO", "0001")
    monkeypatch.setenv("MODO", "direto")
    settings = Settings(_env_file=None)

    _, path, options = cli.build_request("pedido", settings)
    assert (path, options["json"]) == ("/sim/pedidos", {"quantity": 1, "type": "TAKEOUT"})
    assert cli.build_request("cancelar", settings)[1] == "/sim/acoes/cancelar-direto"
