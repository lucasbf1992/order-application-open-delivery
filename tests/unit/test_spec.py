import copy

from app.core import spec


def test_merchant_example_from_spec_is_valid():
    example = spec.document()["components"]["examples"]["merchantExample"]["value"]

    assert spec.errors("Merchant", example) == []


def test_broken_json_is_rejected():
    example = copy.deepcopy(spec.document()["components"]["examples"]["merchantExample"]["value"])
    del example["basicInfo"]

    assert spec.errors("Merchant", example)
