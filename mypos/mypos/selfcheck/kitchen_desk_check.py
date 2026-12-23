def check_kitchen_desk(cleanup=True):
	"""Kiểm tra POS KITCHEN vào Desk (desk_access = 1) và chặn API bán hàng theo role.

	Chạy trong `bench --site <site> console`: dán cả hàm rồi gọi check_kitchen_desk().
	Tự tạo 3 user tạm (mỗi người đúng 1 role POS, System User, không gán Customer) + 1 user không có role POS, KHÔNG commit;
	cuối hàm rollback + xóa cache roles nên không để lại dữ liệu.
	Gọi API với tham số không hợp lệ: role đúng -> qua kiểm tra quyền rồi lỗi nghiệp vụ (không phải PermissionError);
	KITCHEN -> PermissionError ngay ở _require_sale_role. Không tạo đơn, không mở ca.
	"""
	import json

	import frappe
	from frappe.desk.desktop import get_desktop_page

	from mypos.mypos.api import pos_api as P

	# Dọn dữ liệu thử: QueryDeadlockError (MariaDB 1213 / 1020) -> rollback, chờ 1 giây, thử lại (tối đa 3 lần);
	# thành công -> commit ngay (bản ghi đã xóa không bị rollback lần thử sau cuốn mất). Lỗi khác ném lại cho khối gọi.
	DEADLOCK = getattr(frappe, "QueryDeadlockError", None) or getattr(frappe.exceptions, "QueryDeadlockError", ())

	def retry_deadlock(fn, *args, **kwargs):
		import time as _time

		for attempt in range(3):
			try:
				result = fn(*args, **kwargs)
				frappe.db.commit()
				return result
			except DEADLOCK:
				frappe.db.rollback()
				if attempt == 2:
					raise
				_time.sleep(1)

	ROLES = ("POS CASHIER", "POS KITCHEN", "POS MANAGER")
	SALE_MSG = "không có quyền thực hiện thao tác bán hàng"
	fails = []

	def ok(cond, msg):
		print(("OK   " if cond else "FAIL ") + msg)
		if not cond:
			fails.append(msg)

	def call(fn, *args, **kw):
		"""-> (loại lỗi | None, thông báo)."""
		try:
			fn(*args, **kw)
			return None, ""
		except Exception as e:  # noqa: BLE001
			frappe.clear_messages()
			return type(e).__name__, str(e)

	admin = frappe.session.user
	frappe.set_user("Administrator")
	users = {}
	try:
		print("== 1. desk_access 3 role ==")
		for role in ROLES:
			v = frappe.db.get_value("Role", role, "desk_access")
			print(f"INFO {role}: desk_access = {v}")
			ok(v is not None and int(v) == 1, f"{role} desk_access = 1")

		print("== 2. User tạm ==")
		for role in ROLES:
			email = f"zz.test.{role.lower().replace(' ', '.')}@example.com"
			if frappe.db.exists("User", email):
				frappe.delete_doc("User", email, force=1, ignore_permissions=True)
			frappe.get_doc({
				"doctype": "User", "email": email, "first_name": f"ZZTEST {role}",
				"user_type": "System User", "send_welcome_email": 0, "enabled": 1,
				"roles": [{"role": role}],
			}).insert(ignore_permissions=True)
			users[role] = email
			ut = frappe.db.get_value("User", email, "user_type")
			pos_roles = [r for r in frappe.get_roles(email) if r.startswith("POS ")]
			print(f"INFO {email}: user_type = {ut}, roles = {pos_roles}")
			ok(ut == "System User", f"{role}: user_type = System User (vào được /desk)")

		print("== 3. KITCHEN vào workspace MYPOS Kitchen ==")
		k = users["POS KITCHEN"]
		frappe.set_user(k)
		try:
			err, msg = call(get_desktop_page, json.dumps({"name": "MYPOS Kitchen", "title": "MYPOS Kitchen"}))
			ok(err is None, f"get_desktop_page('MYPOS Kitchen') bằng {k} thành công" + (f" — lỗi {err}: {msg}" if err else ""))
			cfg_err, cfg_msg = call(P.get_pos_config)
			if cfg_err:
				# Từ 2026-11-25 (quy tắc D1, docs/rules/realtime.md §4): user CHỈ có POS KITCHEN mà chưa thuộc POS Profile đang bật nào
				# -> get_pos_config báo lỗi rõ (không lộ đơn chi nhánh khác). User tạm ở đây không thuộc profile nào -> đúng thiết kế.
				ok(cfg_err == "ValidationError" and "chưa thuộc POS Profile" in cfg_msg,
					f"get_pos_config: KITCHEN chưa thuộc POS Profile -> báo lỗi rõ ({cfg_err}: {cfg_msg[:90]})")
			else:
				nav = P.get_pos_config().get("nav")
				ok(nav == ["kitchen"], f"get_pos_config nav = {nav} (bấm POS -> /pos/kitchen)")
		finally:
			frappe.set_user("Administrator")

		print("== 4. API bán hàng theo role ==")
		cases = [
			("create_draft_order", P.create_draft_order, ([], "Take Away")),
			("pay_cash", P.pay_cash, ("ZZTEST-KHONG-CO",)),
			("cancel_draft_order", P.cancel_draft_order, ("ZZTEST-KHONG-CO",)),
		]
		for role in ROLES:
			u = users[role]
			frappe.set_user(u)
			try:
				for name, fn, args in cases:
					err, msg = call(fn, *args)
					blocked = err == "PermissionError" and SALE_MSG in msg
					if role == "POS KITCHEN":
						ok(blocked, f"KITCHEN gọi {name} -> bị chặn ({err}: {msg[:80]})")
					else:
						ok(not blocked, f"{role.split()[1]} gọi {name} -> qua kiểm tra quyền (lỗi nghiệp vụ mong đợi: {err}: {msg[:60]})")
			finally:
				frappe.set_user("Administrator")

		print("== 5. M1 (2026-12-23): cổng role của API đọc / khách hàng ==")
		from mypos.mypos.doctype.pos_invoice_hooks.pos_invoice_hooks import get_status_board_orders

		NO_POS = "KHÔNG ROLE POS"
		email = "zz.test.no.pos.role@example.com"
		if frappe.db.exists("User", email):
			frappe.delete_doc("User", email, force=1, ignore_permissions=True)
		frappe.get_doc({
			"doctype": "User", "email": email, "first_name": "ZZTEST NO POS", "user_type": "System User",
			"send_welcome_email": 0, "enabled": 1, "roles": [{"role": "Stock User"}],
		}).insert(ignore_permissions=True)
		users[NO_POS] = email
		ANY_POS, SALE = set(ROLES), {"POS CASHIER", "POS MANAGER"}
		gate_cases = [
			("get_pos_config", P.get_pos_config, (), ANY_POS),
			("get_menu_items", P.get_menu_items, (), ANY_POS),
			("get_status_board", P.get_status_board, (), ANY_POS),
			("get_status_board_orders", get_status_board_orders, (), ANY_POS),
			("get_buzzers", P.get_buzzers, (), SALE),
			("search_customers", P.search_customers, ("ZZTEST-KHONG-CO",), SALE),
			("get_customer_loyalty", P.get_customer_loyalty, ("ZZTEST-KHONG-CO",), SALE),
			("create_customer", P.create_customer, ("",), SALE),
			("preview_pricing", P.preview_pricing, ([],), SALE),
		]
		for role, u in users.items():
			frappe.set_user(u)
			try:
				for name, fn, args, allowed in gate_cases:
					err, msg = call(fn, *args)
					blocked = err == "PermissionError" and (SALE_MSG in msg or "chưa được gán role POS" in msg)
					want = role not in allowed
					ok(blocked == want, f"{role} gọi {name} -> {'bị chặn' if want else 'qua cổng role'} ({err}: {msg[:60]})")
			finally:
				frappe.set_user("Administrator")
	finally:
		frappe.set_user("Administrator")
		frappe.db.rollback()
		for u in users.values():
			frappe.clear_cache(user=u)
		if cleanup:
			left = [u for u in users.values() if frappe.db.exists("User", u)]
			for u in left:
				retry_deadlock(frappe.delete_doc, "User", u, force=1, ignore_permissions=True)
			if left:
				frappe.db.commit()
				print(f"WARN có commit ngầm, đã xóa user tạm: {left}")
			else:
				print("Đã rollback: không còn user tạm")
		frappe.set_user(admin)

	print("== KẾT QUẢ:", "PASS" if not fails else f"FAIL ({len(fails)})", "==")
	return fails
