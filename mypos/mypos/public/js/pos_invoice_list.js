// Danh sách POS Invoice (Desk), 2026-12-25: đơn hủy khi bếp đã làm hiện nhãn cam "Hủy sau pha chế" thay nhãn đỏ "Cancelled".
// Chỉ BỔ SUNG vào cấu hình danh sách của ERPNext (pos_invoice_list.js nạp trước): mọi trạng thái khác giữ nhãn gốc.
(() => {
	const settings = (frappe.listview_settings["POS Invoice"] = frappe.listview_settings["POS Invoice"] || {});
	const original = settings.get_indicator;

	settings.add_fields = [...new Set([...(settings.add_fields || []), "custom_prepared_cancel", "docstatus", "status"])];
	// Frappe tự vẽ nhãn đơn đã hủy trừ khi có cờ này -> get_indicator dưới đây vẽ lại đúng nhãn gốc cho đơn hủy thường.
	settings.has_indicator_for_cancelled = 1;
	settings.get_indicator = function (doc) {
		if (cint(doc.docstatus) === 2) {
			if (cint(doc.custom_prepared_cancel)) {
				return [__("Hủy sau pha chế"), "orange", "custom_prepared_cancel,=,1"];
			}
			return [__("Cancelled", null, "POS Invoice"), "red", "docstatus,=,2"];
		}
		return original ? original.call(this, doc) : undefined;
	};
})();
