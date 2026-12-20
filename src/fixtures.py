"""Generate a purchase-order / goods-receipt / invoice set with known exceptions.

A three-way match compares what was ordered, what arrived, and what the supplier
billed. The fixtures below plant one exception at a time so the matcher can be
scored against a ground truth instead of against a feeling.

    python -m src.fixtures     # writes data/*.json
"""
from __future__ import annotations

import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SEED = 11

VENDORS = ["شركة النيل للتقنية", "مؤسسة الأمل للتوريدات", "النور للخدمات السحابية",
           "شركة الدلتا للتجارة", "الصفا للأجهزة المكتبية", "الوادي للحلول الرقمية"]

PRODUCTS = ["ورق تصوير A4 رزمة 500", "حبر طابعة أسود", "دباسة مكتب", "أظرف بريد كبيرة",
            "كرسي مكتب دوار", "كابل شبكة 3 متر", "هارد خارجي 1 تيرا", "ماوس لاسلكي",
            "كيبورد عربي", "شاشة 27 بوصة", "لابتوب نيل بوك برو 14", "طابعة ليزر أحادية",
            "خدمة صيانة شهرية", "اشتراك استضافة سنوي", "نسخ احتياطي شهري"]

EXCEPTIONS = ["clean", "price_variance", "qty_variance", "no_po", "duplicate", "wrong_po"]

# Goods nobody ordered: they appear on no purchase order at all.
UNORDERED = ["جهاز عرض محمول 4K", "ترخيص برنامج أرشفة", "خدمة تدريب مخصصة",
             "وحدة تخزين شبكية 8 تيرا", "عقد دعم فني سنوي"]


def _money(value: float) -> float:
    return round(value, 2)


def build(seed: int = SEED, invoices_per_vendor: int = 4) -> dict:
    rng = random.Random(seed)
    purchase_orders, receipts, invoices, truth = [], [], [], {}
    duplicate_of: dict[str, str] = {}

    for vendor in VENDORS:
        for n in range(invoices_per_vendor):
            po_id = f"PO-{rng.randint(1000, 9999)}"
            day = rng.randint(1, 20)
            date = f"2026-11-{day:02d}"
            lines = []
            for i in range(rng.randint(1, 4)):
                qty = rng.choice([1, 2, 3, 5, 10, 20, 40])
                price = _money(rng.uniform(15, 4000))
                lines.append({"line_id": f"{po_id}-{i + 1}",
                              "description": rng.choice(PRODUCTS),
                              "qty": qty, "unit_price": price})
            purchase_orders.append({"po_id": po_id, "vendor": vendor, "date": date, "lines": lines})

            received = {line["line_id"]: line["qty"] for line in lines}
            exception = EXCEPTIONS[(len(invoices)) % len(EXCEPTIONS)]
            invoice_id = f"INV-{rng.randint(10000, 99999)}"
            billed = []
            for line in lines:
                qty, price = line["qty"], line["unit_price"]
                if exception == "price_variance" and line is lines[0]:
                    price = _money(price * 1.12)
                if exception == "qty_variance" and line is lines[0]:
                    received[line["line_id"]] = max(0, qty - 1)
                billed.append({"description": line["description"], "qty": qty,
                               "unit_price": price, "amount": _money(qty * price)})
            if exception == "no_po":
                po_ref = ""
                billed = [{"description": rng.choice(UNORDERED), "qty": rng.choice([1, 2, 5]),
                           "unit_price": _money(rng.uniform(200, 5000))} for _ in range(rng.randint(1, 3))]
                for item in billed:
                    item["amount"] = _money(item["qty"] * item["unit_price"])
                truth[invoice_id] = "no_po"
            elif exception == "wrong_po":
                po_ref = "PO-0000"
                truth[invoice_id] = "no_po"
            else:
                po_ref = po_id
                truth[invoice_id] = {"price_variance": "price_variance",
                                     "qty_variance": "qty_variance",
                                     "duplicate": "clean"}.get(exception, "clean")

            subtotal = _money(sum(item["amount"] for item in billed))
            vat = _money(subtotal * 0.14)
            invoice = {"invoice_id": invoice_id, "vendor": vendor, "po_ref": po_ref,
                       "date": f"2026-11-{min(day + 2, 28):02d}", "lines": billed,
                       "subtotal": subtotal, "vat": vat, "total": _money(subtotal + vat)}
            invoices.append(invoice)
            receipts.append({"po_id": po_id, "vendor": vendor, "received": received})

            if exception == "duplicate":
                copy = json.loads(json.dumps(invoice))
                copy["invoice_id"] = f"INV-{rng.randint(10000, 99999)}"
                copy["date"] = f"2026-11-{min(day + 3, 28):02d}"
                invoices.append(copy)
                truth[copy["invoice_id"]] = "duplicate"
                duplicate_of[copy["invoice_id"]] = invoice["invoice_id"]
                truth[invoice["invoice_id"]] = "clean"

    return {"purchase_orders": purchase_orders, "receipts": receipts,
            "invoices": invoices, "truth": truth, "duplicate_of": duplicate_of}


