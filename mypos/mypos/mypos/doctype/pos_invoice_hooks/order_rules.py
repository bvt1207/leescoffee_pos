"""Quy tắc vòng đời đơn theo vai trò — MỘT nơi (2026-12-07, docs/rules/roles.md §2f).

Dùng bởi pos_api (hủy nháp, hủy đơn đã thanh toán, kết thúc đơn dở, phạm vi chi nhánh, cờ cho giao diện), return_api (ai được trả).
Mỗi hàm `*_block` trả lý do tiếng Việt khi KHÔNG được làm, None khi được — server throw lý do đó, get_order_detail trả cho giao diện
ẩn / khóa nút (giao diện chỉ là lớp phụ).

`roles` = pos_api._pos_roles(): {manager, cashier, kitchen}; "manager" gồm POS MANAGER, System Manager, Administrator.
Quyết định chủ dự án (2026-12-07):
- Hủy nháp: người tạo đơn hoặc thu ngân của ca đang mở; nháp của ca cũ chỉ quản lý.
- Hủy đơn đã thanh toán: chỉ POS MANAGER, bếp còn "Chưa làm", đơn thuộc ca đang mở, bắt buộc lý do. Administrator / System Manager bỏ qua
  điều kiện bếp + ca (vẫn bắt buộc lý do, ghi log). Accounts Manager không phải ngoại lệ. Còn lại dùng trả hàng.
- Hủy đơn "Đã làm" (2026-12-25): luồng riêng order_waste.py — thu ngân của ca + quản lý chi nhánh, nguyên liệu đã pha ghi hao hụt.
- Trả hàng: chỉ thu ngân của ca (chủ ca) và quản lý.
- Kết thúc đơn dở: thu ngân chỉ đơn thuộc ca đang mở của chính mình; quản lý toàn chi nhánh (kể cả ca cũ).
  "Đã làm" -> Đã hoàn thành / Khách không nhận / Không thực hiện được; "Chưa làm" -> chỉ Không thực hiện được.
"""

import frappe
from frappe import _
from frappe.utils import cint, get_datetime

from .kitchen_status import KS_COMPLETED, KS_PREPARED, KS_TODO, OUTCOME_FAILED, OUTCOME_NOT_PICKED, SOLD_STATUSES

ROLE_MANAGER = "POS MANAGER"
SUPERUSER_ROLE = "System Manager"

# Kết thúc đơn dở (resolve_open_order): trạng thái pha chế hiện tại -> kết quả được chọn. Không có "Chưa làm" -> "Đã hoàn thành".
RESOLVE_TRANSITIONS = {
	KS_PREPARED: (KS_COMPLETED, OUTCOME_NOT_PICKED, OUTCOME_FAILED),
	KS_TODO: (OUTCOME_FAILED,),
}


def is_superuser(user=None):
	"""Administrator hoặc System Manager (ngoại lệ có ghi log)."""
	user = user or frappe.session.user
	return user == "Administrator" or SUPERUSER_ROLE in frappe.get_roles(user)


def is_pos_manager(user=None):
	user = user or frappe.session.user
	return ROLE_MANAGER in frappe.get_roles(user)


def user_label(user):
	name = frappe.db.get_value("User", user, "full_name") if user else None
	return f"{name} ({user})" if name and name != user else (user or "?")


def open_shift(pos_profile):
	"""Ca đang mở của POS Profile: {name, user, period_start_date} hoặc None."""
	from .order_return import _open_shift

	return _open_shift(pos_profile) if pos_profile else None


def in_open_shift(invoice, shift, by_creation=False):
	"""Đơn thuộc ca đang mở: người tạo = chủ ca và thời điểm >= giờ mở ca (giờ ghi sổ; đơn nháp dùng giờ tạo)."""
	if not shift:
		return False
	at = get_datetime(invoice.creation) if by_creation else get_datetime(f"{invoice.posting_date} {invoice.posting_time}")
	return invoice.owner == shift.user and at >= get_datetime(shift.period_start_date)


# --- Phạm vi chi nhánh ----------------------------------------------------------------------------


def scope_block(invoice, roles):
	"""Đơn ngoài POS Profile (chi nhánh) của người gọi -> lý do. Administrator / System Manager: mọi chi nhánh."""
	if is_superuser():
		return None
	from ..branch_config.branch_config import resolve_pos_profile_name

	if invoice.pos_profile != resolve_pos_profile_name(require_membership=not roles["manager"]):
		return _("Không tìm thấy đơn {0} trong chi nhánh của bạn.").format(invoice.name)
	return None


def require_scope(invoice, roles):
	block = scope_block(invoice, roles)
	if block:
		frappe.throw(block, frappe.DoesNotExistError)


# --- Hủy ------------------------------------------------------------------------------------------


