"""Trạng thái pha chế (POS Invoice.custom_kitchen_status) — MỘT nơi cho hằng, đơn dở của ca và kết thúc đơn.

Dùng bởi: pos_api (set_kitchen_status, resolve_open_order, giữ thẻ bàn), pos_invoice_hooks (nhả thẻ bàn),
pos_shift_hooks (chặn đóng ca), customer_order_api (stage của khách QR), sepay (báo tiền về sau khi hủy).
Quy tắc: docs/rules/pos_invoice_hooks.md.

Vòng đời (2026-11-20): (trống) -> Chưa làm -> Đã làm -> Đã hoàn thành; hoặc kết thúc có lý do:
"Khách không nhận", "Không thực hiện được" (thu ngân / quản lý xử lý từng đơn, lý do ở kitchen_outcome_reason).
Trạng thái kết thúc = không còn giữ thẻ bàn, không chặn đóng ca. 2026-11-23: bỏ cờ needs_review, "Đã đóng ca chưa xử lý",
hàng đợi "Cần xử lý".
"""

from contextlib import contextmanager

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

KS_TODO = "Chưa làm"
KS_PREPARED = "Đã làm"
KS_COMPLETED = "Đã hoàn thành"
OUTCOME_NOT_PICKED = "Khách không nhận"
OUTCOME_FAILED = "Không thực hiện được"
# Đơn đã trả toàn bộ qua luồng trả đơn (2026-12-05, mypos 0.5.0, docs/rules/returns.md) — trạng thái kết thúc.
KS_RETURNED = "Đã trả hàng"
# status của đơn bán đã thu tiền, chưa gộp: "Paid", hoặc "Credit Note Issued" khi đã có chứng từ trả (ERPNext set_status).
SOLD_STATUSES = ("Paid", "Credit Note Issued")

# Bước tiến của màn pha chế (set_kitchen_status đi từng bước theo danh sách này).
KITCHEN_FLOW = [KS_TODO, KS_PREPARED, KS_COMPLETED]
# Đơn đã thanh toán ở các trạng thái này chặn đóng ca ("đơn dở").
KITCHEN_BLOCK_STATUSES = [KS_TODO, KS_PREPARED]
# Trạng thái kết thúc: không giữ thẻ bàn, không chặn đóng ca.
KITCHEN_TERMINAL_STATUSES = [KS_COMPLETED, OUTCOME_NOT_PICKED, OUTCOME_FAILED, KS_RETURNED]
# Kết quả thu ngân / quản lý được chọn khi xử lý đơn dở (resolve_open_order).
RESOLVE_OUTCOMES = [KS_COMPLETED, OUTCOME_NOT_PICKED, OUTCOME_FAILED]
# Thứ tự options của Custom Field Select (phải khớp fixtures/custom_field.json).
KITCHEN_STATUS_OPTIONS = [KS_TODO, KS_PREPARED, KS_COMPLETED, OUTCOME_NOT_PICKED, OUTCOME_FAILED, KS_RETURNED]

MANAGER_ROLE = "POS MANAGER"
LIST_LIMIT = 10  # số mã đơn liệt kê mỗi nhóm trong thông báo chặn đóng ca


def is_terminal(status):
	return (status or "") in KITCHEN_TERMINAL_STATUSES


# --- Khóa sửa tay (2026-12-07, docs/rules/roles.md §2f) ---------------------------------------------
# Trạng thái pha chế + người / giờ / lý do chỉ đổi qua API MYPOS (set_kitchen_status, resolve_open_order — các hàm này lưu trong
# kitchen_context). Sửa tay trên Desk / REST (lưu đơn đã submit) -> chặn; Administrator / System Manager được sửa, mỗi lần ghi Comment.
# Đường ghi bằng db_set (on_submit, trả đơn, đơn đã gộp) không chạy hook nên không bị ảnh hưởng.
GUARDED_FIELDS = (
	"custom_kitchen_status",
	"kitchen_done_by",
	"kitchen_done_at",
	"kitchen_completed_by",
	"kitchen_completed_at",
	"kitchen_outcome_reason",
)
_DATETIME_FIELDS = ("kitchen_done_at", "kitchen_completed_at")
_CTX_ATTR = "mypos_kitchen_ctx"
MANUAL_EDIT_MSG = _(
	"Trạng thái pha chế chỉ đổi được trên màn Pha chế / Đơn hàng của MYPOS (theo quy tắc từng vai trò), "
	"không sửa tay trên Desk hoặc API khác."
)


