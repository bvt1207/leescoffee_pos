"""Bước 29 (Giai đoạn 3): khuyến mãi GIẢM TRÊN CẢ HÓA ĐƠN mẫu (Pricing Rule apply_on = Transaction), mỗi chi nhánh MỘT luật theo
"For Price List" (Price List bán của chi nhánh) — config.TRANSACTION_RULE. Dùng để test mypos (docs/rules/options.md §10).

- Nhận diện theo title "<config title> - <Price List>" (3 luật cùng nội dung, khác Price List -> mỗi hóa đơn chỉ khớp một luật).
- valid_from = ngày tạo (chỉ đặt khi TẠO; chạy lại không dời ngày), không ngày kết thúc.
- Không đặt lên món (apply_on Transaction): ngưỡng so tổng tiền món sau CTKM theo món (ERPNext doc.total).
rows (test): danh sách {"title", "price_list"}.
"""
import frappe
from frappe.utils import nowdate

from seed import config
from seed.branches import branch_setup
from seed.common import SeedError, require

TITLE = "Khuyến mãi giảm trên hóa đơn mẫu (Pricing Rule Transaction)"
FIELDS = ("apply_on", "price_or_product_discount", "rate_or_discount", "discount_percentage", "min_amt", "apply_discount_on",
          "for_price_list", "disable")


def _want(ctx, price_list):
    r = config.TRANSACTION_RULE
    return {"apply_on": "Transaction", "price_or_product_discount": "Price", "rate_or_discount": "Discount Percentage",
            "discount_percentage": r["discount_percentage"], "min_amt": r["min_amt"], "apply_discount_on": r["apply_discount_on"],
            "for_price_list": price_list, "selling": 1, "buying": 0, "disable": 0, "company": ctx.company, "currency": ctx.currency}


def _rows(ctx):
    return [{"title": f"{config.TRANSACTION_RULE['title']} - {b['price_list']}", "price_list": b["price_list"]}
            for b in branch_setup(ctx).values()]


def load(ctx, rep, rows=None):
    for r in (_rows(ctx) if rows is None else rows):
        require(ctx, "Price List", r["price_list"], f"Pricing Rule '{r['title']}'")
        want = _want(ctx, r["price_list"])
        found = frappe.get_all("Pricing Rule", filters={"title": r["title"]}, pluck="name")
        if len(found) > 1:
            raise SeedError(f"Có {len(found)} Pricing Rule cùng title '{r['title']}': {found} -> xóa bớt tay")
        detail = (f"hóa đơn từ {want['min_amt']:,.0f} giảm {want['discount_percentage']:g}% trên {want['apply_discount_on']}, "
                  f"Price List {r['price_list']}")
        if not found:
            if ctx.apply:
                frappe.get_doc({"doctype": "Pricing Rule", "title": r["title"], "valid_from": nowdate(), **want}).insert()
            rep.add("created", r["title"], detail)
            continue
        doc = frappe.get_doc("Pricing Rule", found[0])
        diff = []
        for f in FIELDS:
            a, b = doc.get(f), want[f]
            same = (float(a or 0) == float(b or 0)) if f in ("discount_percentage", "min_amt", "disable") else (str(a or "") == str(b or ""))
            if not same:
                diff.append(f)
        if doc.get("valid_upto"):
            diff.append("valid_upto")
        if not diff:
            rep.add("skipped", f"{r['title']} ({doc.name})")
            continue
        if ctx.apply:
            doc.update(want)
            doc.valid_upto = None
            doc.save()
        rep.add("updated", f"{r['title']} ({doc.name})", ", ".join(diff))
