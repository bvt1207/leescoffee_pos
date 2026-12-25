// Danh sách POS Invoice (Desk), 2026-12-25: đơn hủy khi bếp đã làm hiện nhãn cam "Hủy sau pha chế" thay nhãn đỏ "Cancelled".
// Chỉ BỔ SUNG vào cấu hình danh sách của ERPNext (pos_invoice_list.js nạp trước): mọi trạng thái khác giữ nhãn gốc.
// Ô lọc "Trạng thái pha chế" (docs/rules/pos_invoice_hooks.md §2.1b): chỉ 3 lựa chọn, không ra phiếu trả hàng. Mọi ô khác để nguyên của Frappe.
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

	const KITCHEN = "custom_kitchen_status";
	// Giá trị khác của field vẫn còn (đơn cũ, code đang dùng), lọc được bằng nút "Filter".
	const KITCHEN_OPTIONS = ["Chưa làm", "Đã làm", "Đã hoàn thành"];
	// Phiếu trả không cần pha nhưng dữ liệu ghi "Chưa làm" (Frappe tự gán lựa chọn đầu của Select) -> loại khi lọc bằng ô này.
	const NOT_RETURN = ["POS Invoice", "is_return", "=", 0];
	const RETIRED = "custom_late_payment"; // ô tích đã bỏ: bộ lọc trình duyệt còn nhớ thì bỏ qua, không lọc ngầm
	const is_not_return = (f) => f[1] === "is_return" && f[2] === "=" && !cint(f[3]);

	function setup_kitchen_filter(listview) {
		const area = listview.filter_area;
		const box = listview.page.fields_dict[KITCHEN];
		if (!area || !area.filter_list || !box || area.mypos_kitchen_ready) return;
		area.mypos_kitchen_ready = true;

		const saved = area.get(); // bộ lọc trình duyệt đã nhớ, Frappe vừa đặt vào ô
		box.df.options = ["", ...KITCHEN_OPTIONS].join("\n");
		box.set_options();
		// Màn hẹp hơn 1700px: ô chỉ rộng 150px, tên ô bị cắt "Trạng thái pha ..." -> thu nhẹ chữ tên ô, KHÔNG đổi bề rộng (các ô khác không dịch).
		box.$wrapper.append(
			`<style>@media (max-width: 1700px) { .standard-filter-section [data-fieldname="${KITCHEN}"] .placeholder span { font-size: 0.93em; letter-spacing: -0.2px; } }</style>`
		);

		const get = area.get.bind(area);
		area.get = function () {
			const filters = get();
			if (KITCHEN_OPTIONS.includes(box.get_value()) && !filters.some(is_not_return)) filters.push([...NOT_RETURN]);
			return filters;
		};

		const set_standard_filter = area.set_standard_filter.bind(area);
		area.set_standard_filter = function (filters) {
			const in_box = (f) => f[1] === KITCHEN && f[2] === "=" && KITCHEN_OPTIONS.includes(f[3]);
			const outside = filters.filter((f) => f[1] === KITCHEN && !in_box(f)); // để ở nút "Filter"
			const boxed = filters.some(in_box);
			const rest = filters.filter((f) => f[1] !== RETIRED && !outside.includes(f) && !(boxed && is_not_return(f)));
			const out = set_standard_filter(rest);
			return { ...out, promise: out.promise || Promise.resolve(), non_standard_filters: [...(out.non_standard_filters || []), ...outside] };
		};

		const fits_toolbar_box = area.filter_list.fits_toolbar_box.bind(area.filter_list);
		area.filter_list.fits_toolbar_box = (filter, fieldname) =>
			(fieldname !== KITCHEN || KITCHEN_OPTIONS.includes(filter.get_selected_value())) && fits_toolbar_box(filter, fieldname);

		if (!saved.some((f) => f[1] === KITCHEN || f[1] === RETIRED)) return;
		// Đặt lại theo quy tắc mới trước lần tải đầu tiên.
		const ready = area.clear(false).then(() => area.set(saved));
		const before_refresh = listview.before_refresh.bind(listview);
		listview.before_refresh = () => ready.then(before_refresh);
	}

	const original_onload = settings.onload;
	settings.onload = function (listview) {
		original_onload && original_onload.call(this, listview);
		setup_kitchen_filter(listview);
	};
})();
