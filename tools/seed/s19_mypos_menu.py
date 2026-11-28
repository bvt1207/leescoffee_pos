"""Bước 19 (Giai đoạn 2): MYPOS Menu mỗi chi nhánh (theo Price List bán của chi nhánh), 10 món theo config.MENU_ITEMS.

Món có size = template (POS tự lấy biến thể S/M/L). Thứ tự dòng = thứ tự tab nhóm trên /pos. Menu đã có mà khác danh
sách / thứ tự / Price List -> cập nhật cho khớp.
Cờ "Gửi pha chế" (`send_to_kitchen`, mypos 0.3.0): config.MENU_NO_KITCHEN = 0, còn lại = 1; lệch -> sửa đúng dòng đó
(idempotent: chạy lại không đổi gì). Site chưa migrate mypos 0.3.0 (chưa có field) -> chỉ cảnh báo, không đặt cờ.
"""
import frappe

from seed import config
from seed.branches import branch_setup
from seed.common import SeedError, read_csv, require

TITLE = "MYPOS Menu"


def _check_items(rep):
    items = {r["item_code"]: r for r in read_csv("item.csv")}
    for code in config.MENU_ITEMS:
        it = items.get(code)
        if not it:
            raise SeedError(f"Món menu '{code}' không có trong clean/item.csv")
        if str(it["is_sales_item"]) != "1":
            raise SeedError(f"Món menu '{code}' có is_sales_item = 0")


def _want_flag(code):
    return 0 if code in config.MENU_NO_KITCHEN else 1


def load(ctx, rep, rows=None):
    _check_items(rep)
    want_items = list(config.MENU_ITEMS)
    has_flag = frappe.get_meta("MYPOS Menu Item").has_field("send_to_kitchen")
    if not has_flag:
        rep.warn("MYPOS Menu Item chưa có field send_to_kitchen (chưa migrate mypos 0.3.0): bỏ qua cờ Gửi pha chế")
    for k, b in branch_setup(ctx).items():
        name, pl = b["menu"], b["price_list"]
        require(ctx, "Price List", pl, f"Menu '{name}'")
        for code in want_items:
            require(ctx, "Item", code, f"Menu '{name}'")
        other = frappe.get_all("MYPOS Menu", filters={"price_list": pl, "name": ("!=", name)}, pluck="name")
        if other:
            rep.warn(f"Price List '{pl}' đã có menu khác {other}: /pos sẽ hiện món của tất cả menu cùng Price List")

        if not frappe.db.exists("MYPOS Menu", name):
            if ctx.apply:
                frappe.get_doc({"doctype": "MYPOS Menu", "menu_name": name, "price_list": pl,
                                "items": [_row(c, has_flag) for c in want_items]}).insert()
            ctx.plan("MYPOS Menu", name)
            rep.add("created", name, f"Price List {pl}, {len(want_items)} món: {', '.join(want_items)}")
            continue
        doc = frappe.get_doc("MYPOS Menu", name)
        have = [r.item_code for r in doc.items]
        dups = sorted({c for c in have if have.count(c) > 1})
        if dups:
            raise SeedError(f"Menu '{name}' có món trùng {dups} -> sửa tay trên Desk rồi chạy lại (không tự xóa dòng)")
        diff = []
        if doc.price_list != pl:
            diff.append(f"price_list {doc.price_list} -> {pl}")
        if have != want_items:
            diff.append(f"món {have} -> {want_items}")
        flag_fix = []
        if has_flag and have == want_items:
            flag_fix = [r for r in doc.items if (0 if r.send_to_kitchen == 0 else 1) != _want_flag(r.item_code)]
            for r in flag_fix:
                diff.append(f"Gửi pha chế {r.item_code} -> {_want_flag(r.item_code)}")
        if not diff:
            rep.add("skipped", name)
            continue
        if ctx.apply:
            doc.price_list = pl
            if have != want_items:
                doc.set("items", [])
                for c in want_items:
                    doc.append("items", _row(c, has_flag))
            for r in flag_fix:
                r.send_to_kitchen = _want_flag(r.item_code)
            doc.save()
        rep.add("updated", name, "; ".join(diff))


def _row(code, has_flag):
    row = {"item_code": code}
    if has_flag:
        row["send_to_kitchen"] = _want_flag(code)
    return row
