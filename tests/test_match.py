import json
from pathlib import Path

import pytest

from src import fixtures, match


@pytest.fixture(scope="module")
def data():
    return fixtures.build()


def test_normalize_folds_arabic_letters():
    assert match.normalize("أظرف  بريد") == "اظرف بريد"
    assert match.normalize("مكتبة") == "مكتبه"


def test_similarity_prefers_the_closer_description():
    assert match.similarity("ورق تصوير A4 رزمة 500", "ورق تصوير A4 رزمة 500") == 1.0
    assert match.similarity("ورق تصوير A4", "ورق تصوير A4 رزمة 500") > 0.6
    assert match.similarity("دباسة مكتب", "شاشة 27 بوصة") == 0.0


def test_one_invoice_line_per_order_line(data):
    invoice = data["invoices"][0]
    order = next(o for o in data["purchase_orders"] if o["po_id"] == invoice["po_ref"])
    assigned = match.pair_lines(invoice, order)
    assert len(assigned) <= len(order["lines"])
    assert len({line["line_id"] for line in assigned.values()}) == len(assigned)


def test_a_clean_invoice_has_no_reasons(data):
    predicted = {row["invoice_id"]: row for row in match.run(data)}
    clean = [row for row in predicted.values() if row["label"] == "clean"]
    assert clean and all(not row["reasons"] for row in clean)


def test_each_planted_exception_is_found(data):
    predicted = {row["invoice_id"]: row for row in match.run(data)}
    for invoice_id, label in data["truth"].items():
        assert predicted[invoice_id]["label"] == label, invoice_id


def test_an_invoice_with_no_order_is_no_po(data):
    invoice = {"invoice_id": "X1", "vendor": "شركة غير معروفة", "po_ref": "",
               "date": "2026-11-20",
               "lines": [{"description": "جهاز عرض محمول 4K", "qty": 1, "unit_price": 100.0,
                          "amount": 100.0}],
               "subtotal": 100.0, "vat": 14.0, "total": 114.0}
    assert match.match_invoice(invoice, data["purchase_orders"], data["receipts"], {})["label"] == "no_po"


def test_price_outside_the_tolerance_is_flagged(data):
    invoice = json.loads(json.dumps(data["invoices"][0]))
    order = next(o for o in data["purchase_orders"] if o["po_id"] == invoice["po_ref"])
    invoice["lines"][0]["unit_price"] = order["lines"][0]["unit_price"] * 1.05
    result = match.match_invoice(invoice, data["purchase_orders"], data["receipts"], {})
    assert result["label"] == "price_variance"


def test_billing_more_than_arrived_is_flagged(data):
    invoice = json.loads(json.dumps(data["invoices"][0]))
    invoice["lines"][0]["qty"] += 3
    result = match.match_invoice(invoice, data["purchase_orders"], data["receipts"], {})
    assert any("received" in reason for reason in result["reasons"])
