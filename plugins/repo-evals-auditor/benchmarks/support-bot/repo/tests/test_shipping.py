import pytest

from app.shipping import shipping_cost


@pytest.mark.parametrize(
    "region,weight,expected",
    [("domestic", 1, 5), ("domestic", 3, 9), ("eu", 1, 12), ("world", 2, 27), ("eu", 0.2, 12)],
)
def test_cost(region, weight, expected):
    assert shipping_cost(region, weight) == expected


@pytest.mark.parametrize("region,weight", [("moon", 1), ("eu", 0), ("eu", -1)])
def test_rejects_bad_input(region, weight):
    with pytest.raises(ValueError):
        shipping_cost(region, weight)