def draft_cancel_block(invoice, roles):
	"""Hủy đơn nháp: quản lý luôn được; thu ngân chỉ nháp của ca đang mở, khi là người tạo hoặc chủ ca."""
	if roles["manager"]:
		return None
	shift = open_shift(invoice.pos_profile)
	if not in_open_shift(invoice, shift, by_creation=True):
		return _("Đơn nháp {0} không thuộc ca đang mở: chỉ quản lý (POS MANAGER) được hủy.").format(invoice.name)
	if frappe.session.user not in (invoice.owner, shift.user):
		return _("Chỉ người tạo đơn hoặc thu ngân của ca đang mở ({0}) được hủy đơn nháp {1}.").format(
			user_label(shift.user), invoice.name
		)
	return None


def paid_cancel_block(invoice):
	"""Hủy đơn đã thanh toán (docstatus 1 -> 2)."""
	superuser = is_superuser()
	if not (superuser or is_pos_manager()):
		return _("Chỉ quản lý (POS MANAGER) được hủy đơn đã thanh toán. Thu ngân dùng \"Trả đơn\".")
	if invoice.docstatus != 1 or cint(invoice.get("is_return")):
		return _("Đơn {0} không phải đơn bán đã thanh toán.").format(invoice.name)
	if invoice.get("consolidated_invoice") or invoice.status == "Consolidated":
		return _("Đơn {0} đã gộp khi đóng ca: không hủy được trong MYPOS (xử lý kế toán).").format(invoice.name)
	if invoice.status not in SOLD_STATUSES:
		return _("Đơn {0} ở trạng thái {1}, không hủy được.").format(invoice.name, invoice.status)
	from .order_return import returns_of

	if returns_of(invoice.name):
		return _("Đơn {0} đã có chứng từ trả: không hủy được, dùng \"Trả đơn\" cho phần còn lại.").format(invoice.name)
	kitchen = invoice.get("custom_kitchen_status") or KS_TODO
	# 2026-12-25: đơn "Đã làm" chỉ hủy qua recreate_prepared_order / cancel_prepared_order (ghi hao hụt nguyên liệu), kể cả quản trị.
	if kitchen == KS_PREPARED:
		return _("Đơn {0} đang \"{1}\", không còn \"Chưa làm\": tải lại đơn rồi dùng \"Hủy đơn\" (ghi hao hụt).").format(invoice.name, kitchen)
	if superuser:
		return None
	if kitchen != KS_TODO:
		return _("Đơn {0} đang \"{1}\": chỉ hủy được khi bếp còn \"Chưa làm\". Dùng \"Trả đơn\".").format(invoice.name, kitchen)
	if not in_open_shift(invoice, open_shift(invoice.pos_profile)):
		return _("Đơn {0} không thuộc ca đang mở: không hủy được.").format(invoice.name)
	return None


# --- Trả hàng -------------------------------------------------------------------------------------


def return_actor_block(invoice, roles):
	"""Trả hàng: chỉ chủ ca của đơn (ca đang mở) và quản lý. Điều kiện đơn (ca, bếp, tiền mặt) ở order_return.analyze."""
	if roles["manager"]:
		return None
	shift = open_shift(invoice.pos_profile)
	if not shift or shift.user != frappe.session.user:
		owner = user_label(shift.user) if shift else _("thu ngân của ca")
		return _("Chỉ {0} (chủ ca) hoặc quản lý được trả đơn {1}.").format(owner, invoice.name)
	return None


# --- Kết thúc đơn dở ------------------------------------------------------------------------------


def resolve_outcomes(invoice):
	"""Kết quả được chọn cho đơn (theo trạng thái pha chế hiện tại)."""
	return list(RESOLVE_TRANSITIONS.get(invoice.get("custom_kitchen_status") or KS_TODO, ()))


def resolve_transition_block(invoice, outcome=None):
	"""Bước chuyển không hợp lệ (theo trạng thái pha chế hiện tại) -> lý do."""
	current = invoice.get("custom_kitchen_status") or KS_TODO
	allowed = RESOLVE_TRANSITIONS.get(current, ())
	if not allowed:
		return _("Đơn {0} đã kết thúc ({1}).").format(invoice.name, current)
	if outcome and outcome not in allowed:
		return _("Không chuyển được đơn {0} từ \"{1}\" sang \"{2}\". Được chọn: {3}.").format(
			invoice.name, current, outcome, ", ".join(allowed)
		)
	return None


def resolve_actor_block(invoice, roles):
	"""Thu ngân chỉ xử lý đơn thuộc ca đang mở của chính mình; quản lý toàn chi nhánh (kể cả ca cũ)."""
	if roles["manager"]:
		return None
	shift = open_shift(invoice.pos_profile)
	if not shift or shift.user != frappe.session.user or not in_open_shift(invoice, shift):
		return _("Thu ngân chỉ xử lý đơn thuộc ca đang mở của chính mình. Đơn {0}: nhờ quản lý (POS MANAGER).").format(invoice.name)
	return None
