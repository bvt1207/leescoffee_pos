// POS Invoice (Desk), chỉ quản lý — xử lý TỪNG đơn, mỗi đơn một lý do (2026-11-23):
// - Đơn nháp: nút "Hủy đơn" -> pos_api.cancel_draft_order (cùng API màn Orders; đơn chuyển Cancelled + lý do).
// - Đơn đã thu tiền đang Chưa làm / Đã làm: nút "Xử lý đơn" -> pos_api.resolve_open_order (lý do bắt buộc).
// Chốt chặn thật ở server; nút chỉ là giao diện.
// - Đơn đã thanh toán (2026-12-07): nút "Hủy đơn đã thanh toán" -> pos_api.cancel_paid_order (POS MANAGER: bếp Chưa làm + ca đang mở;
//   Administrator / System Manager: bỏ qua điều kiện, vẫn bắt buộc lý do). Nút "Cancel" chuẩn bị chặn ở server (before_cancel).
// - Đơn "Đã làm" (2026-12-25): nút "Hủy không tạo lại" -> pos_api.cancel_prepared_order (món đã pha ghi hao hụt, docs/rules/cancel_prepared.md);
//   hủy + tạo lại đơn làm ở màn Đơn hàng của MYPOS. Hai đơn liên kết hai chiều ở đầu form.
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

	// Hộp hủy đơn "Đã làm": cùng dữ liệu với màn POS (get_cancel_options); server kiểm lại mọi thứ.
	async function cancelPrepared(frm) {
		const doc = frm.doc;
		const { message: opts } = await frappe.call({ method: API + "get_cancel_options", args: { invoice_name: doc.name } });
		if (!opts) return;
		const label = (l) => `${l.qty}× ${l.item_name}${l.size ? ` · ${l.size}` : ""}${l.is_free_item ? ` (${__("Tặng")})` : ""}`;
		const prepared = opts.lines.filter((l) => l.kind === "prepared");
		const counter = opts.lines.filter((l) => l.kind === "counter");
		const fields = [];
		if (prepared.length) {
			const rows = prepared.map((l) => `<li>${frappe.utils.escape_html(label(l))}: ${__("Đã pha - không hoàn kho")}</li>`).join("");
			fields.push({ fieldtype: "Section Break", label: __("Ghi hao hụt (đã pha)") }, { fieldtype: "HTML", options: `<ul>${rows}</ul>` });
		}
		if (counter.length) {
			fields.push({ fieldtype: "Section Break", label: __("Hoàn kho") });
			counter.forEach((l, i) =>
				fields.push({
					fieldname: `line_${i}`,
					fieldtype: "Select",
					label: label(l),
					options: ["Hoàn kho", "Không hoàn"].join("\n"),
					default: "Hoàn kho",
					reqd: 1,
				})
			);
		}
		fields.push(
			{ fieldtype: "Section Break" },
			{ fieldname: "reason", fieldtype: "Select", label: __("Lý do hủy"), options: opts.reasons.join("\n"), reqd: 1 },
			{ fieldname: "note", fieldtype: "Small Text", label: __("Ghi chú"), mandatory_depends_on: "eval:doc.reason=='Khác'" },
			{
				fieldname: "refund_confirmed",
				fieldtype: "Check",
				label:
					opts.bank_amount > 0
						? __("Đã hoàn {0} cho khách (chuyển khoản {1})", [
								format_currency(opts.amount, opts.currency),
								format_currency(opts.bank_amount, opts.currency),
							])
						: __("Đã hoàn {0} cho khách (tiền mặt)", [format_currency(opts.amount, opts.currency)]),
				reqd: 1,
			}
		);
		const dialog = new frappe.ui.Dialog({
			title: __("Hủy không tạo lại đơn {0}", [doc.name]),
			fields,
			primary_action_label: __("Hủy đơn"),
			primary_action(values) {
				frappe.call({
					method: API + "cancel_prepared_order",
					args: {
						invoice_name: doc.name,
						reason: values.reason,
						note: (values.note || "").trim(),
						lines: counter.map((l, i) => ({ row: l.row, restock: values[`line_${i}`] === "Không hoàn" ? 0 : 1 })),
						refund_confirmed: values.refund_confirmed ? 1 : 0,
					},
					freeze: true,
					callback: (r) => {
						dialog.hide();
						frappe.msgprint((r.message && r.message.message) || __("Đã hủy đơn {0}.", [doc.name]));
						frm.reload_doc();
					},
				});
			},
		});
		dialog.show();
	}

	// Đơn hủy sau khi đã làm: lý do, người, giờ, phiếu hao hụt ở đầu form; đơn cũ và đơn tạo lại: link hai chiều.
	function showCancelInfo(frm) {
		const doc = frm.doc;
		const esc = frappe.utils.escape_html;
		if (doc.docstatus === 2 && doc.custom_cancelled_at) {
			const parts = [
				`${__("Lý do")}: <b>${esc(doc.custom_prepared_cancel_reason || "-")}</b>${doc.custom_cancel_note ? ` — ${esc(doc.custom_cancel_note)}` : ""}`,
				`${__("Người hủy")}: ${esc(frappe.user.full_name(doc.custom_cancelled_by))}`,
				`${__("Lúc")}: ${frappe.datetime.str_to_user(doc.custom_cancelled_at)}`,
			];
			if (doc.custom_waste_entry) {
				parts.push(`${__("Phiếu hao hụt")}: ${frappe.utils.get_form_link("Stock Entry", doc.custom_waste_entry, true)}`);
			}
			frm.dashboard.add_comment(
				`${doc.custom_prepared_cancel ? __("Hủy sau pha chế") : __("Đơn đã hủy")}. ${parts.join(" · ")}`,
				"orange",
				true
			);
		}
		if (doc.custom_recreated_from) {
			frm.dashboard.add_comment(
				`${__("Tạo lại từ đơn")} ${frappe.utils.get_form_link("POS Invoice", doc.custom_recreated_from, true)}`,
				"blue",
				true
			);
		}
		if (doc.docstatus === 2 && !doc.is_return) {
			frappe.db
				.get_list("POS Invoice", { filters: { custom_recreated_from: doc.name }, fields: ["name"], order_by: "docstatus asc, creation desc" })
				.then((rows) => {
					if (!rows.length || frm.doc.name !== doc.name) return;
					const links = rows.map((r) => frappe.utils.get_form_link("POS Invoice", r.name, true)).join(", ");
					frm.dashboard.add_comment(`${__("Đơn tạo lại")}: ${links}`, "blue", true);
				});
		}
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
			if (!frm.is_new()) showCancelInfo(frm);
			if (frm.is_new() || doc.is_return || !frappe.user.has_role(MANAGER_ROLES)) return;
			if (doc.docstatus === 0) {
				frm.add_custom_button(__("Hủy đơn"), () => cancelDraft(frm));
			} else if (doc.docstatus === 1) {
				if (OPEN_STATUSES.includes(doc.custom_kitchen_status || "")) {
					frm.add_custom_button(__("Xử lý đơn"), () => resolveOrder(frm));
				}
				// "Đã làm": luồng riêng, kể cả quản trị. POS MANAGER: chỉ khi bếp còn Chưa làm; quản trị: mọi trạng thái còn lại (server kiểm lại: ca, đã gộp, đã có chứng từ trả).
				const todo = ["", "Chưa làm"].includes(doc.custom_kitchen_status || "");
				const sold = SOLD_STATUSES.includes(doc.status) && !doc.consolidated_invoice;
				if (sold && doc.custom_kitchen_status === "Đã làm") {
					frm.add_custom_button(__("Hủy không tạo lại"), () => cancelPrepared(frm));
				} else if (sold && (todo || frappe.user.has_role(SUPER_ROLES))) {
					frm.add_custom_button(__("Hủy đơn đã thanh toán"), () => cancelPaid(frm));
				}
			}
		},
	});
})();
