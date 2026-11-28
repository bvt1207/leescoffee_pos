"""Bảng sức chứa dự kiến trên /pos theo từng chi nhánh (dùng chung s27 và tests/v_bundle_capacity).

Số = công thức của mypos (stock_availability.available_map: tồn sổ - đã bán chưa gộp - đơn nháp; bundle = min(floor(tồn NL /
định mức))). Định mức đọc từ clean/product_bundle.csv. override {(kho, mã): số lượng tồn sổ mới} = tồn test chưa ghi sổ
(dry-run / trial chưa submit Stock Reconciliation).
"""
from collections import OrderedDict
from math import floor

import frappe

from seed.common import read_csv

EPS = 1e-9


def capacity(setup, override=None, stock_items=("TP-001", "TP-002")):
    """{chi nhánh: {mã: (số, [nguyên liệu thiếu])}} — mã bundle (24 size) + món quản lý tồn."""
    from mypos.mypos.doctype.pos_invoice_hooks.stock_availability import available_map

    recipe = OrderedDict()
    for r in read_csv("product_bundle.csv"):
        recipe.setdefault(r["parent_item"], {})[r["item_code"]] = float(r["qty"])
    comps = sorted({c for d in recipe.values() for c in d} | set(stock_items))
    out = OrderedDict()
    for b in setup.values():
        wh = b["warehouse"]
        avail = {c: v[0] for c, v in available_map(comps, wh).items()}
        bins = {r.item_code: float(r.actual_qty) for r in frappe.get_all(
            "Bin", filters={"warehouse": wh, "item_code": ("in", comps)}, fields=["item_code", "actual_qty"])}
        for (w, code), qty in (override or {}).items():
            if w == wh:
                avail[code] = qty - (bins.get(code, 0.0) - avail.get(code, 0.0))
        rows = OrderedDict()
        for parent, need in recipe.items():
            per = {c: floor(avail.get(c, 0.0) / q + EPS) for c, q in need.items()}
            n = max(0, min(per.values()))
            rows[parent] = (n, sorted(c for c, k in per.items() if k < 1))
        for code in stock_items:
            rows[code] = (max(0, floor(avail.get(code, 0.0) + EPS)), [])
        out[b["branch"]] = rows
    return out


def print_table(cap):
    branches = list(cap)
    print("  Sức chứa dự kiến (số ly / số cái; 0 = đỏ, thẻ mờ trên /pos):")
    print("  " + f"{'Mã':<10}" + "".join(f"{b.replace('Chi nhánh ', ''):>16}" for b in branches) + "  Thiếu")
    codes = list(next(iter(cap.values())))
    for code in codes:
        cells, short = [], set()
        for b in branches:
            n, s = cap[b][code]
            cells.append(f"{n:>16}")
            short |= set(s)
        print("  " + f"{code:<10}" + "".join(cells) + ("  " + ", ".join(sorted(short)) if short else ""))
    zeros = [(b.replace("Chi nhánh ", ""), code) for b in branches for code in codes if cap[b][code][0] == 0]
    print(f"  Về 0: {zeros or 'không có'}")
