// POS Closing Entry (Desk) — hiển thị thu bù / hoàn tiền làm tay ngoài hệ thống của ca (2026-12-10, docs/rules/sepay.md §3f).
// Chỉ hiển thị: tiền dự kiến vẫn do ERPNext tính từ dòng thanh toán; hoàn tiền mặt đã ghi nhận làm két ít hơn dự kiến đúng bằng số hoàn.
frappe.ui.form.on("POS Closing Entry", {
	refresh(frm) {
		mypos_show_adjustments(frm);
	},
	pos_opening_entry(frm) {
		mypos_show_adjustments(frm);
	},
});

frappe.ui.form.on("POS Closing Entry Detail", {
	closing_amount(frm) {
		mypos_show_adjustments(frm);
	},
});

function mypos_show_adjustments(frm) {
	if (!frm.doc.pos_opening_entry) return;
	frappe.call({
		method: "mypos.mypos.api.pos_api.get_shift_payment_adjustments",
		args: { pos_opening_entry: frm.doc.pos_opening_entry },
		callback(r) {
			const a = r.message || {};
			const cur = (v) => format_currency(v || 0, frm.doc.currency);
			const esc = frappe.utils.escape_html;
			let expected = 0;
			let closing = 0;
			(frm.doc.payment_reconciliation || []).forEach((row) => {
				// Dòng tiền mặt = Mode of Payment loại Cash (server trả danh sách cash_modes).
				if ((a.cash_modes || []).includes(row.mode_of_payment)) {
					expected += flt(row.expected_amount);
					closing += flt(row.closing_amount);
				}
			});
			const refunds = flt(a.cash_refunds);
			const lines = [];
			if (refunds || (a.items || []).length) {
				lines.push(`${__("Hoàn tiền mặt đã ghi nhận trong ca")}: <b>${cur(refunds)}</b>`);
				lines.push(`${__("Tiền mặt cần đếm")} = ${cur(expected)} − ${cur(refunds)} = <b>${cur(expected - refunds)}</b>`);
				const unexplained = closing - expected + refunds;
				if (Math.abs(unexplained) > 0.5) {
					lines.push(`<span style="color: var(--red-600)">${__("Chênh lệch tiền mặt chưa giải thích")}: <b>${cur(unexplained)}</b></span>`);
				}
				if (flt(a.bank_refunds)) lines.push(`${__("Hoàn chuyển khoản (không ảnh hưởng tiền mặt)")}: ${cur(a.bank_refunds)}`);
				if (flt(a.cash_collects) || flt(a.bank_collects)) {
					lines.push(`${__("Thu bù đã ghi nhận (đã nằm trong dòng thanh toán)")}: ${__("tiền mặt")} ${cur(a.cash_collects)} · ${__("chuyển khoản")} ${cur(a.bank_collects)}`);
				}
			}
			if ((a.refund_due_list || []).length) {
				const items = a.refund_due_list.map((d) => `${esc(d.invoice)} — ${esc(d.label)}: ${cur(d.refund_due)}`).join("<br>");
				lines.push(`${__("Khách chuyển dư CHƯA hoàn (không tính doanh thu)")}: <b>${cur(a.refund_due_in_shift)}</b><br>${items}`);
			}
			frm.set_intro("");
			if (lines.length) frm.set_intro(lines.join("<br>"), "orange");
		},
	});
}

// Đóng ca song song nhiều chi nhánh có thể gặp xung đột khóa bảng `tabSeries` (MariaDB 1020 -> QueryDeadlockError / QueryTimeoutError).
// Rủi ro đã biết, không đổi luồng đóng ca (docs/rules/roles.md §8): chỉ thay thông báo tiếng Việt khi lỗi xảy ra trên form POS Closing Entry.
const MYPOS_CLOSING_BUSY_MSG = "Hệ thống đang bận, vui lòng bấm đóng ca lại.";
if (!frappe._mypos_closing_busy_handler) {
	frappe._mypos_closing_busy_handler = true;
	const handler = () => {
		if (!(window.cur_frm && cur_frm.doctype === "POS Closing Entry")) return;
		frappe.msgprint({ title: "Đóng ca chưa thành công", indicator: "orange", message: MYPOS_CLOSING_BUSY_MSG });
	};
	frappe.request.on_error("QueryDeadlockError", handler);
	frappe.request.on_error("QueryTimeoutError", handler);
}
