"""Hủy đơn "Đã làm" (đã pha chế) kèm lý do — MỘT nơi cho quy tắc, phiếu hao hụt, tiền chuyển sang đơn thay (2026-12-25).

Quy tắc: docs/rules/cancel_prepared.md. API: pos_api.get_cancel_options / get_recreate_data / recreate_prepared_order (hủy + tạo lại là
MỘT giao dịch) / cancel_prepared_order (chỉ quản lý: hủy không tạo lại).

- CHỈ đơn đang "Đã làm" (đọc lại dưới khóa dòng). "Chưa làm" và "Đã hoàn thành" không đi qua đây.
- Hủy CẢ ĐƠN bằng Cancel chuẩn của POS Invoice: đơn chưa gộp chưa ghi sổ kho / sổ cái, nên Cancel trả lại tồn khả dụng, tiền dự kiến của
  ca, điểm, thẻ bàn. Phần KHÔNG hoàn kho được trừ sổ kho ngay bằng MỘT Stock Entry "Material Issue" trong cùng giao dịch
  -> nguyên liệu giảm đúng một lần (đơn đã hủy không được gom khi đóng ca).
- Từng dòng: món pha chế luôn không hoàn (khóa ở server); món không pha chế mặc định hoàn, người hủy đổi được sang "Không hoàn".
- Nguyên liệu lấy theo `packed_items` ĐÃ LƯU trên đơn, không tính lại theo Product Bundle hiện tại.
- Tài khoản chi phí: Branch.waste_expense_account (không có giá trị mặc định trong code). Cost Center: POS Profile.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, now_datetime

from .kitchen_status import KS_PREPARED, SOLD_STATUSES

# Lý do hủy đơn đã làm (khớp options của custom_prepared_cancel_reason, CancelPreparedModal.tsx, pos_invoice.js). "Khác" bắt buộc ghi chú.
REASON_OTHER = "Khác"
PREPARED_REASONS = ("Pha nhầm", "Khách đổi ý", "Khách không nhận", REASON_OTHER)
SOURCE_PREPARED = "Thủ công (đã làm)"

# Giá trị ghi lên đơn khi hủy: cancel_prepared đặt doc.flags[CANCEL_VALUES_FLAG], before_cancel chép lên đơn.
CANCEL_VALUES_FLAG = "mypos_cancel_values"
RECREATED_FLAG = "mypos_recreated_from"
CANCEL_FIELDS = (
	"custom_prepared_cancel",
	"custom_prepared_cancel_reason",
	"custom_cancel_note",
	"custom_cancelled_by",
	"custom_cancelled_at",
	"custom_waste_entry",
)
RECREATED_FIELD = "custom_recreated_from"
WASTE_ACCOUNT_FIELD = "waste_expense_account"

KIND_PREPARED = "prepared"  # đã pha: không hoàn kho, khóa
KIND_COUNTER = "counter"  # không pha chế: chọn Hoàn kho / Không hoàn

RELOAD_HINT = _("Tải lại đơn rồi thao tác lại.")


# --- Ai được hủy ----------------------------------------------------------------------------------


def cancel_block(invoice, roles):
	"""Lý do KHÔNG hủy được đơn "Đã làm" theo luồng này; None = được. Quy tắc ca / gộp / chứng từ trả giữ như hủy đơn đã thanh toán."""
	from .order_return import returns_of
	from .order_rules import in_open_shift, is_superuser, open_shift, user_label

	if not (roles["manager"] or roles["cashier"]):
		return _("Chỉ thu ngân của ca hoặc quản lý được hủy đơn đã làm.")
	if cint(invoice.docstatus) == 2:
		new = replacement_of(invoice.name)
		if new:
			return _("Đơn {0} đã được hủy và tạo lại thành đơn {1}.").format(invoice.name, new.name)
		return _("Đơn {0} đã được hủy trước đó.").format(invoice.name)
	if cint(invoice.docstatus) != 1 or cint(invoice.get("is_return")):
		return _("Đơn {0} không phải đơn bán đã thanh toán.").format(invoice.name)
	if invoice.get("consolidated_invoice") or invoice.status == "Consolidated":
		return _("Đơn {0} đã gộp khi đóng ca: không hủy được trong MYPOS (xử lý kế toán).").format(invoice.name)
	if invoice.status not in SOLD_STATUSES:
		return _("Đơn {0} ở trạng thái {1}, không hủy được.").format(invoice.name, invoice.status)
	kitchen = invoice.get("custom_kitchen_status") or _("(trống)")
	if kitchen != KS_PREPARED:
		return _("Đơn {0} đang \"{1}\", không còn \"{2}\". {3}").format(invoice.name, kitchen, KS_PREPARED, RELOAD_HINT)
	if returns_of(invoice.name):
		return _("Đơn {0} đã có chứng từ trả: không hủy được.").format(invoice.name)
	if is_superuser():
		return None
	shift = open_shift(invoice.pos_profile)
	if not in_open_shift(invoice, shift):
		return _("Đơn {0} không thuộc ca đang mở: không hủy được.").format(invoice.name)
	if not roles["manager"] and shift.user != frappe.session.user:
		return _("Chỉ {0} (chủ ca) hoặc quản lý được hủy đơn {1}.").format(user_label(shift.user), invoice.name)
	return None


def validate_reason(reason, note=None):
	reason = str(reason or "").strip()
	if reason not in PREPARED_REASONS:
		frappe.throw(_("Chọn lý do hủy đơn: {0}.").format(", ".join(PREPARED_REASONS)))
	if reason == REASON_OTHER and not (note or "").strip():
		frappe.throw(_("Lý do \"Khác\": nhập ghi chú."))
	return reason


# --- Phân loại dòng -------------------------------------------------------------------------------


def _menu_flags(invoice, codes):
	"""{item_code: 0/1} cờ "Gửi pha chế" của MYPOS Menu cho hàng tặng: dòng tặng do ERPNext thêm nên cờ trên dòng luôn là mặc định 1."""
	from ..mypos_menu.mypos_menu import MYPOSMenu

	if not codes:
		return {}
	return MYPOSMenu.kitchen_flags(invoice.get("selling_price_list"), codes)


def line_kinds(invoice):
	"""{tên dòng: "prepared" | "counter"} do server xác định. Dòng bán: cờ đã lưu lúc bán; hàng tặng: cờ của món trong menu."""
	free = {r.item_code for r in invoice.items if cint(r.get("is_free_item"))}
	flags = _menu_flags(invoice, free)
	kinds = {}
	for r in invoice.items:
		value = r.get("custom_send_to_kitchen")
		if cint(r.get("is_free_item")) and value != 0:
			value = flags.get(r.item_code, 1)
		kinds[r.name] = KIND_COUNTER if value == 0 else KIND_PREPARED
	return kinds


def parse_not_restocked(invoice, lines, kinds):
	"""`lines` = [{row, restock}] từ client -> tập dòng KHÔNG hoàn kho. Món pha chế luôn nằm trong tập; yêu cầu hoàn món đã pha -> từ chối."""
	if isinstance(lines, str):
		lines = frappe.parse_json(lines or "[]")
	if lines is not None and not isinstance(lines, (list, tuple)):
		frappe.throw(_("Danh sách món không hợp lệ."))
	names = {r.name: r for r in invoice.items}
	result = {name for name, kind in kinds.items() if kind == KIND_PREPARED}
	for ln in lines or []:
		if not isinstance(ln, dict):
			frappe.throw(_("Danh sách món không hợp lệ."))
		row = ln.get("row")
		if row not in names:
			frappe.throw(_("Dòng hàng không thuộc đơn."))
		restock = cint(ln.get("restock"))
		if restock and kinds[row] == KIND_PREPARED:
			frappe.throw(_("{0}: đã pha, không hoàn kho được.").format(names[row].item_name or names[row].item_code))
		if not restock:
			result.add(row)
	return result


def waste_components(invoice, rows):
	"""Hàng tồn phải xuất cho các dòng `rows`: {(item_code, warehouse): qty}.

	Dòng có packed_items (Product Bundle): đúng nguyên liệu + số lượng đã lưu trên đơn. Dòng thường: chính món đó.
	Món không quản lý tồn: bỏ qua."""
	packed = {}
	for p in invoice.get("packed_items") or []:
		packed.setdefault(p.parent_detail_docname, []).append(p)
	raw = []
	for r in invoice.items:
		if r.name not in rows:
			continue
		if packed.get(r.name):
			raw += [(p.item_code, p.warehouse or r.warehouse, flt(p.qty)) for p in packed[r.name]]
		else:
			raw.append((r.item_code, r.warehouse, flt(r.stock_qty) or flt(r.qty) * (flt(r.conversion_factor) or 1)))
	codes = {c for c, _wh, _q in raw}
	stock = set(frappe.get_all("Item", filters={"name": ["in", list(codes)], "is_stock_item": 1}, pluck="name")) if codes else set()
	out = {}
	for code, wh, qty in raw:
		if code in stock and qty > 0:
			out[(code, wh)] = out.get((code, wh), 0.0) + qty
	return out


# --- Cấu hình -------------------------------------------------------------------------------------


def waste_account(pos_profile, company):
	"""Tài khoản chi phí hao hụt của chi nhánh (Branch.waste_expense_account). Trống / sai -> frappe.throw, không tự chọn tài khoản khác."""
	branch = frappe.db.get_value("POS Profile", pos_profile, "branch")
	account = frappe.db.get_value("Branch", branch, WASTE_ACCOUNT_FIELD) if branch else None
	if not account:
		frappe.throw(
			_("Chi nhánh {0} chưa cấu hình \"Tài khoản hao hụt pha chế\" nên chưa hủy được đơn đã pha. Nhờ quản lý điền ở Branch.").format(
				branch or "-"
			),
			title=_("Thiếu tài khoản hao hụt"),
		)
	acc = frappe.db.get_value("Account", account, ["company", "is_group", "disabled", "root_type"], as_dict=True)
	if not acc or acc.company != company or cint(acc.is_group) or cint(acc.disabled) or acc.root_type != "Expense":
		frappe.throw(
			_("Tài khoản hao hụt {0} của chi nhánh {1} không dùng được: phải là tài khoản chi phí, đang bật, không phải nhóm, thuộc công ty {2}.").format(
				account, branch, company
			),
			title=_("Sai tài khoản hao hụt"),
		)
	return account


def make_waste_entry(invoice, components, reason):
	"""Tạo + submit Stock Entry "Material Issue" cho `components`. Trả tên phiếu, hoặc None khi không có gì để xuất.

	Thiếu tồn trên sổ kho -> frappe.throw (người gọi rollback cả việc hủy đơn). Quyền đã kiểm ở API: thu ngân không cần quyền Stock Entry."""
	if not components:
		return None
	from erpnext.stock.stock_ledger import NegativeStockError

	account = waste_account(invoice.pos_profile, invoice.company)
	cost_center = (
		frappe.db.get_value("POS Profile", invoice.pos_profile, "cost_center")
		or invoice.get("cost_center")
		or frappe.get_cached_value("Company", invoice.company, "cost_center")
	)
	uoms = dict(
		frappe.get_all("Item", filters={"name": ["in", [c for c, _wh in components]]}, fields=["name", "stock_uom"], as_list=True)
	)
	warehouses = {wh for _c, wh in components}
	entry = frappe.new_doc("Stock Entry")
	entry.update(
		{
			"stock_entry_type": "Material Issue",
			"purpose": "Material Issue",
			"company": invoice.company,
			"cost_center": cost_center,
			"from_warehouse": warehouses.pop() if len(warehouses) == 1 else None,
			"remarks": _("Hao hụt do hủy đơn đã làm {0}. Lý do: {1}. Bởi {2}.").format(invoice.name, reason, frappe.session.user),
		}
	)
	for (code, wh), qty in sorted(components.items()):
		entry.append(
			"items",
			{
				"item_code": code,
				"s_warehouse": wh,
				"qty": qty,
				"uom": uoms[code],
				"stock_uom": uoms[code],
				"conversion_factor": 1,
				"expense_account": account,
				"cost_center": cost_center,
			},
		)
	entry.flags.ignore_permissions = True
	try:
		entry.insert()
		entry.submit()
	except NegativeStockError:
		frappe.clear_messages()
		names = ", ".join(sorted(frappe.db.get_value("Item", c, "item_name") or c for c, _wh in components))
		frappe.throw(
			_("Sổ kho không đủ để ghi hao hụt cho đơn {0} (kiểm tra: {1}). Đơn CHƯA bị hủy. Nhờ quản lý kiểm tra kho.").format(
				invoice.name, names
			),
			title=_("Không đủ tồn để ghi hao hụt"),
		)
	return entry.name


# --- Tiền -----------------------------------------------------------------------------------------


def refund_parts(invoice):
	"""{amount, bank}: tổng phải hoàn + phần chuyển khoản (hoàn tay ngoài hệ thống)."""
	from .order_return import invoice_amount

	amount = invoice_amount(invoice)
	bank = sum(
		flt(p.amount) for p in invoice.payments if flt(p.amount) and frappe.db.get_value("Mode of Payment", p.mode_of_payment, "type") == "Bank"
	)
	return {"amount": amount, "bank": min(flt(bank), amount)}


# --- Hủy ------------------------------------------------------------------------------------------


def cancel_prepared(invoice, reason, note=None, lines=None):
	"""Hủy đơn (doc đã khóa dòng, đã kiểm quyền) + phiếu hao hụt trong CÙNG giao dịch. Không commit; lỗi -> người gọi rollback.

	Không báo quản lý: người gọi gọi notify_cancelled sau khi xong mọi bước.
	Trả {waste_entry, has_prepared, wasted: [tên], restocked: [tên]}."""
	from .order_cancel import CANCEL_REASON_FLAG, cancel_text, clean_text

	kinds = line_kinds(invoice)
	not_restocked = parse_not_restocked(invoice, lines, kinds)
	has_prepared = KIND_PREPARED in kinds.values()
	components = waste_components(invoice, not_restocked)
	note = clean_text(note)

	invoice.flags[CANCEL_REASON_FLAG] = cancel_text(SOURCE_PREPARED, reason, note)
	invoice.flags[CANCEL_VALUES_FLAG] = {
		"custom_prepared_cancel": 1 if has_prepared else 0,
		"custom_prepared_cancel_reason": reason,
		"custom_cancel_note": note or None,
		"custom_cancelled_by": frappe.session.user,
		"custom_cancelled_at": now_datetime(),
	}
	invoice.flags.ignore_permissions = True
	invoice.cancel()
	entry = make_waste_entry(invoice, components, reason)
	if entry:
		invoice.db_set("custom_waste_entry", entry, update_modified=False)

	def label(rows):
		return [f"{flt(r.qty):g} {r.item_name or r.item_code}" for r in invoice.items if r.name in rows]

	wasted = label(not_restocked)
	restocked = label(set(kinds) - not_restocked)
	invoice.add_comment(
		"Info",
		_("Hủy đơn đã làm. Không hoàn kho: {0}. Hoàn kho: {1}. Phiếu hao hụt: {2}.").format(
			", ".join(wasted) or "-", ", ".join(restocked) or "-", entry or "-"
		),
	)
	return {"waste_entry": entry, "has_prepared": has_prepared, "wasted": wasted, "restocked": restocked}


def notify_cancelled(invoice, reason, note=None, replacement=None):
	"""Báo quản lý chi nhánh: đơn đã pha bị hủy (kèm mã đơn thay, nếu có)."""
	from .kitchen_status import notify_profile_managers
	from .order_cancel import clean_text

	note = clean_text(note)
	tail = _(" Tạo lại thành đơn {0}.").format(replacement) if replacement else _(" Không tạo lại đơn.")
	notify_profile_managers(
		invoice.pos_profile,
		_("Đơn {0} đã pha bị hủy: {1}{2}. Bởi {3}.").format(invoice.name, reason, f" — {note}" if note else "", frappe.session.user) + tail,
		"POS Invoice",
		invoice.name,
		fallback_all=True,
	)


def apply_cancel_values(doc):
	"""before_cancel: chép giá trị do cancel_prepared đặt lên đơn. Hủy đường khác: không có cờ -> không ghi gì."""
	values = doc.flags.get(CANCEL_VALUES_FLAG)
	if values:
		doc.update(values)


def guard_fields(doc):
	"""validate của POS Invoice: các field hủy + "Tạo lại từ đơn" chỉ do server ghi. Nhập tay / REST / import / Amend -> bỏ giá trị.

	Đơn đã submit: field không có Allow on Submit nên Frappe tự chặn sửa."""
	for field in CANCEL_FIELDS:
		if doc.get(field):
			doc.set(field, 0 if field == "custom_prepared_cancel" else None)
	allowed = doc.flags.get(RECREATED_FLAG)
	if not allowed and not doc.is_new():
		allowed = frappe.db.get_value("POS Invoice", doc.name, RECREATED_FIELD)
	if (doc.get(RECREATED_FIELD) or None) != (allowed or None):
		doc.set(RECREATED_FIELD, allowed or None)


# --- Tạo lại đơn ----------------------------------------------------------------------------------


def replacements_of(names):
	"""{đơn cũ: {name, docstatus}} đơn được tạo lại từ các đơn `names`. Nhiều đơn (dữ liệu trước 2026-12-25) -> ưu tiên đơn còn hiệu lực, mới nhất."""
	names = [n for n in names if n]
	if not names:
		return {}
	rows = frappe.get_all(
		"POS Invoice",
		filters={RECREATED_FIELD: ["in", names], "is_return": 0},
		fields=["name", "docstatus", f"{RECREATED_FIELD} as source"],
		order_by="creation asc",
	)
	out = {}
	for r in sorted(rows, key=lambda r: cint(r.docstatus) != 2):  # đơn đã hủy trước, đơn còn hiệu lực ghi đè sau
		out[r.source] = frappe._dict(name=r.name, docstatus=cint(r.docstatus))
	return out


def replacement_of(name):
	return replacements_of([name]).get(name)


def final_replacement(name):
	"""Đơn cuối của chuỗi tạo lại (A -> B -> C); None = đơn không được tạo lại. Dùng cho webhook SePay của đơn cũ."""
	seen, last = {name}, None
	while True:
		new = replacement_of(last.name if last else name)
		if not new or new.name in seen:
			return last
		seen.add(new.name)
		last = new


def transfer_payments(old, new_amount, cash_mode):
	"""Tiền của đơn cũ chuyển sang đơn mới: {rows, difference, change}.

	Phần không phải tiền mặt (chuyển khoản...) giữ nguyên từng dòng vì tiền đã nằm ngoài két. Tiền mặt nhận phần còn lại:
	- đơn mới >= phần đó: một dòng Cash = phần còn lại;
	- đơn mới < phần đó: tiền trả lại khách = tiền thối (`change_amount` chuẩn ERPNext, trừ vào tiền mặt của ca).
	difference = đơn mới - đơn cũ: > 0 thu thêm tiền mặt, < 0 trả lại tiền mặt. `cash_mode` = {name, account, type} của POS Profile."""
	from .order_return import invoice_amount

	rows, kept, cash = [], 0.0, None
	for p in old.payments:
		row = {"mode_of_payment": p.mode_of_payment, "account": p.account, "type": p.type, "amount": flt(p.amount)}
		if p.type == "Cash":
			cash = cash or row
		elif row["amount"]:
			rows.append(row)
			kept += row["amount"]
	cash = cash or {"mode_of_payment": cash_mode["name"], "account": cash_mode["account"], "type": cash_mode["type"]}
	new_amount = flt(new_amount)
	if new_amount > kept or not rows:
		rows.append({**cash, "amount": max(new_amount - kept, 0)})
	return {
		"rows": rows,
		"cash": cash,
		"difference": flt(new_amount - invoice_amount(old)),
		"change": max(flt(kept - new_amount), 0),
	}


def keep_change_row(invoice, cash):
	"""Đơn chỉ có dòng chuyển khoản mà có tiền thối: thêm một dòng tiền mặt = 0 SAU khi submit.

	ERPNext xóa dòng thanh toán 0 lúc submit; thiếu dòng tiền mặt thì đóng ca (get_change_payment_row) không trừ tiền thối ở đâu cả
	-> ca thiếu đúng số tiền đã trả khách."""
	if not flt(invoice.change_amount) or any(p.type == "Cash" for p in invoice.payments):
		return
	row = invoice.append("payments", {**cash, "amount": 0, "base_amount": 0})
	row.docstatus = 1
	row.db_insert()


def post_change_gl(doc, method=None):
	"""on_submit của Sales Invoice GỘP khi đóng ca: ghi bút toán tiền thối nếu ERPNext bỏ qua.

	POS Settings.post_change_gl_entries = 0: ERPNext chỉ trừ tiền thối vào dòng thanh toán trên tài khoản tiền thối; hóa đơn gộp chỉ có
	chuyển khoản thì không có dòng đó -> công nợ khách bị dư, sổ quỹ tiền mặt không giảm. Hủy hóa đơn: ERPNext đảo mọi bút toán theo chứng từ."""
	if not (cint(doc.get("is_consolidated")) and cint(doc.is_pos) and flt(doc.change_amount)) or cint(doc.is_return):
		return
	if cint(frappe.get_single_value("POS Settings", "post_change_gl_entries")):
		return
	if any(p.account == doc.account_for_change_amount for p in doc.payments):
		return
	from erpnext.accounts.general_ledger import make_gl_entries

	make_gl_entries(doc.get_gle_for_change_amount(), merge_entries=False)
