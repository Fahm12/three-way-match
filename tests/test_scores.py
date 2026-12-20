import json
from pathlib import Path

from src import fixtures, run

ROOT = Path(__file__).resolve().parent.parent


def test_accuracy_arithmetic():
    predicted = [{"invoice_id": "a", "label": "clean"}, {"invoice_id": "b", "label": "no_po"}]
    scored = run.score(predicted, {"a": "clean", "b": "clean"})
    assert scored["accuracy"] == 0.5
    assert scored["per_label"]["no_po"]["fp"] == 1
    assert scored["per_label"]["clean"]["fn"] == 1


def test_planted_sets_are_perfect_and_the_hostile_set_is_not():
    """The finding, pinned: word overlap is not a matching key."""
    metrics = json.loads((ROOT / "reports" / "metrics.json").read_text(encoding="utf-8"))
    assert metrics["scored"]["accuracy"] == 1.0
    assert metrics["hard"]["scored"]["accuracy"] == 1.0
    assert metrics["hostile"]["scored"]["accuracy"] < 0.5
    assert metrics["hostile"]["scored"]["per_label"]["no_po"]["fp"] >= 10


def test_hostile_set_changes_only_the_words():
    data = fixtures.build()
    rough = fixtures.hostile(data)
    assert rough["truth"] == data["truth"]
    assert [o["po_id"] for o in rough["purchase_orders"]] == [o["po_id"] for o in data["purchase_orders"]]
    changed = sum(1 for a, b in zip(data["invoices"], rough["invoices"])
                  if a["lines"][0]["description"] != b["lines"][0]["description"])
    assert changed > 10
