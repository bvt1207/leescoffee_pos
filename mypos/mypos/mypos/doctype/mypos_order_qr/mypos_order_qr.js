// Hiển thị ảnh QR + nút in cho mã đặt món (MYPOS Order QR).
// 2026-12-19: địa chỉ trong mã QR tính lại MỖI lần xem / in theo địa chỉ trang Desk đang mở (hoặc site_config mypos_public_url),
// không dùng field order_url đã lưu (ẩn trên form, chỉ giữ để tương thích); localhost / 127.0.0.1 / ::1 -> vẫn hiện ảnh QR để xem thử nhưng khóa
// nút "In mã QR"; IP mạng nội bộ -> cảnh báo, vẫn in (docs/rules/order-qr.md §1a).
const MYPOS_QR_METHOD =
	"mypos.mypos.doctype.mypos_order_qr.mypos_order_qr.get_qr_image";

function mypos_qr_fetch(frm) {
	return frappe.call({ method: MYPOS_QR_METHOD, args: { name: frm.doc.name } }).then((r) => r.message || {});
}

function mypos_qr_render(frm, data) {
	const field = frm.get_field("qr_preview");
	if (!field) return;
	const esc = frappe.utils.escape_html;
	const url = esc(data.url || "");
	const warn = data.warning
		? `<div class="${data.can_print ? "text-warning" : "text-danger"}" style="margin-bottom:8px;font-weight:600">${esc(data.warning)}</div>`
		: "";
	const img = !data.url
		? ""
		: data.svg
			? `<div class="mypos-qr-box" style="width:240px;max-width:100%">${data.svg}</div>`
			: `<div class="text-muted">${__("Không sinh được ảnh QR (thiếu thư viện pyqrcode). Dùng URL bên dưới.")}</div>`;
	const off = data.enabled
		? ""
		: `<div class="text-danger" style="margin-bottom:8px">${__("Mã đang tắt: khách quét sẽ không đặt được món.")}</div>`;
	const source = data.source === "config" ? __("(theo cấu hình mypos_public_url)") : __("(theo địa chỉ trang đang mở)");
	const link = url
		? `<div style="margin-top:8px;word-break:break-all"><div class="text-muted small">${__("Địa chỉ được mã hóa vào QR")} ${source}:</div>
<a href="${url}" target="_blank" rel="noopener">${url}</a></div>`
		: "";
	field.$wrapper.html(`${off}${warn}${img}${link}`);
	field.$wrapper.find("svg").css({ width: "100%", height: "auto" });
}

function mypos_qr_print(data) {
	if (!data.can_print) {
		frappe.msgprint({ title: __("Không in được mã QR"), indicator: "red", message: frappe.utils.escape_html(data.warning || "") });
		return;
	}
	const w = window.open("", "_blank");
	if (!w) {
		frappe.msgprint(__("Trình duyệt chặn cửa sổ in. Hãy cho phép popup."));
		return;
	}
	const url = frappe.utils.escape_html(data.url || "");
	const branch = frappe.utils.escape_html(data.branch || "");
	w.document.write(`<!doctype html><html><head><meta charset="utf-8"><title>QR ${branch}</title>
<style>body{font-family:sans-serif;text-align:center;margin:24px}svg{width:70mm;height:70mm}
p{font-size:12px;word-break:break-all}</style></head><body>
<h2>${__("Quét để đặt món")}</h2>${data.svg || ""}<p>${url}</p><p>${branch}</p>
<script>window.onload=function(){window.print();}<\/script></body></html>`);
	w.document.close();
}

frappe.ui.form.on("MYPOS Order QR", {
	refresh(frm) {
		const field = frm.get_field("qr_preview");
		if (frm.is_new()) {
			if (field) field.$wrapper.html(`<div class="text-muted">${__("Lưu để sinh mã QR.")}</div>`);
			return;
		}
		// Field order_url = giá trị đã lưu (có thể là địa chỉ cũ, vd. http://local.com:8002/...) -> ẩn; địa chỉ đúng hiện ở khung QR bên dưới.
		frm.toggle_display("order_url", false);
		// Mỗi lần in / chép: hỏi lại server (địa chỉ hiện tại), không dùng dữ liệu lúc mở form.
		const printBtn = frm.add_custom_button(__("In mã QR"), () => mypos_qr_fetch(frm).then((data) => {
			mypos_qr_render(frm, data);
			mypos_qr_print(data);
		}));
		mypos_qr_fetch(frm).then((data) => {
			mypos_qr_render(frm, data);
			// Địa chỉ localhost / không xác định: khóa nút In (vẫn xem thử được ảnh QR).
			printBtn.prop("disabled", !data.can_print).attr("title", data.can_print ? "" : data.warning || "");
		});
		frm.add_custom_button(__("Sao chép URL"), () => mypos_qr_fetch(frm).then((data) => {
			if (data.url) frappe.utils.copy_to_clipboard(data.url);
			if (data.warning) frappe.show_alert({ message: data.warning, indicator: data.can_print ? "orange" : "red" });
		}));
	},
});
