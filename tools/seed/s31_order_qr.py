"""Bước 31 (Giai đoạn 4, UAT): mã QR đặt món (MYPOS Order QR) cho các chi nhánh config.ORDER_QR_BRANCH_KEYS.
Chi nhánh đã có mã đang bật -> bỏ qua (không tạo thêm). Token / order_url do DocType tự sinh.
"""
import frappe

from seed import config
from seed.branches import branch_setup
from seed.common import require

TITLE = "Mã QR đặt món (MYPOS Order QR)"


def load(ctx, rep):
    setup = branch_setup(ctx)
    for key in config.ORDER_QR_BRANCH_KEYS:
        branch = setup[key]["branch"]
        require(ctx, "Branch", branch, "MYPOS Order QR")
        have = frappe.get_all("MYPOS Order QR", filters={"branch": branch, "enabled": 1}, fields=["name", "order_url"])
        if have:
            rep.add("skipped", branch, f"{have[0].name} {have[0].order_url or ''}")
            continue
        url = ""
        if ctx.apply:
            doc = frappe.get_doc({"doctype": "MYPOS Order QR", "branch": branch, "enabled": 1,
                                  "note": "SEED UAT: mã QR đặt món dùng cho kịch bản kiểm thử"}).insert()
            url = doc.order_url or ""
        rep.add("created", branch, url)
