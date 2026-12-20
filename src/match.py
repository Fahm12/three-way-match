"""The three-way match: order, receipt, invoice.

The matcher never guesses silently. Every invoice comes back with one label and
the reasons for it, because the point of the control is the exception report an
accountant reads, not a score.

Labels, worst first: ``duplicate``, ``no_po``, ``price_variance``,
``qty_variance``, ``clean``.
"""
from __future__ import annotations

import datetime
import re

PRICE_TOLERANCE = 0.02   # 2% on the unit price
DUPLICATE_DAYS = 7
MATCH_THRESHOLD = 0.34   # description similarity needed to pair a line with an order line

_ALEF = {"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي"}
_DIACRITICS = re.compile(r"[\u064B-\u0652\u0670\u0640]")


def normalize(text: str) -> str:
    text = _DIACRITICS.sub("", text)
    text = "".join(_ALEF.get(ch, ch) for ch in text)
    return re.sub(r"\s+", " ", text).strip()


def tokens(text: str) -> set[str]:
    return {word for word in normalize(text).split() if word}


def similarity(left: str, right: str) -> float:
    """Jaccard over words, lifted when one description contains the other."""
    a, b = tokens(left), tokens(right)
    if not a or not b:
        return 0.0
    jaccard = len(a & b) / len(a | b)
    contained = len(a & b) / min(len(a), len(b))
    return round(max(jaccard, contained * 0.9), 4)


def days_between(first: str, second: str) -> int:
    return abs((datetime.date.fromisoformat(first) - datetime.date.fromisoformat(second)).days)


def find_duplicates(invoices: list[dict]) -> dict[str, str]:
    """Same supplier, same total, within a week, different invoice number."""
    seen: list[dict] = []
    duplicates: dict[str, str] = {}
    for invoice in sorted(invoices, key=lambda inv: (inv["date"], inv["invoice_id"])):
        for earlier in seen:
            if (earlier["vendor"] == invoice["vendor"]
                    and abs(earlier["total"] - invoice["total"]) < 0.01
                    and days_between(earlier["date"], invoice["date"]) <= DUPLICATE_DAYS):
                duplicates[invoice["invoice_id"]] = earlier["invoice_id"]
                break
        seen.append(invoice)
    return duplicates


def po_for(invoice: dict, orders: list[dict]) -> dict | None:
    """The order the invoice claims, or the best candidate when it claims none."""
    if invoice.get("po_ref"):
        for order in orders:
            if order["po_id"] == invoice["po_ref"]:
                return order
        return None
    best, best_score = None, 0.0
    for order in orders:
        if order["vendor"] != invoice["vendor"] or order["date"] > invoice["date"]:
            continue
        score = max((similarity(item["description"], line["description"])
                     for item in invoice["lines"] for line in order["lines"]), default=0.0)
        if score > best_score:
            best, best_score = order, score
    return best if best_score >= MATCH_THRESHOLD else None


def pair_lines(invoice: dict, order: dict) -> dict[int, dict]:
    """One invoice line per order line, strongest description match first."""
    candidates = []
    for index, item in enumerate(invoice["lines"]):
        for line in order["lines"]:
            candidates.append((similarity(item["description"], line["description"]), index, line))
    candidates.sort(key=lambda row: row[0], reverse=True)
    assigned: dict[int, dict] = {}
    used: set[str] = set()
    for score, index, line in candidates:
        if index in assigned or line["line_id"] in used or score < MATCH_THRESHOLD:
            continue
        assigned[index] = line
        used.add(line["line_id"])
    return assigned


def match_invoice(invoice: dict, orders: list[dict], receipts: list[dict],
                  duplicates: dict[str, str]) -> dict:
    result = {"invoice_id": invoice["invoice_id"], "vendor": invoice["vendor"],
              "total": invoice["total"], "label": "clean", "reasons": []}

    if invoice["invoice_id"] in duplicates:
        original = duplicates[invoice["invoice_id"]]
        result["label"] = "duplicate"
        result["reasons"].append(
            f"same supplier and total as {original}, {days_between(invoice['date'], original)} days apart"
            if False else f"same supplier and total as {original} within {DUPLICATE_DAYS} days")
        return result

    order = po_for(invoice, orders)
    if order is None:
        result["label"] = "no_po"
        result["reasons"].append("no purchase order covers this supplier and these lines")
        return result

    received = {}
    for receipt in receipts:
        if receipt["po_id"] == order["po_id"]:
            received = receipt["received"]
            break

    assigned = pair_lines(invoice, order)
    flags: list[str] = []
    for index, item in enumerate(invoice["lines"]):
        line = assigned.get(index)
        if line is None:
            flags.append("no_po")
            result["reasons"].append(f"line not on the order: {item['description']}")
            continue
        if line["unit_price"] and abs(item["unit_price"] - line["unit_price"]) / line["unit_price"] > PRICE_TOLERANCE:
            flags.append("price_variance")
            result["reasons"].append(
                f"{item['description']}: billed at {item['unit_price']:.2f}, ordered at {line['unit_price']:.2f}")
        received_qty = received.get(line["line_id"], 0)
        if item["qty"] > received_qty:
            flags.append("qty_variance")
            result["reasons"].append(
                f"{item['description']}: billed {item['qty']}, received {received_qty}")

    for label in ("no_po", "price_variance", "qty_variance"):
        if label in flags:
            result["label"] = label
            break
    result["po_id"] = order["po_id"]
    return result


def run(data: dict) -> list[dict]:
    duplicates = find_duplicates(data["invoices"])
    return [match_invoice(invoice, data["purchase_orders"], data["receipts"], duplicates)
            for invoice in data["invoices"]]
