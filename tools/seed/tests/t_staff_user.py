"""Test s24_staff_user + s26_user_permission: tạo user + role, chạy lại bỏ qua; mật khẩu dev chỉ đặt cho user trong danh sách
(từ chối Administrator); User Permission Branch tạo 1 lần; dưới user đó get_list / has_permission chỉ thấy thẻ bàn chi nhánh mình."""
import os
import secrets

import frappe

from seed import config, s24_staff_user, s26_user_permission
from seed.common import Ctx, Report, SeedError
from seed.tests._util import check, cleanup, run_load

USER = "zztest.staff@example.com"
B1, B2 = "ZZTEST-BR-UP1", "ZZTEST-BR-UP2"
CARDS = ("ZZTEST-UP1-1", "ZZTEST-UP2-1")


def _targets():
    ups = [("User Permission", n) for n in frappe.get_all("User Permission", filters={"user": USER}, pluck="name")]
    contacts = [("Contact", n) for n in frappe.get_all("Contact", filters={"email_id": USER}, pluck="name")]
    return (*ups, *[("MYPOS Buzzer", c) for c in CARDS], *contacts, ("User", USER), ("Branch", B1), ("Branch", B2))


def _ctx(reset=False):
    c = Ctx("apply")
    c.reset_staff_passwords = reset
    return c


def run():
    old_env = os.environ.get(config.STAFF_PASSWORD_ENV)
    try:
        cleanup(*_targets())
        rows = [{"email": USER, "first_name": "ZZTEST", "last_name": "Staff", "roles": [config.KITCHEN_ROLE]}]
        c = run_load(s24_staff_user, rows)
        check(c["created"] == 1, f"lần 1: {c}")
        check(frappe.db.exists("Has Role", {"parent": USER, "role": config.KITCHEN_ROLE}), "thiếu role")
        c = run_load(s24_staff_user, rows)
        check(c["skipped"] == 1 and c["created"] == 0, f"lần 2 (idempotent): {c}")

        pwd = secrets.token_urlsafe(12)
        os.environ[config.STAFF_PASSWORD_ENV] = pwd
        rep = Report("s24_staff_user", "", "apply")
        s24_staff_user.load(_ctx(True), rep, rows, password_users=[USER])
        frappe.db.commit()
        from frappe.utils.password import check_password

        check(check_password(USER, pwd) == USER, "mật khẩu dev chưa đặt")
        try:
            s24_staff_user.load(_ctx(True), Report("x", "", "apply"), rows, password_users=["Administrator"])
            check(False, "phải từ chối đặt mật khẩu Administrator")
        except SeedError:
            frappe.db.rollback()

        for b, card in ((B1, CARDS[0]), (B2, CARDS[1])):
            frappe.get_doc({"doctype": "Branch", "branch": b}).insert()
            frappe.get_doc({"doctype": "MYPOS Buzzer", "buzzer_number": card, "branch": b, "status": "Sẵn sàng"}).insert()
        frappe.db.commit()
        up_rows = [{"user": USER, "allow": "Branch", "for_value": B1, "applicable_for": None, "is_default": 1}]
        c = run_load(s26_user_permission, up_rows)
        check(c["created"] == 1, f"User Permission lần 1: {c}")
        c = run_load(s26_user_permission, up_rows)
        check(c["skipped"] == 1 and c["created"] == 0, f"User Permission lần 2: {c}")
        try:
            run_load(s26_user_permission, [{**up_rows[0], "for_value": B2}])
            check(False, "User Permission chi nhánh khác phải bị chặn")
        except SeedError:
            frappe.db.rollback()

        frappe.clear_cache(user=USER)
        frappe.set_user(USER)
        try:
            seen = set(frappe.get_list("MYPOS Buzzer", filters={"name": ("in", CARDS)}, pluck="name"))
            other = frappe.has_permission("MYPOS Buzzer", "read", doc=CARDS[1])
        finally:
            frappe.set_user("Administrator")
        check(seen == {CARDS[0]}, f"chỉ thấy thẻ chi nhánh mình: {seen}")
        check(not other, "has_permission thẻ chi nhánh khác phải False")
        print("PASS t_staff_user")
        return "PASS"
    finally:
        if old_env is None:
            os.environ.pop(config.STAFF_PASSWORD_ENV, None)
        else:
            os.environ[config.STAFF_PASSWORD_ENV] = old_env
        frappe.set_user("Administrator")
        cleanup(*_targets())
