"""Hủy đơn Draft — MỘT nơi cho mọi đường hủy và mốc thời gian (2026-11-23).

Dùng bởi: pos_api.cancel_draft_order (hủy tay ở Orders / nút "Hủy đơn" trên Desk), kitchen_status.shift_open_orders
(chặn đóng ca khi còn Draft), customer_order_api (hạn QR), job `auto_cancel_stale_drafts` (hooks.scheduler_events).

Quy tắc (chủ dự án chốt 2026-11-20, đổi cách hủy 2026-11-23):
- Hủy = đơn CHUYỂN Cancelled (docstatus 2, status "Cancelled"), KHÔNG xóa; lý do lưu ở `POS Invoice.custom_cancel_reason`
  với tiền tố nguồn ("Thủ công: …", "Tự động (QR hết hạn): …", "Tự động (quá 2 giờ): …") + Comment trên đơn.
- Draft QR: khách trả trong QR_PAY_WINDOW_MINUTES; webhook còn khớp thêm QR_CLEANUP_GRACE_MINUTES; sau đó job tự hủy.
  QR còn trong hạn chặn đóng ca, quá hạn thì không.
- Draft kênh khác QR: chặn đóng ca khi còn tồn; job tự hủy sau POS_DRAFT_AUTO_CANCEL_MINUTES.
- Frappe không cho save() đổi docstatus 0 -> 2 nên ghi bằng frappe.db.set_value (cả bảng con). Hook on_cancel không chạy:
  Draft chưa có GL / tồn kho / điểm, thẻ bàn chưa đổi trạng thái (chỉ on_submit đổi) — "đang giữ" chỉ tính docstatus 0/1.
"""

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, get_datetime, now_datetime

# --- Mốc thời gian: chỉ khai ở đây ---------------------------------------------------------------
QR_PAY_WINDOW_MINUTES = 15  # khách QR thấy / sinh QR thanh toán trong khoảng này
QR_CLEANUP_GRACE_MINUTES = 5  # đệm cho webhook chuyển khoản trễ trước khi job hủy đơn QR
POS_DRAFT_AUTO_CANCEL_MINUTES = 120  # Draft kênh khác QR tự hủy sau khoảng này

CHANNEL_QR = "QR"
# Trùng sepay.REVIEW_LOG_MARKER (không import sepay ở đây: tránh vòng import). Chuỗi có trong sepay_payment_log khi tiền về cần xử lý.
REVIEW_LOG_MARKER = '"review": '

SOURCE_MANUAL = "Thủ công"
SOURCE_AUTO_QR = "Tự động (QR hết hạn)"


