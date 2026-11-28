"""Kiểm sau apply (CHỈ ĐỌC): số mypos (stock_snapshot) = bảng capacity.py; 24 món bundle có số; đúng các món dự kiến về 0
(tồn test s27), còn lại > 0."""
import frappe

from seed.branches import branch_setup
from seed.capacity import capacity, print_table
from seed.common import Ctx, read_csv
from seed.tests._util import check

# Kết quả mong đợi của config.TEST_STOCK (khóa chi nhánh -> mã về 0)
EXPECTED_ZERO = {"C": {"TP-007-S", "TP-007-M", "TP-007-L", "TP-002"}, "B": {"TP-006-L"}, "A": set()}


def run():
    from mypos.mypos.doctype.pos_invoice_hooks.stock_availability import stock_snapshot

    setup = branch_setup(Ctx("dry-run"))
    parents = sorted({r["parent_item"] for r in read_csv("product_bundle.csv")})
    cap = capacity(setup)
    print_table(cap)
    for key, b in setup.items():
        snap = stock_snapshot(parents + ["TP-001", "TP-002"], b["warehouse"])
        missing = [p for p in parents if snap.get(p, {}).get("kind") != "bundle"]
        check(not missing, f"{b['branch']}: món chưa có số bundle {missing}")
        diff = {c: (snap[c]["qty"], cap[b["branch"]][c][0]) for c in cap[b["branch"]] if snap.get(c, {}).get("qty") != cap[b["branch"]][c][0]}
        check(not diff, f"{b['branch']}: mypos khác bảng dự kiến {diff}")
        zeros = {c for c, (n, _s) in cap[b["branch"]].items() if n == 0}
        check(zeros == EXPECTED_ZERO[key], f"{b['branch']}: về 0 {sorted(zeros)}, mong đợi {sorted(EXPECTED_ZERO[key])}")
    print("PASS v_bundle_capacity")
    return "PASS"
