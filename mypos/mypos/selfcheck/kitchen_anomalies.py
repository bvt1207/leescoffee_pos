def list_kitchen_anomalies(days=90, limit=500):
	"""CHỈ ĐỌC — liệt kê POS Invoice (đơn bán đã submit / đã hủy) có trạng thái pha chế bất thường để xem tay (2026-12-07).

	    bench --site <site> execute mypos.selfcheck.kitchen_anomalies.list_kitchen_anomalies
	    bench --site <site> execute mypos.selfcheck.kitchen_anomalies.list_kitchen_anomalies --kwargs "{'days': 365}"

	Không sửa dữ liệu, không commit. Không nằm trong check_everything (không phải test PASS / FAIL).
	Quy tắc so (docs/rules/roles.md §2f, pos_invoice_hooks.md §2.1):
	  K1 đơn bán đã thanh toán, chưa trả toàn bộ, trạng thái pha chế trống;
	  K2 "Đã làm" mà không có giờ "Đã làm" (kitchen_done_at);
	  K3 trạng thái kết thúc (Đã hoàn thành / Khách không nhận / Không thực hiện được / Đã trả hàng) thiếu người hoặc giờ kết thúc;
	  K4 "Khách không nhận" / "Không thực hiện được" thiếu lý do (kitchen_outcome_reason);
	  K5 "Khách không nhận" mà chưa từng "Đã làm" (không có kitchen_done_at) — quy tắc mới chỉ cho từ "Đã làm";
	  K6 "Đã hoàn thành" mà chưa từng "Đã làm" (dấu hiệu nhảy cách bước / sửa tay);
	  K7 "Đã trả hàng" nhưng custom_return_state khác "Đã trả toàn bộ";
	  K8 custom_return_state "Đã trả toàn bộ" nhưng trạng thái pha chế chưa kết thúc;
	  K9 đơn đã hủy (docstatus 2) sau khi thanh toán mà không có lý do hủy (custom_cancel_reason) — hủy ngoài MYPOS trước 2026-12-07.
	Trả {"rows": [...], "counts": {mã: số}}.
	"""
	import frappe
	from frappe.utils import add_days, cint, nowdate

	since = add_days(nowdate(), -cint(days))
	fields = ("name", "pos_profile", "docstatus", "status", "payment_status", "custom_kitchen_status", "kitchen_done_at",
		"kitchen_completed_by", "kitchen_completed_at", "kitchen_outcome_reason", "custom_return_state", "custom_cancel_reason", "creation")
	cols = [f for f in fields if f in ("name", "docstatus", "status", "creation") or frappe.db.has_column("POS Invoice", f)]
	rows = frappe.get_all(
		"POS Invoice",
		filters={"is_return": 0, "docstatus": ["in", [1, 2]], "posting_date": [">=", since]},
		fields=cols,
		order_by="creation desc",
		limit=cint(limit),
	)
	terminal = ("Đã hoàn thành", "Khách không nhận", "Không thực hiện được", "Đã trả hàng")
	out, counts = [], {}

	def hit(code, r, note):
		out.append({"code": code, "invoice": r.name, "pos_profile": r.get("pos_profile"), "docstatus": r.docstatus,
			"status": r.status, "kitchen": r.get("custom_kitchen_status") or "", "note": note})
		counts[code] = counts.get(code, 0) + 1

	for r in rows:
		ks = r.get("custom_kitchen_status") or ""
		full = r.get("custom_return_state") == "Đã trả toàn bộ"
		if r.docstatus == 2:
			if r.get("payment_status") == "Hủy" and not r.get("custom_cancel_reason") and r.status == "Cancelled":
				hit("K9", r, "đã hủy, không có lý do hủy")
			continue
		if r.status not in ("Paid", "Credit Note Issued", "Consolidated"):
			continue
		if not ks and not full:
			hit("K1", r, "trạng thái pha chế trống")
		if ks == "Đã làm" and not r.get("kitchen_done_at"):
			hit("K2", r, "thiếu giờ Đã làm")
		if ks in terminal and not (r.get("kitchen_completed_by") and r.get("kitchen_completed_at")):
			hit("K3", r, "thiếu người / giờ kết thúc")
		if ks in ("Khách không nhận", "Không thực hiện được") and not r.get("kitchen_outcome_reason"):
			hit("K4", r, "thiếu lý do")
		if ks == "Khách không nhận" and not r.get("kitchen_done_at"):
			hit("K5", r, "Khách không nhận khi chưa từng Đã làm")
		if ks == "Đã hoàn thành" and not r.get("kitchen_done_at"):
			hit("K6", r, "Đã hoàn thành khi chưa từng Đã làm")
		if ks == "Đã trả hàng" and not full:
			hit("K7", r, f"custom_return_state = {r.get('custom_return_state') or '(trống)'}")
		if full and ks not in terminal:
			hit("K8", r, "trả toàn bộ nhưng pha chế chưa kết thúc")

	print(f"== Đơn có trạng thái pha chế bất thường ({len(rows)} đơn đã xét, từ {since}; chỉ đọc) ==")
	for o in out:
		print(f"{o['code']}  {o['invoice']}  [{o['pos_profile']}]  docstatus={o['docstatus']} status={o['status']}  "
			f"pha chế={o['kitchen'] or '(trống)'}  — {o['note']}")
	print("Tổng theo mã:", counts or "không có")
	return {"rows": out, "counts": counts}
