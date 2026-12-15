// POS Closing Entry (Desk). 2026-12-15: bỏ phần hiển thị thu bù / hoàn tiền mặt của ca (tính năng đã gỡ, docs/rules/sepay.md §3d).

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
