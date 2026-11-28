"""Test s23_product_bundle.load: tạo / bỏ qua / cập nhật định mức; chặn món cha quản lý tồn, sai UOM, định mức <= 0 (không ghi gì)."""
import frappe

from seed import s23_product_bundle
from seed.common import SeedError
from seed.tests._util import check, cleanup, run_load

GROUP = "ZZTEST-IG-PB"
PARENT, STOCK_PARENT, A, B = "ZZTEST-PB-P", "ZZTEST-PB-S", "ZZTEST-PB-A", "ZZTEST-PB-B"


def _targets():
    bundles = [("Product Bundle", n) for n in frappe.get_all("Product Bundle", filters={"new_item_code": ("like", "ZZTEST-PB-%")}, pluck="name")]
    return (*bundles, ("Item", PARENT), ("Item", STOCK_PARENT), ("Item", A), ("Item", B), ("Item Group", GROUP))


def _rows(qty_a="2", uom_a="Nos", parent=PARENT):
    return [{"parent_item": parent, "item_code": A, "qty": qty_a, "uom": uom_a},
            {"parent_item": parent, "item_code": B, "qty": "1", "uom": "Nos"}]


def _expect_error(rows, what):
    try:
        run_load(s23_product_bundle, rows)
    except SeedError:
        frappe.db.rollback()
        return
    check(False, f"{what}: phải bị chặn")


def run():
    try:
        cleanup(*_targets())
        root = frappe.db.sql("select name from `tabItem Group` where ifnull(parent_item_group, '') = '' limit 1", pluck=True)[0]
        frappe.get_doc({"doctype": "Item Group", "item_group_name": GROUP, "parent_item_group": root, "is_group": 0}).insert()
        for code, stock in ((PARENT, 0), (STOCK_PARENT, 1), (A, 1), (B, 1)):
            frappe.get_doc({"doctype": "Item", "item_code": code, "item_name": code, "item_group": GROUP,
                            "stock_uom": "Nos", "is_stock_item": stock}).insert()
        frappe.db.commit()
        _expect_error(_rows(parent=STOCK_PARENT), "món cha quản lý tồn")
        _expect_error(_rows(uom_a="Gram"), "sai UOM")
        _expect_error(_rows(qty_a="0"), "định mức 0")
        check(not frappe.db.exists("Product Bundle", {"new_item_code": PARENT}), "lỗi kiểm tra không được ghi gì")
        c = run_load(s23_product_bundle, _rows())
        check(c["created"] == 1, f"lần 1: {c}")
        c = run_load(s23_product_bundle, _rows())
        check(c["skipped"] == 1 and c["created"] == 0, f"lần 2 (idempotent): {c}")
        c = run_load(s23_product_bundle, _rows(qty_a="3"))
        check(c["updated"] == 1, f"đổi định mức: {c}")
        pb = frappe.db.get_value("Product Bundle", {"new_item_code": PARENT}, "name")
        got = frappe.get_all("Product Bundle Item", filters={"parent": pb, "item_code": A}, pluck="qty")
        check(got == [3], f"định mức mới: {got}")
        print("PASS t_product_bundle")
        return "PASS"
    finally:
        cleanup(*_targets())
