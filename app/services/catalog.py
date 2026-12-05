"""Navega o cardápio: serviço → menu → categorias → ofertas → itens e opções disponíveis.

Recebe um `Merchant` já validado contra a spec. `availabilities` são ignoradas no MVP (§8).
"""

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Choice:
    option: dict
    item: dict


@dataclass(frozen=True)
class ChoiceGroup:
    group: dict
    choices: tuple[Choice, ...]


@dataclass(frozen=True)
class Offer:
    """Oferta que pode ir para um pedido, com o item e os grupos de opção selecionáveis."""

    offer: dict
    item: dict
    groups: tuple[ChoiceGroup, ...]


def offered_types(merchant: dict) -> list[str]:
    return list(dict.fromkeys(s["serviceType"] for s in _available(merchant["services"])))


def eligible_offers(merchant: dict, order_type: str) -> list[Offer]:
    menus = _by_id(merchant["menus"])
    categories = _by_id(merchant["categories"])
    offers = _by_id(merchant["itemOffers"])
    offer_ids: dict[str, None] = {}  # conjunto que preserva a ordem
    for service in _available(merchant["services"]):
        if service["serviceType"] != order_type or service["menuId"] not in menus:
            continue
        for category_id in menus[service["menuId"]]["categoryId"]:
            category = categories.get(category_id)
            if category and _is_available(category):
                # Sem `itemOfferId`, a spec assume todas as ofertas na categoria.
                offer_ids.update(dict.fromkeys(category.get("itemOfferId", offers)))
    items = _by_id(merchant["items"])
    groups = _by_id(merchant.get("optionGroups", []))
    found = (_build_offer(offers.get(offer_id), items, groups) for offer_id in offer_ids)
    return [offer for offer in found if offer]


def capacity(option: dict) -> int:
    """Quantas vezes a opção pode ser escolhida no grupo."""
    return option.get("maxPermitted", 1)


def _build_offer(offer: dict | None, items: dict, groups: dict) -> Offer | None:
    if not offer or not _is_available(offer):
        return None
    item = items.get(offer["itemId"])
    if not item or not _is_available(item):
        return None
    selectable = []
    for group_id in offer.get("optionGroupsId", []):
        group = groups.get(group_id)
        if not group:
            return None
        choices = _choices(group, items) if _is_available(group) else ()
        most = min(group["maxPermitted"], sum(capacity(c.option) for c in choices))
        if most < group["minPermitted"]:
            return None  # grupo obrigatório impossível de atender
        if most > 0:
            selectable.append(ChoiceGroup(group, choices))
    return Offer(offer, item, tuple(selectable))


def _choices(group: dict, items: dict) -> tuple[Choice, ...]:
    return tuple(
        Choice(option, items[option["itemId"]])
        for option in _available(group.get("options", []))
        if option.get("itemId") in items
        and _is_available(items[option["itemId"]])
        and capacity(option) > 0
    )


def _is_available(entity: dict) -> bool:
    return entity.get("status", "AVAILABLE") == "AVAILABLE"


def _available(entities: Iterable[dict]) -> list[dict]:
    return [entity for entity in entities if _is_available(entity)]


def _by_id(entities: Iterable[dict]) -> dict[str, dict]:
    return {entity["id"]: entity for entity in entities}
