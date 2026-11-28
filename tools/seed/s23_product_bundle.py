"""Bước 23 (Giai đoạn 3): Product Bundle (định mức nguyên liệu mỗi ly) từ clean/product_bundle.csv.

Kiểm TRƯỚC khi ghi (sai -> dừng, không ghi gì): món cha tồn tại, không quản lý tồn, không phải template; nguyên liệu tồn tại,
đang bật, quản lý tồn; UOM trong file = stock_uom của nguyên liệu; định mức > 0; không trùng (cha, nguyên liệu).
Bundle đã có: so tập (nguyên liệu, định mức) + disabled, khác -> thay bảng định mức. Không xóa bundle ngoài file.
rows (test): dòng cùng dạng CSV {parent_item, item_code, qty, uom}.
"""
from collections import OrderedDict

import frappe

from seed.common import SeedError, read_csv, to_float

TITLE = "Product Bundle (định mức)"


def _validate(ctx, groups):
    errors = []
    comps = sorted({c for lines in groups.values() for c, _q, _u in lines})
    items = {r.name: r for r in frappe.get_all("Item", filters={"name": ("in", list(groups) + comps)},
                                                fields=["name", "is_stock_item", "has_variants", "disabled", "stock_uom"])}
    for parent, lines in groups.items():
        it = items.get(parent)
        if not it and not ctx.exists("Item", parent):
            errors.append(f"{parent}: món cha không tồn tại")
        elif it and (it.is_stock_item or it.has_variants or it.disabled):
            errors.append(f"{parent}: món cha phải không quản lý tồn, không là template, đang bật")
        seen = set()
        for code, qty, uom in lines:
            c = items.get(code)
            if code in seen:
                errors.append(f"{parent}: nguyên liệu {code} lặp")
            seen.add(code)
            if not c:
                errors.append(f"{parent}: nguyên liệu {code} không tồn tại")
            elif not c.is_stock_item or c.disabled:
                errors.append(f"{parent}: nguyên liệu {code} không quản lý tồn / đang tắt")
            elif uom and uom != c.stock_uom:
                errors.append(f"{parent}: {code} UOM '{uom}' khác stock_uom '{c.stock_uom}'")
            if qty <= 0:
                errors.append(f"{parent}: {code} định mức {qty} <= 0")
    if errors:
        raise SeedError(f"{len(errors)} lỗi định mức: " + "; ".join(errors[:15]))
    return items


def load(ctx, rep, rows=None):
    rows = read_csv("product_bundle.csv") if rows is None else rows
    groups = OrderedDict()
    for r in rows:
        groups.setdefault(r["parent_item"], []).append((r["item_code"], to_float(r["qty"]), r.get("uom") or ""))
    items = _validate(ctx, groups)
    total_lines = 0
    for parent, lines in groups.items():
        total_lines += len(lines)
        want = sorted((c, q) for c, q, _u in lines)
        rows_doc = [{"item_code": c, "qty": q, "uom": items[c].stock_uom} for c, q, _u in lines]
        detail = f"{len(lines)} nguyên liệu"
        name = frappe.db.get_value("Product Bundle", {"new_item_code": parent}, "name")
        if not name:
            if ctx.apply:
                frappe.get_doc({"doctype": "Product Bundle", "new_item_code": parent, "items": rows_doc}).insert()
            rep.add("created", parent, detail)
            continue
        doc = frappe.get_doc("Product Bundle", name)
        have = sorted((i.item_code, float(i.qty)) for i in doc.items)
        diff = []
        if have != want:
            diff.append("định mức")
        if doc.get("disabled"):
            diff.append("disabled=0")
        if not diff:
            rep.add("skipped", parent)
            continue
        if ctx.apply:
            doc.disabled = 0
            doc.set("items", rows_doc)
            doc.save()
        rep.add("updated", parent, ", ".join(diff))
    print(f"  Tổng: {len(groups)} món cha / {total_lines} dòng định mức trong file")