def source_auto_pos():
	"""Nguồn tự hủy Draft kênh khác QR, theo POS_DRAFT_AUTO_CANCEL_MINUTES ("Tự động (quá 2 giờ)")."""
	m = POS_DRAFT_AUTO_CANCEL_MINUTES
	return _("Tự động (quá {0} giờ)").format(m // 60) if m % 60 == 0 else _("Tự động (quá {0} phút)").format(m)


REASON_OTHER = "Khác"
REASON_WRONG_ORDER = "Nhập sai đơn"
# Một danh sách cho hủy nháp và hủy đơn đã thanh toán còn "Chưa làm" (rút gọn 2026-12-25); "Khác" bắt buộc ghi chú.
# Giao diện: Orders.tsx, pos_invoice.js. Đơn "Đã làm" có danh sách riêng: order_waste.PREPARED_REASONS.
MANUAL_REASONS = (REASON_WRONG_ORDER, "Khách đổi ý", REASON_OTHER)
REASON_LEGACY = "Không ghi lý do (giao diện cũ)"

# Field Select "Lý do hủy" (ô lọc ở danh sách POS Invoice), dùng chung cho MỌI đường hủy tay (2026-12-25, docs/rules/cancel_prepared.md §6).
# Options của field = hợp của MANUAL_REASONS và order_waste.PREPARED_REASONS. Hủy tự động để trống.
CANCEL_CHOICE_FIELD = "custom_prepared_cancel_reason"
CANCEL_CHOICE_FLAG = "mypos_cancel_choice"
REASON_QR_EXPIRED = "QR hết hạn không thanh toán"


def clean_text(value, max_len=500):
	"""M7 (2026-12-10): bỏ thẻ HTML / script, gộp khoảng trắng, cắt độ dài — cho lý do / ghi chú do người dùng nhập trước khi lưu
	(lý do hủy, kết thúc đơn, trả hàng). Giao diện React tự escape; Desk / Comment không còn thẻ HTML."""
	import re

	from frappe.utils import strip_html

	text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1\s*>", " ", str(value or ""))
	text = strip_html(text).replace("<", "‹").replace(">", "›")
	return re.sub(r"\s+", " ", text).strip()[:max_len]
SOURCE_MANUAL_PAID = "Thủ công (đã thanh toán)"

# Hủy đơn đã thanh toán (docstatus 1 -> 2) chỉ qua pos_api.cancel_paid_order: hàm đó đặt doc.flags[CANCEL_REASON_FLAG] = lý do
# (flags chỉ code server đặt được). Desk "Cancel" / REST / API khác -> before_cancel chặn (guard_paid_cancel).
CANCEL_REASON_FLAG = "mypos_cancel_reason"
PAID_CANCEL_GUARD_MSG = _(
	"Hủy đơn đã thanh toán chỉ làm bằng nút \"Hủy đơn đã thanh toán\" của MYPOS (bắt buộc lý do; quản lý: bếp còn \"Chưa làm\", "
	"đơn của ca đang mở); đơn \"Đã làm\" dùng \"Hủy đơn\" ở màn Đơn hàng. Các trường hợp khác dùng \"Trả đơn\"."
)


def validate_manual_reason(reason, note=None):
	"""Lý do hủy tay: thuộc MANUAL_REASONS; "Khác" bắt buộc ghi chú. Trả lý do đã chuẩn hóa."""
	reason = str(reason or "").strip()
	if reason not in MANUAL_REASONS:
		frappe.throw(_("Chọn lý do hủy đơn: {0}.").format(", ".join(MANUAL_REASONS)))
	if reason == REASON_OTHER and not (note or "").strip():
		frappe.throw(_("Lý do \"Khác\": nhập ghi chú."))
	return reason


def guard_paid_cancel(doc):
	"""before_cancel của POS Invoice (đơn bán đã submit): chỉ cho khi có lý do do cancel_paid_order đặt; ghi lý do lên đơn.

	Chứng từ trả (is_return) không qua đây (giữ quyền Cancel chuẩn, xử lý ở pos_invoice_hooks.on_cancel)."""
	if cint(doc.get("is_return")):
		return
	text = (doc.flags.get(CANCEL_REASON_FLAG) or "").strip()
	if not text:
		frappe.throw(PAID_CANCEL_GUARD_MSG, frappe.PermissionError)
	doc.custom_cancel_reason = text
	from .order_waste import apply_cancel_values

	apply_cancel_values(doc)  # hủy đơn "Đã làm" (2026-12-25): lý do / người / giờ / cờ
	if doc.flags.get(CANCEL_CHOICE_FLAG):  # hủy đơn đã thanh toán còn "Chưa làm" (cancel_paid_order)
		doc.set(CANCEL_CHOICE_FIELD, doc.flags.get(CANCEL_CHOICE_FLAG))


def log_paid_cancel(doc):
	"""on_cancel: Comment ai hủy, lúc nào, lý do, trạng thái pha chế lúc hủy."""
	text = (doc.flags.get(CANCEL_REASON_FLAG) or "").strip()
	if cint(doc.get("is_return")) or not text:
		return
	doc.add_comment(
		"Info",
		_("Hủy đơn đã thanh toán: {0}. Trạng thái pha chế lúc hủy: {1}. Bởi {2} lúc {3}.").format(
			text, doc.get("custom_kitchen_status") or _("(trống)"), frappe.session.user, now_datetime()
		),
	)

CLOSING_LIST_LIMIT = 10  # số mã đơn liệt kê trong thông báo chặn đóng ca


def reason_pos_stale():
	"""Lý do tự hủy Draft kênh khác QR ("Tự hủy quá 2 giờ")."""
	m = POS_DRAFT_AUTO_CANCEL_MINUTES
	return _("Tự hủy quá {0} giờ").format(m // 60) if m % 60 == 0 else _("Tự hủy quá {0} phút").format(m)


def cancel_text(source, reason, note=None):
	"""Chuỗi lưu vào custom_cancel_reason: "<nguồn>: <lý do>[ — <ghi chú>]"."""
	note = clean_text(note)
	return f"{source}: {clean_text(reason, 200)}" + (f" — {note}" if note else "")


# --- Hủy ------------------------------------------------------------------------------------------


def cancel_draft(invoice_name, reason, source, note=None):
	"""Chuyển đơn Draft sang Cancelled + lưu lý do + Comment. Chạy trong giao dịch của người gọi (không commit).

	Khóa dòng (FOR UPDATE) rồi kiểm lại docstatus: webhook / thu ngân có thể vừa thanh toán. set_value đổi `modified`
	nên save/submit song song trên bản cũ bị Frappe từ chối (TimestampMismatchError).
	Trả {invoice_name, buzzer, cancel_reason}.
	"""
	row = frappe.db.sql(
		"SELECT `name`, `docstatus`, `is_return`, `buzzer`, `owner`, `pos_profile` FROM `tabPOS Invoice` WHERE `name` = %s FOR UPDATE",
		(invoice_name,),
		as_dict=True,
	)
	if not row:
		frappe.throw(_("Không tìm thấy đơn {0}.").format(invoice_name), frappe.DoesNotExistError)
	row = row[0]
	if cint(row.docstatus) != 0:
		frappe.throw(_("Đơn {0} đã thanh toán hoặc đã hủy, không hủy được.").format(invoice_name))
	if cint(row.is_return):
		frappe.throw(_("Đơn {0} là đơn trả hàng, không hủy theo cách này.").format(invoice_name))

	from .pos_invoice_hooks import PAYMENT_CANCELLED

	text = cancel_text(source, reason, note)
	# payment_status "Hủy" ghi ở đây vì đường này không chạy hook on_cancel (pos_invoice_hooks.py).
	frappe.db.set_value(
		"POS Invoice",
		invoice_name,
		{
			"docstatus": 2,
			"status": "Cancelled",
			"custom_cancel_reason": text,
			"payment_status": PAYMENT_CANCELLED,
			# "Không ghi lý do (giao diện cũ)" không phải lựa chọn của field -> trống
			CANCEL_CHOICE_FIELD: reason if source == SOURCE_MANUAL and reason in MANUAL_REASONS else None,
		},
		update_modified=True,
	)
	# Bảng con theo đơn (như hủy thật): truy vấn lọc docstatus dòng con (vd. tồn giữ chỗ POS) không tính nhầm.
	for df in frappe.get_meta("POS Invoice").get_table_fields():
		frappe.db.sql(
			f"UPDATE `tab{df.options}` SET `docstatus` = 2 WHERE `parent` = %s AND `parenttype` = 'POS Invoice'",
			(invoice_name,),
		)
	frappe.get_doc(
		{
			"doctype": "Comment",
			"comment_type": "Info",
			"reference_doctype": "POS Invoice",
			"reference_name": invoice_name,
			"content": _("Hủy đơn: {0}. Bởi {1}.").format(text, frappe.session.user),
		}
	).insert(ignore_permissions=True)
	# Màn khách đang hiện đơn này -> về màn chờ (sau commit, lỗi không chặn hủy).
	from mypos.mypos.api.customer_display_api import touch_cancelled

	touch_cancelled(invoice_name, row.owner)
	# set_value không chạy hook on_change -> tự tăng phiên bản thay đổi (sau commit; change_feed.py).
	from .change_feed import bump

	bump(row.pos_profile)
	return {"invoice_name": invoice_name, "buzzer": row.buzzer, "cancel_reason": text}


# --- Đóng ca --------------------------------------------------------------------------------------


def closing_blockers(pos_profile):
	"""Mã đơn Draft (không phải trả hàng) làm chặn đóng ca: kênh khác QR -> mọi đơn; QR -> còn trong hạn thanh toán."""
	if not pos_profile:
		return []
	since_qr = add_to_date(now_datetime(), minutes=-QR_PAY_WINDOW_MINUTES)
	rows = frappe.get_all(
		"POS Invoice",
		filters={"pos_profile": pos_profile, "docstatus": 0, "is_return": 0},
		fields=["name", "order_channel", "creation"],
		order_by="creation asc",
		limit=1000,
	)
	return [r.name for r in rows if r.order_channel != CHANNEL_QR or get_datetime(r.creation) >= since_qr]


def closing_warnings(pos_profile):
	"""Đơn Draft cần lưu ý khi đóng ca — CẢNH BÁO, không chặn (2026-12-10; rút gọn 2026-12-15, docs/rules/sepay.md §3d):
	đơn QR đã quá hạn thanh toán nhưng webhook còn nhận (chưa bị job hủy) + đơn nháp "Cần xử lý" (đã nhận chuyển khoản, không tự xác nhận).
	-> {"qr_waiting": [mã], "money_review": [mã], "blocked_qr": [mã]}."""
	if not pos_profile:
		return {"qr_waiting": [], "money_review": [], "blocked_qr": []}
	blocked = set(closing_blockers(pos_profile))
	rows = frappe.get_all(
		"POS Invoice",
		filters={"pos_profile": pos_profile, "docstatus": 0, "is_return": 0},
		fields=["name", "order_channel", "sepay_payment_log"],
		order_by="creation asc",
		limit=1000,
	)
	review = [r.name for r in rows if REVIEW_LOG_MARKER in (r.sepay_payment_log or "")]
	waiting = [r.name for r in rows if r.order_channel == CHANNEL_QR and r.name not in review]
	return {"qr_waiting": waiting, "money_review": review, "blocked_qr": [n for n in waiting if n in blocked]}


def closing_warning_message(warn):
	"""Hộp cảnh báo đóng ca: danh sách đơn ngay trong hộp (tối đa CLOSING_LIST_LIMIT mỗi nhóm). Chuỗi hiển thị trên Desk (msgprint)."""
	from frappe.utils import escape_html

	def block(title, names):
		more = len(names) - CLOSING_LIST_LIMIT
		items = "".join(f"<li>{escape_html(x)}</li>" for x in names[:CLOSING_LIST_LIMIT])
		tail = _("<li>… và {0} đơn khác</li>").format(more) if more > 0 else ""
		return f"<b>{escape_html(title)}</b><ul>{items}{tail}</ul>"

	parts = []
	waiting = [n for n in warn.get("qr_waiting") or [] if n not in (warn.get("blocked_qr") or [])]
	if waiting:
		parts.append(block(_("Đơn QR đang chờ chuyển khoản (đã quá hạn, chưa hủy) — tiền về sau khi đóng ca sẽ được giữ nháp, gắn cờ \"Cần xử lý\":"),
			waiting))
	if warn.get("money_review"):
		parts.append(block(_("Đơn nháp \"Cần xử lý\" (đã nhận chuyển khoản nhưng không tự xác nhận) — xử lý tay ngoài hệ thống:"),
			warn["money_review"]))
	return "".join(parts)


def closing_block_message(names):
	shown = ", ".join(names[:CLOSING_LIST_LIMIT])
	more = len(names) - CLOSING_LIST_LIMIT
	extra = _(" và {0} đơn khác").format(more) if more > 0 else ""
	return _("Còn {0} đơn chưa thanh toán: {1}{2}. Thu tiền hoặc hủy ở màn Đơn hàng trước khi đóng ca.").format(
		len(names), shown, extra
	)


# --- Job tự hủy -----------------------------------------------------------------------------------


def _stale_drafts(qr, older_than_minutes):
	cutoff = add_to_date(now_datetime(), minutes=-cint(older_than_minutes))
	channel_cond = "IFNULL(`order_channel`, '') = %(qr)s" if qr else "IFNULL(`order_channel`, '') != %(qr)s"
	# Đơn đã có tiền chuyển khoản về nhưng chưa tự xác nhận (ca đã đóng / số tiền lệch, sepay.REVIEW_LOG_MARKER, 2026-12-10):
	# KHÔNG tự hủy — quản lý xử lý tay.
	return frappe.db.sql(
		f"""
		SELECT `name` FROM `tabPOS Invoice`
		WHERE `docstatus` = 0 AND IFNULL(`is_return`, 0) = 0 AND {channel_cond}
		  AND `creation` < %(cutoff)s AND IFNULL(`payment_status`, '') != 'Đã thanh toán'
		  AND IFNULL(`sepay_payment_log`, '') NOT LIKE %(review)s
		ORDER BY `creation` ASC
		LIMIT 500
		""",
		{"qr": CHANNEL_QR, "cutoff": cutoff, "review": f"%{REVIEW_LOG_MARKER}%"},
		pluck=True,
	)


def _cancel_batch(names, reason, source):
	done = 0
	for name in names:
		try:
			# Đọc lại ngay trước khi hủy (webhook / thu ngân có thể vừa thanh toán); cancel_draft kiểm lại dưới khóa dòng.
			if frappe.db.get_value("POS Invoice", name, "docstatus") != 0:
				continue
			cancel_draft(name, reason, source)
			frappe.db.commit()
			done += 1
		except Exception:
			frappe.db.rollback()
			frappe.log_error(title="MYPOS: lỗi tự hủy đơn Draft", message=f"{name}\n{frappe.get_traceback()}")
	return done


def auto_cancel_qr_drafts(older_than_minutes=None):
	"""Hủy đơn QR Draft quá QR_PAY_WINDOW_MINUTES + QR_CLEANUP_GRACE_MINUTES. Idempotent."""
	minutes = QR_PAY_WINDOW_MINUTES + QR_CLEANUP_GRACE_MINUTES if older_than_minutes is None else older_than_minutes
	return _cancel_batch(_stale_drafts(True, minutes), REASON_QR_EXPIRED, SOURCE_AUTO_QR)


def auto_cancel_pos_drafts(older_than_minutes=None):
	"""Hủy đơn Draft kênh khác QR quá POS_DRAFT_AUTO_CANCEL_MINUTES. Idempotent."""
	minutes = POS_DRAFT_AUTO_CANCEL_MINUTES if older_than_minutes is None else older_than_minutes
	return _cancel_batch(_stale_drafts(False, minutes), reason_pos_stale(), source_auto_pos())


def auto_cancel_stale_drafts():
	"""Job (cron 5 phút, hooks.scheduler_events). Không đụng đơn đã submit, đơn trả hàng."""
	return {"qr": auto_cancel_qr_drafts(), "pos": auto_cancel_pos_drafts()}
