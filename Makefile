.PHONY: setup run auto test lint reset merchant cardapio pedido pedidos concluir entregue cancelar aceitar-cancelamento negar-cancelamento status

CLI = uv run python -m oa.cli

setup:
	uv sync

run:
	uv run python -m oa

auto:
	OA_AUTO_AVANCO=true uv run python -m oa

test:
	uv run pytest -q

lint:
	uv run ruff check .
	uv run ruff format --check .

reset:
	rm -f data/oa.sqlite data/oa.sqlite-wal data/oa.sqlite-shm

# Variaveis passadas ao make (ex.: TIPO=TAKEOUT) chegam ao CLI pelo ambiente.
merchant cardapio pedido pedidos concluir entregue cancelar aceitar-cancelamento negar-cancelamento status:
	@$(CLI) $@
