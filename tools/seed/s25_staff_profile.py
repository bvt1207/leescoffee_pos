"""Bước 25 (Giai đoạn 3): thêm pha chế + quản lý thử vào "Applicable for Users" của POS Profile chi nhánh mình (Default).

mypos yêu cầu: màn Pha chế / /pos/status lọc theo profile user thuộc về (pha chế phải có trong danh sách); quản lý bán / tự mở ca
ở /pos cũng phải có. Mỗi user Default ở đúng 1 profile (chỉ thêm vào profile chi nhánh mình). Dòng user khác giữ nguyên.
"""
import frappe

from seed.branches import branch_setup
from seed.common import SeedError, require

TITLE = "POS Profile: thêm pha chế + quản lý (Applicable for Users)"


def load(ctx, rep, rows=None):
    setup = branch_setup(ctx)
    staff = {u for b in setup.values() for u in (b["kitchen"], b["manager"])}
    for b in setup.values():
        name = b["pos_profile"]
        require(ctx, "POS Profile", name, "Applicable for Users")
        for u in (b["kitchen"], b["manager"]):
            require(ctx, "User", u, f"POS Profile '{name}'")
        if not ctx.in_db("POS Profile", name):
            rep.add("created", name, "(profile sẽ tạo ở s18)")
            continue
        doc = frappe.get_doc("POS Profile", name)
        users = {r.user: r for r in doc.applicable_for_users}
        add = [u for u in (b["kitchen"], b["manager"]) if u not in users]
        fix = [u for u in (b["kitchen"], b["manager"]) if u in users and not users[u].default]
        # nhân viên thử của chi nhánh KHÁC lỡ nằm trong profile này -> lỗi (không tự xóa)
        wrong = [u for u in users if u in staff and u not in (b["kitchen"], b["manager"])]
        if wrong:
            raise SeedError(f"{name}: có nhân viên thử của chi nhánh khác {wrong} -> gỡ tay")
        if not add and not fix:
            rep.add("skipped", name)
            continue
        if ctx.apply:
            for u in add:
                doc.append("applicable_for_users", {"user": u, "default": 1})
            for u in fix:
                users[u].default = 1
            doc.save()
        rep.add("updated", name, ", ".join([f"thêm {u}" for u in add] + [f"default {u}" for u in fix]))
