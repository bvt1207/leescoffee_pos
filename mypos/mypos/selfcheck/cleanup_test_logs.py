def zz_cleanup_test_logs(apply=0):
	"""Dọn dữ liệu PHỤ do selfcheck để lại sau khi quán thử ZZTEST-* đã bị drop (2026-12-15).

	    bench --site <site> execute mypos.selfcheck.cleanup_test_logs.zz_cleanup_test_logs                     # xem trước (chỉ đọc)
	    bench --site <site> execute mypos.selfcheck.cleanup_test_logs.zz_cleanup_test_logs --kwargs "{'apply': 1}"

	Chỉ xóa bản ghi chắc chắn của test:
	  - Customer tên "ZZTEST%" không còn chứng từ (POS / Sales Invoice, Loyalty Point Entry) + Contact / Address chỉ gắn khách đó
	  - Error Log có chữ "ZZTEST" (tiêu đề / nội dung)
	  - Comment, Version, Notification Log trỏ tới POS Invoice / Sales Invoice / POS Opening Entry / POS Closing Entry / POS Invoice Merge Log
	    KHÔNG còn tồn tại (đơn thử đã xóa khi drop quán), và Notification Log có chữ "ZZTEST"
	  - Deleted Document (thùng rác của frappe.delete_doc) có chữ "ZZTEST"
	Không đụng dữ liệu thật: bản ghi trỏ tới chứng từ còn tồn tại giữ nguyên.
	"""
	import frappe

	frappe.set_user("Administrator")
	apply = int(apply or 0)
	ref_doctypes = ("POS Invoice", "Sales Invoice", "POS Opening Entry", "POS Closing Entry", "POS Invoice Merge Log")
	report = {}

	def orphan_names(doctype, dt_field, name_field):
		names = []
		for dt in ref_doctypes:
			table = f"tab{dt}"
			names += frappe.db.sql(
				f"""SELECT x.name FROM `tab{doctype}` x LEFT JOIN `{table}` d ON d.name = x.`{name_field}`
				WHERE x.`{dt_field}` = %s AND IFNULL(x.`{name_field}`, '') != '' AND d.name IS NULL""",
				(dt,), pluck=True)
		return names

	plan = {
		"Error Log": frappe.db.sql("SELECT name FROM `tabError Log` WHERE error LIKE %s OR method LIKE %s", ("%ZZTEST%", "%ZZTEST%"), pluck=True),
		"Comment": orphan_names("Comment", "reference_doctype", "reference_name"),
		"Version": orphan_names("Version", "ref_doctype", "docname"),
		"Notification Log": sorted(set(orphan_names("Notification Log", "document_type", "document_name") + frappe.db.sql(
			"SELECT name FROM `tabNotification Log` WHERE subject LIKE %s", ("%ZZTEST%",), pluck=True))),
		"Deleted Document": frappe.db.sql("SELECT name FROM `tabDeleted Document` WHERE data LIKE %s OR deleted_name LIKE %s",
			("%ZZTEST%", "ZZTEST%"), pluck=True),
	}
	customers = []
	for c in frappe.get_all("Customer", filters={"customer_name": ["like", "ZZTEST%"]}, pluck="name"):
		used = any(frappe.db.exists(dt, {"customer": c}) for dt in ("POS Invoice", "Sales Invoice", "Loyalty Point Entry"))
		if not used:
			customers.append(c)
	plan["Customer"] = customers

	for dt, names in plan.items():
		report[dt] = len(names)
		print(f"{dt}: {len(names)}" + (f" — vd {names[:3]}" if names else ""))
	if not apply:
		print("XEM TRƯỚC: chưa xóa gì. Chạy lại với {'apply': 1} để xóa.")
		return report

	for dt in ("Error Log", "Comment", "Version", "Notification Log", "Deleted Document"):
		names = plan[dt]
		for i in range(0, len(names), 500):
			frappe.db.delete(dt, {"name": ["in", names[i:i + 500]]})
		frappe.db.commit()
	for c in customers:
		try:
			for link_dt in ("Contact", "Address"):
				for parent in frappe.get_all("Dynamic Link", filters={"link_doctype": "Customer", "link_name": c, "parenttype": link_dt},
						pluck="parent"):
					others = frappe.db.count("Dynamic Link", {"parent": parent, "parenttype": link_dt, "link_name": ["!=", c]})
					if not others:
						frappe.delete_doc(link_dt, parent, force=1, ignore_permissions=True, delete_permanently=True)
			frappe.delete_doc("Customer", c, force=1, ignore_permissions=True, delete_permanently=True)
			frappe.db.commit()
		except Exception as ex:  # noqa: BLE001
			frappe.db.rollback()
			print(f"WARN không xóa được Customer {c}: {str(ex)[:150]}")
	# delete_doc của Customer vừa xóa không để lại Deleted Document (delete_permanently); dọn lần cuối phòng sót.
	frappe.db.delete("Deleted Document", {"deleted_name": ["like", "ZZTEST%"]})
	frappe.db.commit()
	print("ĐÃ XÓA.")
	return report
