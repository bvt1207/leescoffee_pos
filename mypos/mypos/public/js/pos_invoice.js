// POS Invoice (Desk), chỉ quản lý — xử lý TỪNG đơn, mỗi đơn một lý do (2026-11-23):
// - Đơn nháp: nút "Hủy đơn" -> pos_api.cancel_draft_order (cùng API màn Orders; đơn chuyển Cancelled + lý do).
// - Đơn đã thu tiền đang Chưa làm / Đã làm: nút "Xử lý đơn" -> pos_api.resolve_open_order (lý do bắt buộc).
// Chốt chặn thật ở server; nút chỉ là giao diện.
// - Đơn đã thanh toán (2026-12-07): nút "Hủy đơn đã thanh toán" -> pos_api.cancel_paid_order (POS MANAGER: bếp Chưa làm + ca đang mở;
//   Administrator / System Manager: bỏ qua điều kiện, vẫn bắt buộc lý do). Nút "Cancel" chuẩn bị chặn ở server (before_cancel).
(() => {
	const MANAGER_ROLES = ["POS MANAGER", "System Manager", "Administrator"];
	const SUPER_ROLES = ["System Manager", "Administrator"];
	const OPEN_STATUSES = ["", "Chưa làm", "Đã làm"];
	// Kết quả được chọn theo trạng thái hiện tại — khớp order_rules.RESOLVE_TRANSITIONS (server kiểm lại).
	const OUTCOMES_BY_STATUS = {
		"": ["Không thực hiện được"],
		"Chưa làm": ["Không thực hiện được"],
		"Đã làm": ["Đã hoàn thành", "Không thực hiện được", "Khách không nhận"],
	};
	// Khớp order_cancel.MANUAL_REASONS (dùng chung hủy nháp + hủy đơn đã thanh toán). "Khác" bắt buộc ghi chú.
	const CANCEL_REASONS = ["Khách đổi ý", "Đặt nhầm", "Khách không lấy", "Nhập sai đơn đã thanh toán", "Khác"];
	const SOLD_STATUSES = ["Paid", "Credit Note Issued"];
	const API = "mypos.mypos.api.pos_api.";

	function reasonFields() {
		return [
			{ fieldname: "reason", fieldtype: "Select", label: __("Lý do hủy"), options: CANCEL_REASONS.join("\n"), reqd: 1 },
			{
				fieldname: "note",
				fieldtype: "Small Text",
				label: __("Ghi chú"),
				mandatory_depends_on: "eval:doc.reason=='Khác'",
				description: __("Bắt buộc khi chọn \"Khác\"."),
			},
		];
	}

	function cancelPaid(frm) {
		const doc = frm.doc;
		const dialog = new frappe.ui.Dialog({
			title: __("Hủy đơn đã thanh toán {0}", [doc.name]),
			fields: reasonFields(),
			primary_action_label: __("Hủy đơn"),
			primary_action(values) {
				if (values.reason === "Khác" && !(values.note || "").trim()) {
					frappe.msgprint(__("Lý do \"Khác\": nhập ghi chú."));
					return;
				}
				frappe.call({
					method: API + "cancel_paid_order",
					args: { invoice_name: doc.name, reason: values.reason, note: (values.note || "").trim() },
					freeze: true,
					callback: (r) => {
						dialog.hide();
						frappe.msgprint((r.message && r.message.message) || __("Đã hủy đơn {0}.", [doc.name]));
						frm.reload_doc();
					},
				});
			},
		});
		dialog.set_message(__("Đơn đã thu tiền sẽ bị hủy (hoàn tiền cho khách làm ngoài hệ thống). Thao tác được ghi lại."));
		dialog.show();
	}

	function cancelDraft(frm) {
		const doc = frm.doc;
		// "Đã đóng" (2026-12-15): thu ngân đã đóng QR nhưng khách có thể đã quét trước -> vẫn xác nhận.
		const waiting = doc.payment_status === "Đang chờ" || doc.payment_status === "Đã đóng";
		const fields = reasonFields();
		if (waiting) {
			fields.push({
				fieldname: "confirm_unpaid",
				fieldtype: "Check",
				label: __("Đơn đã sinh mã QR — tôi đã kiểm tra khách chưa chuyển tiền"),
				reqd: 1,
			});
		}
		const dialog = new frappe.ui.Dialog({
			title: __("Hủy đơn {0}", [doc.name]),
			fields,
			primary_action_label: __("Hủy đơn"),
			primary_action(values) {
				if (values.reason === "Khác" && !(values.note || "").trim()) {
					frappe.msgprint(__("Lý do \"Khác\": nhập ghi chú."));
					return;
				}
				if (waiting && !values.confirm_unpaid) {
					frappe.msgprint(__("Xác nhận khách chưa chuyển tiền trước khi hủy."));
					return;
				}
				frappe.call({
					method: API + "cancel_draft_order",
					args: {
						invoice_name: doc.name,
						force: waiting ? 1 : 0,
						reason: values.reason,
						note: (values.note || "").trim(),
					},
					freeze: true,
					callback: () => {
						dialog.hide();
						frappe.show_alert({ message: __("Đã hủy đơn {0}.", [doc.name]), indicator: "orange" });
						frm.reload_doc();
					},
				});
			},
		});
		dialog.set_message(__("Đơn sẽ bị hủy và lưu lại để đối soát."));
		dialog.show();
	}

	function resolveOrder(frm) {
		const doc = frm.doc;
		const outcomes = OUTCOMES_BY_STATUS[doc.custom_kitchen_status || ""] || [];
		frappe.prompt(
			[
				{ fieldname: "outcome", fieldtype: "Select", label: __("Kết cục"), options: outcomes.join("\n"), reqd: 1 },
				{ fieldname: "reason", fieldtype: "Small Text", label: __("Lý do xử lý pha chế"), reqd: 1 },
			],
			(values) => {
				frappe.call({
					method: API + "resolve_open_order",
					args: { invoice_name: doc.name, outcome: values.outcome, reason: values.reason },
					freeze: true,
					callback: () => {
						frappe.show_alert({ message: __("Đã xử lý đơn {0}.", [doc.name]), indicator: "green" });
						frm.reload_doc();
					},
				});
			},
			__("Xử lý đơn {0}", [doc.name]),
			__("Xác nhận")
		);
	}

	// Trả hàng chỉ làm ở màn Đơn hàng của MYPOS (nút "Trả đơn", 2026-12-05, docs/rules/returns.md): ẩn "Create > Return"
	// của ERPNext với MỌI người. Chặn thật ở server (order_return.guard_return); đây chỉ là giao diện.
	function hideReturnButton(frm) {
		frm.remove_custom_button(__("Return"), __("Create"));
	}

	frappe.ui.form.on("POS Invoice", {
		refresh(frm) {
			const doc = frm.doc;
			hideReturnButton(frm);
			// Script ERPNext có thể thêm nút sau handler này -> gỡ thêm một lần sau khi form vẽ xong.
			setTimeout(() => hideReturnButton(frm), 0);
			if (frm.is_new() || doc.is_return || !frappe.user.has_role(MANAGER_ROLES)) return;
			if (doc.docstatus === 0) {
				frm.add_custom_button(__("Hủy đơn"), () => cancelDraft(frm));
			} else if (doc.docstatus === 1) {
				if (OPEN_STATUSES.includes(doc.custom_kitchen_status || "")) {
					frm.add_custom_button(__("Xử lý đơn"), () => resolveOrder(frm));
				}
				// POS MANAGER: chỉ khi bếp còn Chưa làm; quản trị: mọi trạng thái (server kiểm lại: ca, đã gộp, đã có chứng từ trả).
				const todo = ["", "Chưa làm"].includes(doc.custom_kitchen_status || "");
				if (SOLD_STATUSES.includes(doc.status) && !doc.consolidated_invoice && (todo || frappe.user.has_role(SUPER_ROLES))) {
					frm.add_custom_button(__("Hủy đơn đã thanh toán"), () => cancelPaid(frm));
				}
			}
		},
	});
})();
