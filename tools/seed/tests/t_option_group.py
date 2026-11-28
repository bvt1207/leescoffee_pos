"""Test s21_option_group.load: tạo nhóm (giá trị + phụ thu + áp dụng / loại trừ), chạy lại bỏ qua, đổi phụ thu -> cập nhật."""
import frappe

from seed import s21_option_group
from seed.tests._util import check, cleanup, run_load

GROUP, ITEM, TITLE = "ZZTEST-IG-OPT", "ZZTEST-OPT-ITEM", "ZZTEST-OPT Topping"


def _targets():
    groups = [("MYPOS Option Group", n) for n in frappe.get_all("MYPOS Option Group", filters={"title": TITLE}, pluck="name")]
    return (*groups, ("Item", ITEM), ("Item Group", GROUP))


def run():
    try:
        cleanup(*_targets())
        root = frappe.db.sql("select name from `tabItem Group` where ifnull(parent_item_group, '') = '' limit 1", pluck=True)[0]
        frappe.get_doc({"doctype": "Item Group", "item_group_name": GROUP, "parent_item_group": root, "is_group": 0}).insert()
        frappe.get_doc({"doctype": "Item", "item_code": ITEM, "item_name": "ZZTEST Opt", "item_group": GROUP,
                        "stock_uom": "Nos", "is_stock_item": 0}).insert()
        frappe.db.commit()
        rows = [{"title": TITLE, "selection_type": "Chọn nhiều", "required": 0, "sort_order": 30, "legacy_field": "none",
                 "values": (("Trân châu", 0, 10000), ("Thạch", 0, 5000)),
                 "targets": (("Item Group", GROUP, 0), ("Item", ITEM, 1))}]
        c = run_load(s21_option_group, rows)
        check(c["created"] == 1, f"lần 1: {c}")
        name = frappe.get_all("MYPOS Option Group", filters={"title": TITLE}, pluck="name")
        check(len(name) == 1, str(name))
        doc = frappe.get_doc("MYPOS Option Group", name[0])
        check([(v.label, float(v.extra_price)) for v in doc.values] == [("Trân châu", 10000.0), ("Thạch", 5000.0)], "giá trị")
        check([(t.target_type, t.exclude) for t in doc.targets] == [("Item Group", 0), ("Item", 1)], "áp dụng / loại trừ")
        c = run_load(s21_option_group, rows)
        check(c["skipped"] == 1 and c["created"] == 0 and c["updated"] == 0, f"lần 2 (idempotent): {c}")
        rows[0]["values"] = (("Trân châu", 0, 12000), ("Thạch", 0, 5000))
        c = run_load(s21_option_group, rows)
        check(c["updated"] == 1, f"đổi phụ thu: {c}")
        check(len(frappe.get_all("MYPOS Option Group", filters={"title": TITLE})) == 1, "không tạo nhóm thứ 2")
        print("PASS t_option_group")
        return "PASS"
    finally:
        cleanup(*_targets())
