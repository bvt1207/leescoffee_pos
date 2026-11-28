"""Test s20_buzzer.load: tạo 6 thẻ "<mã><số>" gắn Branch, chạy lại bỏ qua, thẻ trùng tên ở Branch khác -> lỗi."""
import frappe

from seed import config, s20_buzzer
from seed.common import SeedError
from seed.tests._util import check, cleanup, run_load

BRANCH, BRANCH2, CODE = "ZZTEST-BR-BZ", "ZZTEST-BR-BZ2", "ZZTEST-BZ"


def _targets():
    return (*[("MYPOS Buzzer", f"{CODE}{i}") for i in range(1, config.BUZZERS_PER_BRANCH + 1)],
            ("Branch", BRANCH), ("Branch", BRANCH2))


def run():
    try:
        cleanup(*_targets())
        for b in (BRANCH, BRANCH2):
            frappe.get_doc({"doctype": "Branch", "branch": b}).insert()
        frappe.db.commit()
        rows = [{"branch": BRANCH, "code": CODE}]
        c = run_load(s20_buzzer, rows)
        check(c["created"] == config.BUZZERS_PER_BRANCH, f"lần 1: {c}")
        got = frappe.get_all("MYPOS Buzzer", filters={"name": ("like", f"{CODE}%")}, fields=["name", "branch", "status"])
        check(len(got) == config.BUZZERS_PER_BRANCH and all(g.branch == BRANCH and g.status == "Sẵn sàng" for g in got), str(got))
        c = run_load(s20_buzzer, rows)
        check(c["skipped"] == config.BUZZERS_PER_BRANCH and c["created"] == 0, f"lần 2 (idempotent): {c}")
        try:
            run_load(s20_buzzer, [{"branch": BRANCH2, "code": CODE}])
            check(False, "thẻ trùng tên ở Branch khác phải bị chặn")
        except SeedError:
            frappe.db.rollback()
        print("PASS t_buzzer")
        return "PASS"
    finally:
        cleanup(*_targets())
