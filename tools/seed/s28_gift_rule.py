"""Bước 28 (Giai đoạn 3): khuyến mãi TẶNG HÀNG mẫu = Pricing Rule chuẩn ERPNext loại "Product" (config.GIFT_RULES), nhận diện theo title.

Dùng để test dòng hàng tặng trên /pos (mypos docs/rules/options.md §7 "Hiển thị dòng hàng tặng").
- same_item = 1: tặng đúng mã khách mua; luật đặt trên món gốc (template) -> mua size M tặng size M (ERPNext pricing_rule/utils.py).
- Không đặt lên món đã có luật giá ở s22 (TP-001, TP-006) để tránh hai luật cùng món.
rows (test): danh sách cấu hình cùng dạng config.GIFT_RULES.
"""
import frappe

from seed import config
from seed.common import SeedError, require

TITLE = "Khuyến mãi tặng hàng mẫu (Pricing Rule Product)"
FIELDS = ("price_or_product_discount", "same_item", "free_qty", "min_qty", "is_recursive", "disable")


def _want(ctx, r):
    return {"apply_on": "Item Code", "selling": 1, "buying": 0, "price_or_product_discount": "Product",
            "same_item": 1, "free_qty": r["free_qty"], "min_qty": r["min_qty"], "is_recursive": 0, "disable": 0,
            "company": ctx.company, "currency": ctx.currency}


def load(ctx, rep, rows=None):
    rules = config.GIFT_RULES if rows is None else rows
    for r in rules:
        require(ctx, "Item", r["item_code"], f"Pricing Rule '{r['title']}'")
        want = _want(ctx, r)
        found = frappe.get_all("Pricing Rule", filters={"title": r["title"]}, pluck="name")
        if len(found) > 1:
            raise SeedError(f"Có {len(found)} Pricing Rule cùng title '{r['title']}': {found} -> xóa bớt tay")
        detail = f"{r['item_code']}, mua {r['min_qty']:g} tặng {r['free_qty']:g} (cùng món / cùng size)"
        if not found:
            if ctx.apply:
                frappe.get_doc({"doctype": "Pricing Rule", "title": r["title"], **want,
                                "items": [{"item_code": r["item_code"]}]}).insert()
            rep.add("created", r["title"], detail)
            continue
        doc = frappe.get_doc("Pricing Rule", found[0])
        diff = []
        for f in FIELDS:
            a, b = doc.get(f), want[f]
            if (str(a) != str(b)) if f == "price_or_product_discount" else (float(a or 0) != float(b or 0)):
                diff.append(f)
        if doc.apply_on != "Item Code" or [i.item_code for i in doc.items] != [r["item_code"]]:
            diff.append("apply_on / items")
        if not diff:
            rep.add("skipped", f"{r['title']} ({doc.name})")
            continue
        if ctx.apply:
            doc.update(want)
            doc.set("items", [{"item_code": r["item_code"]}])
            doc.save()
        rep.add("updated", f"{r['title']} ({doc.name})", ", ".join(diff))
