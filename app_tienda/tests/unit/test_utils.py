from decimal import Decimal
from app_tienda.audit import _json_safe

def test_json_safe_decimal():
    assert _json_safe(Decimal("10.25")) == 10.25

def test_json_safe_nested():
    data = {"a": Decimal("1.0"), "b": [Decimal("2.0"), {"c": Decimal("3.0")}]}
    out = _json_safe(data)
    assert out == {"a": 1.0, "b": [2.0, {"c": 3.0}]}
