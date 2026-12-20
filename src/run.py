"""Score the matcher against the planted ground truth.

    python -m src.run
"""
from __future__ import annotations

import json
from pathlib import Path

from src import fixtures, match

ROOT = Path(__file__).resolve().parent.parent
LABELS = ["clean", "price_variance", "qty_variance", "no_po", "duplicate"]


def load(name: str):
    return json.loads((ROOT / "data" / f"{name}.json").read_text(encoding="utf-8"))


def score(predicted: list[dict], truth: dict) -> dict:
    per_label = {}
    for label in LABELS:
        tp = sum(1 for row in predicted
                 if row["label"] == label and truth.get(row["invoice_id"]) == label)
        fp = sum(1 for row in predicted
                 if row["label"] == label and truth.get(row["invoice_id"]) != label)
        fn = sum(1 for invoice_id, actual in truth.items()
                 if actual == label and not any(r["invoice_id"] == invoice_id and r["label"] == label
                                                for r in predicted))
        precision = round(tp / (tp + fp), 4) if tp + fp else None
        recall = round(tp / (tp + fn), 4) if tp + fn else None
        f1 = (round(2 * precision * recall / (precision + recall), 4)
              if precision and recall else None)
        per_label[label] = {"tp": tp, "fp": fp, "fn": fn, "precision": precision,
                            "recall": recall, "f1": f1}
    correct = sum(1 for row in predicted if row["label"] == truth.get(row["invoice_id"]))
    return {"invoices": len(predicted), "correct": correct,
            "accuracy": round(correct / len(predicted), 4), "per_label": per_label}


def main() -> None:
    sets = {}
    for name, prefix in (("planted", ""), ("hard", "hard_"), ("hostile", "hostile_")):
        data = {"purchase_orders": load(prefix + "purchase_orders"),
                "receipts": load(prefix + "receipts"),
                "invoices": load(prefix + "invoices"),
                "truth": load(prefix + "truth")}
        data["duplicate_of"] = load(prefix + "duplicate_of")
        sets[name] = {"data": data, "predicted": match.run(data)}
    data = sets["planted"]["data"]
    predicted = sets["planted"]["predicted"]
    results = {"scored": score(predicted, data["truth"]),
               "hard": {"scored": score(sets["hard"]["predicted"], sets["hard"]["data"]["truth"])},
               "hostile": {"scored": score(sets["hostile"]["predicted"], sets["hostile"]["data"]["truth"]),
                           "exceptions": [row for row in sets["hostile"]["predicted"]
                                          if row["label"] != "clean"]},
               "exceptions": [row for row in predicted if row["label"] != "clean"],
               "thresholds": {"price_tolerance": match.PRICE_TOLERANCE,
                              "duplicate_days": match.DUPLICATE_DAYS,
                              "match_threshold": match.MATCH_THRESHOLD}}
    # how much the answer depends on the description threshold
    sweep = []
    original = match.MATCH_THRESHOLD
    for threshold in (0.2, 0.3, 0.34, 0.45, 0.6, 0.8):
        match.MATCH_THRESHOLD = threshold
        row = {"threshold": threshold}
        for name in ("planted", "hostile"):
            predicted_rows = match.run(sets[name]["data"])
            scored = score(predicted_rows, sets[name]["data"]["truth"])
            row[name] = {"accuracy": scored["accuracy"],
                         "no_po_fp": scored["per_label"]["no_po"]["fp"],
                         "no_po_fn": scored["per_label"]["no_po"]["fn"]}
        sweep.append(row)
    match.MATCH_THRESHOLD = original
    results["threshold_sweep"] = sweep

    ROOT.joinpath("reports").mkdir(exist_ok=True)
    (ROOT / "reports" / "metrics.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    for name in ("scored", "hard", "hostile"):
        block = results[name]["scored"] if name != "scored" else results["scored"]
        print(f"{name}: accuracy {block['accuracy']} on {block['invoices']} invoices")
        for label, row in block["per_label"].items():
            print(f"  {label:<15} tp {row['tp']:>2} fp {row['fp']:>2} fn {row['fn']:>2} "
                  f"P {row['precision']} R {row['recall']}")


if __name__ == "__main__":
    main()
