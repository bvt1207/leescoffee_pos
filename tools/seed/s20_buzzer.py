"""Bước 20 (Giai đoạn 3): thẻ bàn MYPOS Buzzer — mỗi chi nhánh config.BUZZERS_PER_BRANCH thẻ "<mã chi nhánh><số>" (NH1..NH6).

buzzer_number là tên bản ghi, duy nhất toàn site (Q2-a). Thẻ đã có: chỉ kiểm Branch (khác -> lỗi, không tự đổi), không đổi
trạng thái (thẻ có thể đang giữ cho đơn).
rows (test): [{"branch": ..., "code": ...}] thay cho 3 chi nhánh thật.
"""
import frappe

from seed import config
from seed.branches import branch_setup
from seed.common import SeedError, require

TITLE = "Thẻ bàn (MYPOS Buzzer)"


def load(ctx, rep, rows=None):
    meta = frappe.get_meta("MYPOS Buzzer")
    if not meta.has_field("branch"):
        raise SeedError("MYPOS Buzzer không có field 'branch' (khác cấu trúc đã đọc) -> dừng")
    if rows is None:
        rows = [{"branch": b["branch"], "code": b["code"]} for b in branch_setup(ctx).values()]
    for r in rows:
        require(ctx, "Branch", r["branch"], "Thẻ bàn")
        for i in range(1, config.BUZZERS_PER_BRANCH + 1):
            number = f"{r['code']}{i}"
            cur = frappe.db.get_value("MYPOS Buzzer", number, "branch")
            if cur:
                if cur != r["branch"]:
                    raise SeedError(f"Thẻ {number} đã thuộc chi nhánh '{cur}', không phải '{r['branch']}'")
                rep.add("skipped", number)
                continue
            if ctx.apply:
                frappe.get_doc({"doctype": "MYPOS Buzzer", "buzzer_number": number, "branch": r["branch"],
                                "status": "Sẵn sàng"}).insert()
            rep.add("created", number, r["branch"])
