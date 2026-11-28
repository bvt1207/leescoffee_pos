"""Kiểm sau apply (CHỈ ĐỌC): 3 MYPOS Menu đủ món, không trùng; cờ Gửi pha chế = 0 đúng config.MENU_NO_KITCHEN, còn lại = 1."""
import frappe

from seed import config
from seed.branches import branch_setup
from seed.common import Ctx
from seed.tests._util import check


def run():
    for b in branch_setup(Ctx("dry-run")).values():
        rows = frappe.get_all("MYPOS Menu Item", filters={"parent": b["menu"], "parenttype": "MYPOS Menu"},
                              fields=["item_code", "send_to_kitchen"], order_by="idx")
        codes = [r.item_code for r in rows]
        check(codes == list(config.MENU_ITEMS), f"{b['menu']}: món {codes}")
        bad = {r.item_code: r.send_to_kitchen for r in rows
               if r.send_to_kitchen != (0 if r.item_code in config.MENU_NO_KITCHEN else 1)}
        check(not bad, f"{b['menu']}: cờ sai {bad}")
        print(f"  {b['menu']}: {len(rows)} món, Gửi pha chế = 0: {[r.item_code for r in rows if not r.send_to_kitchen]}")
    print("PASS v_menu_flags")
    return "PASS"