@contextmanager
def kitchen_context():
	"""Cho phép lưu đơn đã submit có đổi GUARDED_FIELDS trong khối này (chỉ code server đặt được)."""
	prev = getattr(frappe.local, _CTX_ATTR, False)
	setattr(frappe.local, _CTX_ATTR, True)
	try:
		yield
	finally:
		setattr(frappe.local, _CTX_ATTR, prev)


def _norm(field, value):
	if field in _DATETIME_FIELDS:
		return get_datetime(value) if value else None
	return value or ""


def guard_manual_edit(doc):
	"""before_update_after_submit của POS Invoice: chặn sửa tay GUARDED_FIELDS; quản trị được sửa nhưng ghi Comment."""
	before = doc.get_doc_before_save()
	if not before:
		return
	changed = [f for f in GUARDED_FIELDS if doc.meta.has_field(f) and _norm(f, doc.get(f)) != _norm(f, before.get(f))]
	if not changed or getattr(frappe.local, _CTX_ATTR, False):
		return
	from .order_rules import is_superuser

	if not is_superuser():
		frappe.throw(MANUAL_EDIT_MSG, frappe.PermissionError)
	doc.add_comment(
		"Info",
		_("Sửa tay trạng thái pha chế (quản trị): {0} → {1} (trường: {2}). Bởi {3} lúc {4}.").format(
			before.get("custom_kitchen_status") or _("(trống)"),
			doc.get("custom_kitchen_status") or _("(trống)"),
			", ".join(changed),
			frappe.session.user,
			now_datetime(),
		),
	)


# --- Đơn dở của ca --------------------------------------------------------------------------------


def shift_open_orders(pos_profile, period_start=None):
	"""Đơn dở của ca: {drafts, unprepared, undelivered} (danh sách mã đơn).

	- drafts: order_cancel.closing_blockers (Draft kênh khác QR + Draft QR còn hạn thanh toán).
	- unprepared / undelivered: POS Invoice đã thanh toán của ca — cùng POS Profile, Timestamp(posting_date, posting_time)
	  >= period_start (như màn Orders), docstatus 1, status Paid, chưa gộp (consolidated_invoice rỗng), không phải trả hàng;
	  custom_kitchen_status "Chưa làm" (kể cả rỗng — dữ liệu cũ) / "Đã làm".
	"""
	from frappe.query_builder import DocType
	from frappe.query_builder import functions as fn

	from .order_cancel import closing_blockers

	result = {"drafts": closing_blockers(pos_profile), "unprepared": [], "undelivered": []}
	if not pos_profile:
		return result
	inv = DocType("POS Invoice")
	cond = (
		(inv.pos_profile == pos_profile)
		& (inv.docstatus == 1)
		& inv.status.isin(SOLD_STATUSES)
		& (fn.IfNull(inv.consolidated_invoice, "") == "")
		& (fn.IfNull(inv.is_return, 0) == 0)
		& fn.IfNull(inv.custom_kitchen_status, "").isin(["", *KITCHEN_BLOCK_STATUSES])
	)
	if period_start:
		cond &= fn.Timestamp(inv.posting_date, inv.posting_time) >= period_start
	rows = (
		frappe.qb.from_(inv)
		.select(inv.name, inv.custom_kitchen_status)
		.where(cond)
		.orderby(inv.creation)
		.run(as_dict=True)
	)
	for r in rows:
		key = "undelivered" if r.custom_kitchen_status == KS_PREPARED else "unprepared"
		result[key].append(r.name)
	return result


def has_open_orders(groups):
	return any(groups.get(k) for k in ("drafts", "unprepared", "undelivered"))


