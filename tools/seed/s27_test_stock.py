"""Bước 27 (Giai đoạn 3, Q5): TỒN TEST để có món về 0 (đỏ / mờ trên /pos) — Stock Reconciliation riêng mỗi kho.

config.TEST_STOCK = (khóa chi nhánh, mã, số lượng mới). Stock Reconciliation v16 KHÔNG có field ghi chú -> đánh dấu bằng
Comment (Info) nội dung config.TEST_STOCK_MARKER trên chứng từ; tìm để gỡ: test_stock_docs() / README "Gỡ tồn test"
(Cancel chứng từ -> tồn trở lại như trước). Tồn hiện tại đã bằng số mới -> bỏ qua (idempotent). Trial: chỉ insert, không submit.
Cuối bước: in bảng sức chứa dự kiến (capacity.py) đã tính cả tồn test.
"""
from collections import OrderedDict

import frappe
from frappe.utils import flt, nowdate, nowtime

from seed import config
from seed.branches import branch_setup
from seed.capacity import capacity, print_table
from seed.common import SeedError, require

TITLE = "Tồn test (Stock Reconciliation) + bảng sức chứa"


def load(ctx, rep, rows=None):
    setup = branch_setup(ctx)
    rows = config.TEST_STOCK if rows is None else rows
    by_wh = OrderedDict()
    for key, code, qty in rows:
        if key not in setup:
            raise SeedError(f"Khóa chi nhánh '{key}' không có")
        require(ctx, "Item", code, "Tồn test")
        if not frappe.db.get_value("Item", code, "is_stock_item"):
            raise SeedError(f"Tồn test: {code} không quản lý tồn")
        by_wh.setdefault(key, []).append((code, float(qty)))
    override = {}
    for key, lines in by_wh.items():
        b = setup[key]
        wh = b["warehouse"]
        items = []
        for code, qty in lines:
            override[(wh, code)] = qty
            bin_ = frappe.db.get_value("Bin", {"item_code": code, "warehouse": wh}, ["actual_qty", "valuation_rate"],
                                       as_dict=True) or frappe._dict(actual_qty=0, valuation_rate=0)
            if flt(bin_.actual_qty) == qty:
                rep.add("skipped", f"{wh} {code}", f"đã = {qty:g}")
                continue
            rate = flt(bin_.valuation_rate) or flt(frappe.db.get_value("Item", code, "valuation_rate"))
            if qty > 0 and not rate:
                raise SeedError(f"{wh} {code}: không có giá vốn để đặt tồn {qty:g}")
            items.append({"item_code": code, "warehouse": wh, "qty": qty, "valuation_rate": rate,
                          "_from": flt(bin_.actual_qty)})
        if not items:
            continue
        detail = "; ".join(f"{i['item_code']} {i['_from']:g} -> {i['qty']:g}" for i in items)
        if ctx.apply:
            doc = frappe.get_doc({
                "doctype": "Stock Reconciliation", "company": ctx.company, "purpose": "Stock Reconciliation",
                "set_posting_time": 1, "posting_date": nowdate(), "posting_time": nowtime(),
                "cost_center": b["cost_center"], "set_warehouse": wh,
                "items": [{k: v for k, v in i.items() if k != "_from"} for i in items],
            })
            doc.insert()
            frappe.get_doc({"doctype": "Comment", "comment_type": "Info", "reference_doctype": "Stock Reconciliation",
                            "reference_name": doc.name,
                            "content": f"{config.TEST_STOCK_MARKER} (tools/seed s27_test_stock): {detail}"}).insert()
            if not ctx.trial:
                doc.submit()
            detail = f"{doc.name}: {detail}"
        rep.add("created", wh, f"{detail} ({config.TEST_STOCK_MARKER})")
    if ctx.in_db("Item", "TP-001"):
        print_table(capacity(setup, override))


def test_stock_docs():
    """Các Stock Reconciliation tồn test (đánh dấu bằng Comment) — dùng khi gỡ."""
    return sorted(set(frappe.get_all("Comment", filters={"reference_doctype": "Stock Reconciliation",
                                                          "content": ("like", f"{config.TEST_STOCK_MARKER}%")},
                                     pluck="reference_name")))
