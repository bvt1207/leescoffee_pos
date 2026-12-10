"""Tổng hợp thu bù / hoàn tiền (làm tay ngoài hệ thống) theo ca — 2026-12-10, docs/rules/sepay.md §3f.

Nguồn dữ liệu: bản ghi trong POS Invoice.sepay_payment_log (sepay.record_adjustment / record_resolution), đọc an toàn
(sepay.payment_review_of / adjustments_of: JSON lỗi hoặc bản ghi sai cấu trúc -> bỏ qua + Error Log, không làm hỏng báo cáo).
Chỉ quét các đơn của POS Profile của ca có dấu vết tiền về cần xử lý và được sửa trong khung giờ ca (bản ghi mới làm đổi `modified`).

Quy tắc tiền mặt khi đóng ca (chủ dự án chốt 2026-12-10):
- Tiền mặt / chuyển khoản dự kiến của POS Closing Entry vẫn do ERPNext tính từ dòng thanh toán của hóa đơn trong ca (thu bù đã là
  dòng thanh toán thật -> tự đúng). Không bút toán mới, không đụng lõi ERPNext.
- Hoàn TIỀN MẶT tại quầy (ghi nhận, gắn ca đang mở lúc hoàn): tiền trong két ít hơn dự kiến đúng bằng số hoàn ->
  tiền mặt cần đếm = tiền mặt dự kiến − tổng hoàn tiền mặt của ca. Hoàn chuyển khoản: không ảnh hưởng tiền mặt.
- Dư nhận từ khách chưa hoàn ("Chờ hoàn"): liệt kê riêng, không tính vào doanh thu (dòng thanh toán chỉ = số cần thu).
"""

import frappe
from frappe.utils import flt, get_datetime, now_datetime

from .sepay import ADJ_REFUND, METHOD_CASH, adjustments_of, payment_review_of
from ..pos_invoice_hooks.order_cancel import REVIEW_LOG_MARKER

OUTSTANDING_LIMIT = 500


def _shift_window(opening):
	op = frappe.db.get_value("POS Opening Entry", opening, ["name", "pos_profile", "user", "period_start_date"], as_dict=True)
	if not op:
		return None
	end = frappe.db.get_value("POS Closing Entry", {"pos_opening_entry": opening, "docstatus": 1}, "period_end_date")
	op.start = get_datetime(op.period_start_date)
	op.end = get_datetime(end) if end else now_datetime()
	return op


def _candidates(pos_profile, since=None):
	filters = {"pos_profile": pos_profile, "sepay_payment_log": ["like", f"%{REVIEW_LOG_MARKER}%"], "is_return": 0}
	if since:
		filters["modified"] = [">=", since]
	return frappe.get_all("POS Invoice", filters=filters, fields=["name", "docstatus", "sepay_payment_log", "owner", "creation"],
		order_by="creation asc", limit=OUTSTANDING_LIMIT)


def shift_adjustments(opening):
	"""Một ca -> {cash_refunds, bank_refunds, cash_collects, bank_collects, items: [...], refund_due_in_shift, refund_due_list}.

	items: các bản ghi gắn ca (invoice, type, method, amount, by_name, at, reason, note). refund_due_list: đơn của chi nhánh còn "Chờ hoàn"
	có tiền dư phát sinh trong khung giờ ca (excess_in_shift)."""
	op = _shift_window(opening)
	if not op:
		return {}
	out = {"opening": opening, "pos_profile": op.pos_profile, "cash_refunds": 0.0, "bank_refunds": 0.0, "cash_collects": 0.0,
		"bank_collects": 0.0, "items": [], "refund_due_in_shift": 0.0, "refund_due_list": []}
	for inv in _candidates(op.pos_profile, op.start):
		for a in adjustments_of(inv.sepay_payment_log, inv.name):
			if a.pos_opening_entry != opening:
				continue
			key = ("cash_" if a.method == METHOD_CASH else "bank_") + ("refunds" if a.type == ADJ_REFUND else "collects")
			out[key] = flt(out[key] + a.amount, 2)
			out["items"].append({"invoice": inv.name, **a})
		rv = payment_review_of(inv.sepay_payment_log, inv.docstatus, inv.name)
		if rv and rv["refund_due"] > 0.01:
			in_shift = _excess_in_window(inv.sepay_payment_log, inv.name, op.start, op.end)
			if in_shift > 0.01:
				due = min(flt(rv["refund_due"]), in_shift)
				out["refund_due_in_shift"] = flt(out["refund_due_in_shift"] + due, 2)
				out["refund_due_list"].append({"invoice": inv.name, "label": rv["label"], "refund_due": due})
	out["cash_to_count_delta"] = -flt(out["cash_refunds"])
	out["cash_modes"] = frappe.get_all("Mode of Payment", filters={"type": "Cash"}, pluck="name")
	return out


def _excess_in_window(log_text, name, start, end):
	"""Tiền dư phát sinh trong [start, end]: phần dư lúc xác nhận / hoàn + hủy (mục resolution) và tiền "Thanh toán trùng"."""
	from .sepay import REVIEW_DUPLICATE, _parse_log

	total = 0.0
	for e in _parse_log(log_text, name):
		at = e.get("at") if e.get("resolution") else (e.get("received_at") if e.get("review") == REVIEW_DUPLICATE else None)
		if not at:
			continue
		try:
			when = get_datetime(at)
		except Exception:  # noqa: BLE001
			continue
		if start <= when <= end:
			total += flt(e.get("excess")) if e.get("resolution") else flt(e.get("transferAmount"))
	return flt(total, 2)


def outstanding(pos_profile):
	"""Đơn của POS Profile còn việc tiền chuyển khoản: {"pending": [(tên, nhãn, đã nhận, cần)], "refund_due": [(tên, nhãn, còn hoàn)]}.
	Dùng cho cảnh báo đóng ca (không chặn)."""
	pending, due = [], []
	for inv in _candidates(pos_profile):
		rv = payment_review_of(inv.sepay_payment_log, inv.docstatus, inv.name)
		if not rv:
			continue
		if rv["pending"]:
			pending.append((inv.name, rv["label"], rv["received"], rv["expected"]))
		elif rv["refund_due"] > 0.01:
			due.append((inv.name, rv["label"], rv["refund_due"]))
	return {"pending": pending, "refund_due": due}
