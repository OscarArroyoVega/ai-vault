import json
from types import SimpleNamespace

import pytest

from evals.run import score
from router.classify import classify, record_correction
from router.labels import parse_label


def fake_client(text):
    reply = SimpleNamespace(content=[SimpleNamespace(text=text)])
    return SimpleNamespace(messages=SimpleNamespace(create=lambda **_: reply))


@pytest.mark.parametrize("raw,label", [("Billing.", "billing"), (" bug ", "bug"), ("refund", "other"), ("", "other")])
def test_parse_label(raw, label):
    assert parse_label(raw) == label


def test_classify_logs_a_trace(tmp_path):
    log = tmp_path / "t.jsonl"
    row = classify("My card was charged twice", fake_client("billing"), log)
    assert row["label"] == "billing"
    assert json.loads(log.read_text())["trace_id"] == row["trace_id"]


def test_correction_is_linked_and_checked(tmp_path):
    log = tmp_path / "t.jsonl"
    record_correction("abc", "bug", log)
    assert json.loads(log.read_text()) == {"trace_id": "abc", "corrected_label": "bug"}
    with pytest.raises(ValueError):
        record_correction("abc", "nonsense", log)


def test_score_counts_matches():
    rows = [{"ticket": "a", "label": "bug"}, {"ticket": "b", "label": "other"}]
    assert score(rows, lambda t: "bug") == 0.5
