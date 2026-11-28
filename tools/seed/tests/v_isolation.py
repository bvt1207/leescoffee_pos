"""Kiểm sau apply (CHỈ ĐỌC): mỗi user thử chỉ thấy dữ liệu chi nhánh mình trên Desk (User Permission) và thuộc đúng POS Profile
trên /pos (Applicable for Users)."""
import frappe

from seed.branches import branch_setup
from seed.common import Ctx
from seed.tests._util import check


def _as(user, fn):
    frappe.set_user(user)
    try:
        return fn()
    finally:
        frappe.set_user("Administrator")


def run():
    from mypos.mypos.doctype.branch_config.branch_config import resolve_pos_profile_name

    setup = branch_setup(Ctx("dry-run"))
    profiles = {b["pos_profile"] for b in setup.values()}
    for b in setup.values():
        others = profiles - {b["pos_profile"]}
        other_cards = frappe.get_all("MYPOS Buzzer", filters={"branch": ("!=", b["branch"])}, pluck="name", limit=1)
        for role, user in (("thu ngân", b["cashier"]), ("pha chế", b["kitchen"]), ("quản lý", b["manager"])):
            frappe.clear_cache(user=user)
            own = _as(user, lambda: resolve_pos_profile_name())
            check(own == b["pos_profile"], f"{user}: /pos thuộc {own}, mong đợi {b['pos_profile']}")
            cards = _as(user, lambda: frappe.get_list("MYPOS Buzzer", fields=["name", "branch"], limit_page_length=0))
            check(cards and all(c.branch == b["branch"] for c in cards), f"{user}: thẻ bàn ngoài chi nhánh {cards}")
            if other_cards:
                check(not _as(user, lambda: frappe.has_permission("MYPOS Buzzer", "read", doc=other_cards[0])),
                      f"{user}: đọc được thẻ chi nhánh khác")
            if role != "pha chế":  # POS KITCHEN không có quyền đọc POS Invoice / POS Profile trên Desk
                invs = _as(user, lambda: frappe.get_list("POS Invoice", fields=["pos_profile"], limit_page_length=0))
                check(all(i.pos_profile == b["pos_profile"] for i in invs), f"{user}: thấy đơn chi nhánh khác")
                pl = set(_as(user, lambda: frappe.get_list("POS Profile", pluck="name")))
                check(pl == {b["pos_profile"]}, f"{user}: thấy POS Profile {pl}")
                check(not any(_as(user, lambda p=p: frappe.has_permission("POS Profile", "read", doc=p)) for p in others),
                      f"{user}: đọc được POS Profile chi nhánh khác")
            print(f"  {role:<8} {user:<34} -> {own}, {len(cards)} thẻ bàn")
    print("PASS v_isolation")
    return "PASS"
