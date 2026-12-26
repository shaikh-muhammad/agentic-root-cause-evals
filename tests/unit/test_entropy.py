import math

import pytest
from arc_sensor.entropy import entropy

# Equal bytes are grouped together on purpose. With mixed bytes, averaging the
# entropy of small pieces would give the same answer as the whole file.
ALL_VALUES_EQUALLY = b"".join(bytes([value]) * 256 for value in range(256))
TWO_VALUES_EQUALLY = b"a" * 1024 + b"b" * 1024


@pytest.mark.req("R10")
@pytest.mark.parametrize(
    ("data", "expected"),
    [
        pytest.param(b"a" * 4096, 0.00, id="one repeated byte"),
        pytest.param(ALL_VALUES_EQUALLY, 8.00, id="all 256 values equally"),
        pytest.param(TWO_VALUES_EQUALLY, 1.00, id="two values equally"),
        pytest.param(b"", 0.00, id="empty file"),
        pytest.param(b"a", 0.00, id="one-byte file"),
    ],
)
def test_entropy_of_known_data(data, expected):
    assert entropy(data) == expected


@pytest.mark.req("R10")
def test_entropy_is_rounded_to_two_decimals():
    # One "a" and two "b": log2(3) - 2/3 = 0.9182...
    assert entropy(b"abb") == 0.92


@pytest.mark.req("R10")
@pytest.mark.parametrize("data", [b"", b"a", b"a" * 4096])
def test_zero_entropy_is_never_negative_zero(data):
    assert math.copysign(1, entropy(data)) == 1
