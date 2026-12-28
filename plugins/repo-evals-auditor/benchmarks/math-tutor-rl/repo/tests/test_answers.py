import pytest

from training.answers import final_number


@pytest.mark.parametrize(
    "text,value",
    [("<answer>4</answer>", 4), ("so <answer> -2.5 </answer>", -2.5), ("4", None), ("<answer>x</answer>", None)],
)
def test_final_number(text, value):
    assert final_number(text) == value
