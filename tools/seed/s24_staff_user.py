"""Bước 24 (Giai đoạn 3): user pha chế + quản lý thử mỗi chi nhánh (config.STAFF, @example.com) + mật khẩu dev (tùy chọn).

Role đúng tên trong app mypos: pha chế = POS KITCHEN; quản lý = POS MANAGER (+ config.MANAGER_EXTRA_ROLES, hiện rỗng).
User đã có: bật lại + thêm role thiếu; quản lý: GỠ config.MANAGER_REMOVED_ROLES (mypos 0.4.0). Không gỡ role nào khác. Không gửi email.

Mật khẩu (Q6): CHỈ khi chạy với --reset-staff-passwords; giá trị đọc từ biến môi trường config.STAFF_PASSWORD_ENV, không ghi
ở đâu cả, không in ra. Áp cho ĐÚNG danh sách: 3 thu ngân thử (config.TEST_CASHIERS) + 6 nhân viên (config.STAFF) — mọi email
phải @example.com và nằm trong danh sách; Administrator / user khác không bao giờ bị đụng.
rows (test): [{"email", "first_name", "last_name", "roles": [...]}]; password_users (test): danh sách user đặt mật khẩu.
"""
import os

import frappe

from seed import config
from seed.branches import branch_setup
from seed.common import SeedError

TITLE = "User pha chế / quản lý thử + mật khẩu dev"


def _staff_rows(ctx):
    out = []
    for b in branch_setup(ctx).values():
        label = b["branch"].replace("Chi nhánh ", "")
        out.append({"email": b["kitchen"], "first_name": "Pha chế", "last_name": label, "roles": [config.KITCHEN_ROLE]})
        out.append({"email": b["manager"], "first_name": "Quản lý", "last_name": label,
                    "roles": [config.MANAGER_ROLE, *config.MANAGER_EXTRA_ROLES],
                    "remove_roles": list(config.MANAGER_REMOVED_ROLES)})
    return out


def allowed_password_users():
    """Danh sách DUY NHẤT được đặt mật khẩu bởi script này."""
    users = list(config.TEST_CASHIERS.values())
    for s in config.STAFF.values():
        users += [s["kitchen"], s["manager"]]
    return users


def load(ctx, rep, rows=None, password_users=None):
    rows = _staff_rows(ctx) if rows is None else rows
    for r in rows:
        email = r["email"]
        if not email.endswith("@example.com"):
            raise SeedError(f"User thử phải là @example.com: {email}")
        missing_roles = [x for x in r["roles"] if not frappe.db.exists("Role", x)]
        if missing_roles:
            raise SeedError(f"Chưa có Role {missing_roles} (mypos / ERPNext chưa cài?)")
        cur = frappe.db.get_value("User", email, ["enabled", "user_type"], as_dict=True)
        if not cur:
            if ctx.apply:
                frappe.get_doc({"doctype": "User", "email": email, "first_name": r["first_name"],
                                "last_name": r["last_name"], "user_type": "System User", "enabled": 1,
                                "send_welcome_email": 0, "roles": [{"role": x} for x in r["roles"]]}).insert()
            ctx.plan("User", email)
            rep.add("created", email, f"roles {', '.join(r['roles'])}")
            continue
        have = set(frappe.get_all("Has Role", filters={"parent": email, "parenttype": "User"}, pluck="role"))
        add = [x for x in r["roles"] if x not in have]
        remove = [x for x in r.get("remove_roles") or [] if x in have and x not in r["roles"]]
        diff = (["enabled=1"] if not cur.enabled else []) + (["System User"] if cur.user_type != "System User" else [])
        diff += [f"thêm role {x}" for x in add] + [f"gỡ role {x}" for x in remove]
        if not diff:
            rep.add("skipped", email)
            continue
        if ctx.apply:
            doc = frappe.get_doc("User", email)
            doc.enabled, doc.user_type = 1, "System User"
            for x in add:
                doc.append("roles", {"role": x})
            if remove:
                doc.set("roles", [d for d in doc.roles if d.role not in remove])
            doc.save()
        rep.add("updated", email, ", ".join(diff))

    if not getattr(ctx, "reset_staff_passwords", False):
        return
    password = os.environ.get(config.STAFF_PASSWORD_ENV) or ""
    if not password:
        raise SeedError(f"--reset-staff-passwords cần biến môi trường {config.STAFF_PASSWORD_ENV} (không ghi vào file)")
    allowed = set(allowed_password_users())
    targets = allowed_password_users() if password_users is None else list(password_users)
    from frappe.utils.password import update_password

    for user in targets:
        if user not in allowed and not (password_users is not None and user.startswith("zztest.")):
            raise SeedError(f"Không đặt mật khẩu cho '{user}': ngoài danh sách cho phép")
        if user in ("Administrator", "Guest") or not user.endswith("@example.com"):
            raise SeedError(f"Từ chối đặt mật khẩu cho '{user}'")
        if not ctx.exists("User", user):
            raise SeedError(f"User '{user}' chưa có")
        if ctx.apply:
            update_password(user, password)
        rep.add("updated", user, "đặt lại mật khẩu dev (không in)")
