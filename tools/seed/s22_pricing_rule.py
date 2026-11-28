"""Bước 22 (Giai đoạn 3): khuyến mãi mẫu = Pricing Rule chuẩn ERPNext áp theo MÓN (config.PRICING_RULES), nhận diện theo title.

mypos không có cơ chế khuyến mãi riêng; CTKM theo món tính theo tổng qty mỗi mã trong hóa đơn (mypos docs/rules/options.md §7).
Template (TP-006) -> ERPNext áp cho biến thể S/M/L. Luật giảm % toàn hóa đơn: chưa kiểm với mypos -> không nạp (Q4-a, tồn đọng).
rows (test): danh sách cấu hình cùng dạng config.PRICING_RULES.
"""
import frappe

from seed import config
from seed.common import SeedError, require

TITLE = "Khuyến mãi mẫu (Pricing Rule theo món)"
FIELDS = ("rate_or_discount", "discount_percentage", "discount_amount", "min_qty", "disable")


def _want(ctx, r):
    return {"apply_on": "Item Code", "selling": 1, "buying": 0, "price_or_product_discount": "Price",
            "rate_or_discount": r["rate_or_discount"], "discount_percentage": r["discount_percentage"],
            "discount_amount": r["discount_amount"], "min_qty": r["min_qty"], "disable": 0,
            "company": ctx.company, "currency": ctx.currency}


def load(ctx, rep, rows=None):
    rules = config.PRICING_RULES if rows is None else rows
    for r in rules:
        require(ctx, "Item", r["item_code"], f"Pricing Rule '{r['title']}'")
        want = _want(ctx, r)
        found = frappe.get_all("Pricing Rule", filters={"title": r["title"]}, pluck="name")
        if len(found) > 1:
            raise SeedError(f"Có {len(found)} Pricing Rule cùng title '{r['title']}': {found} -> xóa bớt tay")
        detail = (f"{r['item_code']}, {r['rate_or_discount']} "
                  f"{r['discount_percentage'] or r['discount_amount']:,.0f}, từ {r['min_qty'] or 1} đơn vị")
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
            if (float(a or 0) != float(b or 0)) if f != "rate_or_discount" else (a != b):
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
