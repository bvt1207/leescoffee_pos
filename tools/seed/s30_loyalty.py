"""Bước 30 (Giai đoạn 4, UAT): chương trình khách thành viên + SĐT khách mẫu + điểm đầu kỳ (config.LOYALTY, CUSTOMER_MOBILES,
OPENING_POINTS). Idempotent: chạy lại chỉ bổ sung phần thiếu, không đổi chương trình đã có (khác cấu hình -> cảnh báo).
"""
import frappe
from frappe.utils import add_days, nowdate

from seed import config
from seed.common import SeedError, require

TITLE = "Chương trình thành viên (Loyalty Program) + SĐT khách mẫu + điểm đầu kỳ"


def _program(ctx, rep):
    L = config.LOYALTY
    expense = ctx.full(L["expense_account_base"])
    require(ctx, "Account", expense, "Loyalty Program")
    name = L["name"]
    if frappe.db.exists("Loyalty Program", name):
        doc = frappe.get_doc("Loyalty Program", name)
        diff = [f for f, v in (("conversion_factor", L["conversion_factor"]), ("expense_account", expense)) if str(doc.get(f)) != str(v)
                and not (f == "conversion_factor" and float(doc.get(f) or 0) == float(v))]
        if diff:
            rep.warn(f"Loyalty Program '{name}' khác cấu hình ở {diff} -> giữ nguyên (sửa tay nếu cần)")
        rep.add("skipped", name)
        return name
    if ctx.apply:
        frappe.get_doc({"doctype": "Loyalty Program", "loyalty_program_name": name, "loyalty_program_type": "Single Tier Program",
                        "from_date": nowdate(), "company": ctx.company, "conversion_factor": L["conversion_factor"],
                        "expiry_duration": L["expiry_days"], "expense_account": expense, "cost_center": ctx.cost_center,
                        "customer_group": L["customer_group"], "auto_opt_in": 0,
                        "collection_rules": [{"tier_name": L["tier"], "collection_factor": L["collection_factor"], "min_spent": 0}]}).insert()
    ctx.plan("Loyalty Program", name)
    rep.add("created", name, f"{L['collection_factor']:,} đ = 1 điểm; 1 điểm = {L['conversion_factor']:,} đ; TK {expense}")
    return name


def load(ctx, rep):
    program = _program(ctx, rep)
    group = config.LOYALTY["customer_group"]
    for cust, mobile in config.CUSTOMER_MOBILES.items():
        require(ctx, "Customer", cust, "SĐT khách mẫu")
        cur = frappe.db.get_value("Customer", cust, ["mobile_number", "loyalty_program", "customer_group"], as_dict=True)
        other = frappe.db.get_value("Customer", {"mobile_number": mobile, "name": ["!=", cust]}, "name")
        if other:
            raise SeedError(f"SĐT {mobile} đã thuộc khách '{other}' -> sửa config.CUSTOMER_MOBILES")
        upd = {}
        if not cur.mobile_number:
            upd["mobile_number"] = mobile
        elif cur.mobile_number != mobile:
            rep.warn(f"{cust}: đã có SĐT {cur.mobile_number} (khác {mobile}) -> giữ nguyên")
        if cur.customer_group == group and not cur.loyalty_program:
            upd["loyalty_program"] = program
        if not upd:
            rep.add("skipped", cust)
            continue
        detail = ", ".join(f"{k}={v}" for k, v in upd.items())
        if ctx.apply:
            frappe.db.set_value("Customer", cust, dict(upd))
        rep.add("updated", cust, detail)
    for cust, pts in config.OPENING_POINTS.items():
        have = frappe.get_all("Loyalty Point Entry", filters={"customer": cust, "loyalty_program": program, "purchase_amount": 0,
                                                             "invoice": ["is", "not set"], "loyalty_points": [">", 0]}, pluck="name")
        if have:
            rep.add("skipped", f"điểm đầu kỳ {cust}", ", ".join(have))
            continue
        if ctx.apply:
            lpe = frappe.get_doc({"doctype": "Loyalty Point Entry", "loyalty_program": program, "loyalty_program_tier": config.LOYALTY["tier"],
                                  "customer": cust, "loyalty_points": pts, "purchase_amount": 0, "posting_date": nowdate(),
                                  "expiry_date": add_days(nowdate(), config.LOYALTY["expiry_days"]), "invoice_type": "POS Invoice",
                                  "company": ctx.company}).insert(ignore_permissions=True)
            lpe.add_comment("Comment", config.OPENING_POINTS_MARKER)
        rep.add("created", f"điểm đầu kỳ {cust}", f"{pts} điểm")