def _list(names):
	shown = ", ".join(names[:LIST_LIMIT])
	more = len(names) - LIST_LIMIT
	return shown + (_(" và {0} đơn khác").format(more) if more > 0 else "")


def open_orders_message(groups):
	"""Thông báo chặn đóng ca, mỗi nhóm tối đa LIST_LIMIT mã."""
	parts = []
	if groups.get("drafts"):
		parts.append(_("{0} đơn chưa thanh toán: {1}").format(len(groups["drafts"]), _list(groups["drafts"])))
	if groups.get("unprepared"):
		parts.append(_("{0} đơn đã thanh toán, chưa pha chế: {1}").format(len(groups["unprepared"]), _list(groups["unprepared"])))
	if groups.get("undelivered"):
		parts.append(_("{0} đơn đã làm, chưa giao: {1}").format(len(groups["undelivered"]), _list(groups["undelivered"])))
	return _(
		"Chưa đóng được ca. Còn {0}. Thu tiền / hủy đơn chưa thanh toán và giao hoặc kết thúc đơn dở (có lý do) trước khi đóng ca."
	).format("; ".join(parts))


# --- Kết thúc đơn ---------------------------------------------------------------------------------


def set_terminal(invoice, outcome, reason=None, note=None):
	"""Đặt trạng thái kết thúc cho đơn đã thanh toán (doc POS Invoice): người/giờ kết thúc, lý do, comment.

	save() -> hook on_update_after_submit nhả thẻ bàn (trạng thái kết thúc). Không commit (giao dịch của người gọi).
	"""
	if outcome not in KITCHEN_TERMINAL_STATUSES:
		frappe.throw(_("Trạng thái kết thúc không hợp lệ: {0}.").format(outcome))
	actor = frappe.session.user
	from .order_cancel import clean_text

	text = "; ".join(x for x in (clean_text(reason, 300), clean_text(note, 300)) if x)  # M7: bỏ thẻ HTML
	previous = invoice.custom_kitchen_status or KS_TODO
	invoice.custom_kitchen_status = outcome
	invoice.kitchen_completed_by = actor
	invoice.kitchen_completed_at = now_datetime()
	invoice.kitchen_outcome_reason = text or None
	with kitchen_context():
		invoice.save(ignore_permissions=True)
	invoice.add_comment(
		"Info",
		_("Kết thúc đơn: {0} → {1}{2}. Bởi {3}.").format(
			previous, outcome, (_(". Lý do: {0}").format(text) if text else ""), actor
		),
	)
	return invoice


# --- Thông báo cho quản lý của chi nhánh ----------------------------------------------------------


def profile_managers(pos_profile):
	"""User đang bật, có role POS MANAGER, thuộc Applicable for Users của POS Profile."""
	if not pos_profile:
		return []
	users = frappe.get_all(
		"POS Profile User",
		filters={"parent": pos_profile, "parenttype": "POS Profile", "parentfield": "applicable_for_users"},
		pluck="user",
	)
	out = []
	for user in dict.fromkeys(u for u in users if u):
		if frappe.db.get_value("User", user, "enabled") and MANAGER_ROLE in frappe.get_roles(user):
			out.append(user)
	return out


def all_managers():
	users = frappe.get_all("Has Role", filters={"role": MANAGER_ROLE, "parenttype": "User"}, pluck="parent")
	return [u for u in dict.fromkeys(users) if frappe.db.get_value("User", u, "enabled")]


def notify_users(users, subject, document_type=None, document_name=None):
	for user in users:
		frappe.get_doc(
			{
				"doctype": "Notification Log",
				"subject": subject,
				"for_user": user,
				"type": "Alert",
				"document_type": document_type,
				"document_name": document_name,
			}
		).insert(ignore_permissions=True)
	return list(users)


def notify_profile_managers(pos_profile, subject, document_type=None, document_name=None, fallback_all=False):
	"""Gửi Notification Log cho quản lý của chi nhánh (không gửi toàn bộ). fallback_all: không có ai -> mọi POS MANAGER."""
	users = profile_managers(pos_profile)
	if not users and fallback_all:
		users = all_managers()
	return notify_users(users, subject, document_type, document_name)