def main() -> None:
    data = build()
    hard = harden(data)
    rough = hostile(data)
    DATA.mkdir(exist_ok=True)
    for name in ("purchase_orders", "receipts", "invoices", "truth", "duplicate_of"):
        (DATA / f"{name}.json").write_text(
            json.dumps(data[name], ensure_ascii=False, indent=1), encoding="utf-8")
        (DATA / f"hard_{name}.json").write_text(
            json.dumps(hard[name], ensure_ascii=False, indent=1), encoding="utf-8")
        (DATA / f"hostile_{name}.json").write_text(
            json.dumps(rough[name], ensure_ascii=False, indent=1), encoding="utf-8")
    counts: dict[str, int] = {}
    for label in data["truth"].values():
        counts[label] = counts.get(label, 0) + 1
    print("invoices", len(data["invoices"]), "labels", counts)



# The same goods, written the way a supplier writes them on the invoice.
SYNONYMS = {
    "ورق تصوير A4 رزمة 500": "ورق طباعة أبيض A4",
    "حبر طابعة أسود": "خرطوشة حبر أسود",
    "دباسة مكتب": "ماكينة تدبيس",
    "أظرف بريد كبيرة": "مظاريف مراسلات",
    "كرسي مكتب دوار": "كرسي دوار للمكتب",
    "كابل شبكة 3 متر": "سلك شبكة ثلاث امتار",
    "هارد خارجي 1 تيرا": "قرص صلب خارجي",
    "ماوس لاسلكي": "فأرة بدون سلك",
    "كيبورد عربي": "لوحة مفاتيح عربية",
    "شاشة 27 بوصة": "monitor 27 inch",
    "لابتوب نيل بوك برو 14": "نيل بوك برو 14 بوصة",
    "طابعة ليزر أحادية": "printer laser mono",
    "خدمة صيانة شهرية": "عقد صيانة شهري",
    "اشتراك استضافة سنوي": "استضافة موقع لمدة سنة",
    "نسخ احتياطي شهري": "خدمة نسخ شهري",
}


def hostile(data: dict) -> dict:
    """The same invoices with the line descriptions reworded by the supplier."""
    import copy

    out = copy.deepcopy(data)
    for invoice in out["invoices"]:
        for line in invoice["lines"]:
            line["description"] = SYNONYMS.get(line["description"], line["description"])
    return out


def harden(data: dict, seed: int = 13) -> dict:
    """A second set built from the first, with the easy tells taken away.

    Invoices carry two exceptions at once, descriptions are reworded the way a
    supplier rewords them, and every price is rounded to whole pounds. The
    ground truth keeps the worst label per invoice, so the matcher is still
    scored against one answer per invoice.
    """
    import copy

    rng = random.Random(seed)
    hard = copy.deepcopy(data)
    priority = ["duplicate", "no_po", "price_variance", "qty_variance", "clean"]
    receipts = {row["po_id"]: row for row in hard["receipts"]}

    for invoice in hard["invoices"]:
        label = hard["truth"][invoice["invoice_id"]]
        if label in ("no_po", "duplicate"):
            continue
        for line in invoice["lines"]:
            line["unit_price"] = float(round(line["unit_price"]))
            line["amount"] = round(line["qty"] * line["unit_price"], 2)
            if rng.random() < 0.5:
                words = line["description"].split()
                if len(words) > 2 and rng.random() < 0.5:
                    line["description"] = " ".join(words[:-1])
                else:
                    line["description"] = line["description"] + " دفعة ثانية"
        invoice["subtotal"] = round(sum(l["amount"] for l in invoice["lines"]), 2)
        invoice["vat"] = round(invoice["subtotal"] * 0.14, 2)
        invoice["total"] = round(invoice["subtotal"] + invoice["vat"], 2)

        if rng.random() < 0.45:
            line = rng.choice(invoice["lines"])
            line["unit_price"] = round(line["unit_price"] * 1.08, 2)
            line["amount"] = round(line["qty"] * line["unit_price"], 2)
            label = "price_variance"
        if rng.random() < 0.3 and invoice.get("po_ref") in receipts:
            order = next((o for o in hard["purchase_orders"] if o["po_id"] == invoice["po_ref"]), None)
            if order and order["lines"]:
                target = order["lines"][0]
                received = receipts[invoice["po_ref"]]["received"]
                received[target["line_id"]] = max(0, received.get(target["line_id"], 0) - 1)
                label = label if priority.index(label) < priority.index("qty_variance") else "qty_variance"
        hard["truth"][invoice["invoice_id"]] = label

    # a duplicate is a copy of the original invoice, so it keeps the original's
    # numbers even after the original was reworded and rounded
    by_id = {row["invoice_id"]: row for row in hard["invoices"]}
    for invoice in hard["invoices"]:
        if hard["truth"][invoice["invoice_id"]] != "duplicate":
            continue
        original = by_id.get(data.get("duplicate_of", {}).get(invoice["invoice_id"]))
        if original is None:
            continue
        invoice["lines"] = copy.deepcopy(original["lines"])
        invoice["subtotal"] = original["subtotal"]
        invoice["vat"] = original["vat"]
        invoice["total"] = original["total"]
    return hard

if __name__ == "__main__":
    main()
