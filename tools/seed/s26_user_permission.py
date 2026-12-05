"""Bước 26 (Giai đoạn 3): User Permission giới hạn mỗi user thử theo chi nhánh của mình (chỉ có tác dụng trên Desk).

| Allow | User | apply_to_all_doctypes | Vì sao |
|---|---|---|---|
| POS Profile | thu ngân, pha chế, quản lý | 1 | POS Invoice / ca / Sales Invoice không có field Branch, chỉ link pos_profile |
| Branch | thu ngân, pha chế, quản lý | 1 | MYPOS Buzzer, MYPOS Order QR, POS Profile link Branch; không có HRMS nên Branch không ở doctype khác |
| Warehouse | quản lý | 0, chỉ config.MANAGER_WAREHOUSE_DOCTYPES | Item có bảng kho mặc định -> áp mọi doctype dễ chặn nhầm |
| Account (6 TK chi nhánh) | quản lý | 0, chỉ GL Entry | report General Ledger lọc theo chi nhánh (mypos 0.4.0) |
| Cost Center | quản lý | 0, GL Entry + Sales Invoice + PO / PR / PI / Payment Entry / Stock Entry | General Ledger + Gross Profit (0.4.0); mua hàng (0.5.0) |
| Warehouse (thêm 0.5.0) | quản lý | 0, + Purchase Order / Receipt / Invoice | chứng từ mua của chi nhánh |
| Account (thêm 0.5.0) | quản lý | 0, Payment Entry: 6 TK chi nhánh + TK phải trả mặc định Company | trả NCC chỉ từ TK chi nhánh |
| Mode of Payment (0.5.0) | quản lý | 0, Payment Entry / Purchase Invoice / Purchase Order | Cash + QR Bank Transfer của chi nhánh |
Company: không đặt (site 1 Company). Màn /pos đọc bằng get_all -> không bị User Permission ảnh hưởng; cô lập /pos là nhờ
Applicable for Users (s25).
Đã có đúng -> bỏ qua; khác apply_to_all / is_default -> sửa; user có User Permission cùng Allow nhưng KHÁC giá trị
(chi nhánh khác) -> lỗi, không tự xóa.
rows (test): [{"user", "allow", "for_value", "applicable_for" (None = mọi doctype), "is_default"}].
"""
import frappe

from seed import config
from seed.branches import branch_setup
from seed.common import SeedError, require

TITLE = "User Permission theo chi nhánh"


def wanted_rows(ctx):
    out = []
    for b in branch_setup(ctx).values():
        for user in (b["cashier"], b["kitchen"], b["manager"]):
            out.append({"user": user, "allow": "POS Profile", "for_value": b["pos_profile"], "applicable_for": None,
                        "is_default": 1})
            out.append({"user": user, "allow": "Branch", "for_value": b["branch"], "applicable_for": None, "is_default": 1})
        for dt in config.MANAGER_WAREHOUSE_DOCTYPES:
            out.append({"user": b["manager"], "allow": "Warehouse", "for_value": b["warehouse"], "applicable_for": dt,
                        "is_default": 0})
        for dt in config.MANAGER_ACCOUNT_DOCTYPES:
            for acc in b["accounts"]:
                out.append({"user": b["manager"], "allow": "Account", "for_value": acc, "applicable_for": dt, "is_default": 0})
        for dt in config.MANAGER_COST_CENTER_DOCTYPES:
            out.append({"user": b["manager"], "allow": "Cost Center", "for_value": b["cost_center"], "applicable_for": dt,
                        "is_default": 0})
        payable = frappe.get_cached_value("Company", ctx.company, "default_payable_account")
        if not payable:
            raise SeedError(f"Company {ctx.company} chưa có Default Payable Account (cần cho User Permission Payment Entry)")
        for dt in config.MANAGER_PAYMENT_ACCOUNT_DOCTYPES:
            for acc in b["accounts"] + [payable]:
                out.append({"user": b["manager"], "allow": "Account", "for_value": acc, "applicable_for": dt, "is_default": 0})
        for dt in config.MANAGER_MODE_OF_PAYMENT_DOCTYPES:
            for mode in (b["cash_mode"], b["bank_mode"]):
                out.append({"user": b["manager"], "allow": "Mode of Payment", "for_value": mode, "applicable_for": dt,
                            "is_default": 0})
    return out


def load(ctx, rep, rows=None):
    rows = wanted_rows(ctx) if rows is None else rows
    allowed_values = {}
    for r in rows:
        allowed_values.setdefault((r["user"], r["allow"]), set()).add(r["for_value"])
    for (user, allow), values in allowed_values.items():
        if not ctx.in_db("User", user):
            continue
        other = frappe.get_all("User Permission", filters={"user": user, "allow": allow, "for_value": ("not in", list(values))},
                               pluck="for_value")
        if other:
            raise SeedError(f"{user}: đã có User Permission {allow} = {sorted(set(other))} (khác chi nhánh) -> gỡ tay rồi chạy lại")
    for r in rows:
        require(ctx, "User", r["user"], "User Permission")
        require(ctx, r["allow"], r["for_value"], f"User Permission {r['user']}")
        key = f"{r['user']} | {r['allow']} = {r['for_value']}" + (f" | chỉ {r['applicable_for']}" if r["applicable_for"] else "")
        all_dt = 0 if r["applicable_for"] else 1
        flt = {"user": r["user"], "allow": r["allow"], "for_value": r["for_value"],
               "applicable_for": r["applicable_for"] or ("is", "not set")}
        name = frappe.db.get_value("User Permission", flt, "name") if ctx.in_db("User", r["user"]) else None
        if not name:
            if ctx.apply:
                frappe.get_doc({"doctype": "User Permission", "user": r["user"], "allow": r["allow"],
                                "for_value": r["for_value"], "apply_to_all_doctypes": all_dt,
                                "applicable_for": r["applicable_for"], "is_default": r["is_default"]}).insert()
            rep.add("created", key)
            continue
        cur = frappe.db.get_value("User Permission", name, ["apply_to_all_doctypes", "is_default"], as_dict=True)
        diff = [f for f, v in (("apply_to_all_doctypes", all_dt), ("is_default", r["is_default"])) if int(cur[f] or 0) != v]
        if not diff:
            rep.add("skipped", key)
            continue
        if ctx.apply:
            doc = frappe.get_doc("User Permission", name)
            doc.apply_to_all_doctypes, doc.is_default = all_dt, r["is_default"]
            doc.save()
        rep.add("updated", key, ", ".join(diff))
