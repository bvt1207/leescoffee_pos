def check_chaos_perms():
	"""Test "phá" nhóm D — quyền và dữ liệu (2026-12-09).

	    bench --site <site> execute mypos.selfcheck.chaos_perms.check_chaos_perms

	D19 ma trận vai trò x endpoint whitelisted (gọi qua frappe.handler.execute_cmd như HTTP): CASHIER, KITCHEN, MANAGER, System Manager,
	    Administrator, nhân viên Desk không có role POS (Accounts User), Website User, Guest. Chấm "qua cổng quyền" / "bị chặn" so với
	    bảng quyền docs/rules/roles.md §7-§8 (CHÚ Ý: chỉ chấm cổng quyền; tham số giả -> lỗi nghiệp vụ sau cổng = "qua cổng").
	D20 sửa thẳng qua REST (frappe.client.*) dưới quyền thu ngân: giảm giá / giá dòng / POS Profile trên đơn nháp; grand_total,
	    paid_amount, custom_kitchen_status, pos_profile, owner trên đơn đã thanh toán; tạo + submit POS Invoice không qua API MYPOS.
	D21 hủy đơn đã thanh toán song song đổi trạng thái pha chế; 2 pha chế cùng bấm "Đã làm".
	D22 chuỗi bất thường: ghi chú / lý do / tên khách rất dài, emoji, tổ hợp tiếng Việt, HTML / script, dấu nháy / SQL.
	D23 làm tròn VND: giá lẻ + CTKM %, nhiều dòng; thanh toán = rounded_total; khớp phiếu đóng ca.
	D24 quanh 00:00: đơn nháp tạo hôm qua 23:59, thu tiền hôm nay; đơn vào phiếu đóng ca nào.
	"""
	import traceback
	import unicodedata

	import frappe
	from frappe.utils import add_days, flt, nowdate

	from mypos.mypos.api import pos_api as P
	from mypos.selfcheck.chaos_common import Ctx, err_text

	c = Ctx("D (quyền & dữ liệu)")

	frappe.set_user("Administrator")
	try:
		A = c.shop("A")
		B = c.shop("B")
		c.mkuser("CA", ["POS CASHIER"], ["A"])
		c.mkuser("KA", ["POS KITCHEN"], ["A"])
		c.mkuser("KA2", ["POS KITCHEN"], ["A"])
		c.mkuser("MA", ["POS MANAGER"], ["A"])
		c.mkuser("SM", ["System Manager"])
		c.mkuser("DESK", ["Accounts User"])
		c.mkuser("WEB", [], user_type="Website User")
		c.mkuser("CB", ["POS CASHIER"], ["B"])
		shift_a, e = c.open_shift("CA", "A")
		if e:
			raise e
		paid_a = c.sell("CA", "A", done=False)
		draft_a = c.draft("CA", "A")[0]["invoice_name"]

		print("== D19. Ma trận vai trò x endpoint ==")
		ROLES = ["CA", "KA", "MA", "SM", "Administrator", "DESK", "WEB", "Guest"]
		SALE = {"CA", "MA", "SM", "Administrator"}
		POS = SALE | {"KA"}
		MGR = {"MA", "SM", "Administrator"}
		NOPE = "ZZTEST-KHONG-CO-DON"
		rid = "zztest-" + frappe.generate_hash(length=12)
		c.qr_for("A")
		qr_name = A["qr_name"]
		api = "mypos.mypos.api."
		ENDPOINTS = [
			(api + "pos_api.get_pos_config", {}, POS),
			(api + "pos_api.get_menu_items", {}, POS),
			(api + "pos_api.get_buzzers", {}, SALE),
			(api + "pos_api.search_customers", {"query": "09"}, SALE),
			(api + "pos_api.get_customer_loyalty", {"customer": A["walk_in"]}, SALE),
			(api + "pos_api.create_customer", {"customer_name": ""}, SALE),
			(api + "pos_api.create_draft_order", {"items": [], "order_type": "Take Away"}, SALE),
			(api + "pos_api.preview_pricing", {"items": []}, SALE),
			(api + "pos_api.get_orders", {}, SALE),
			(api + "pos_api.get_orders_shift", {}, SALE),
			(api + "pos_api.get_orders_summary", {}, SALE),
			(api + "pos_api.get_pos_changes", {}, POS),
			(api + "pos_api.get_stock_availability", {}, SALE),
			(api + "pos_api.get_order_detail", {"invoice_name": NOPE}, POS),
			(api + "pos_api.pay_cash", {"invoice_name": NOPE}, SALE),
			(api + "pos_api.cancel_draft_order", {"invoice_name": NOPE, "reason": "Đặt nhầm"}, SALE),
			(api + "pos_api.cancel_paid_order", {"invoice_name": NOPE, "reason": "Đặt nhầm"}, MGR),
			(api + "pos_api.generate_qr", {"invoice_name": NOPE}, SALE),
			(api + "pos_api.get_serve_queue", {}, SALE),
			(api + "pos_api.get_status_board", {}, POS),
			(api + "pos_api.get_kitchen_orders", {}, POS),
			(api + "pos_api.set_kitchen_status", {"invoice_name": NOPE, "status": "Đã làm"}, POS),
			(api + "pos_api.resolve_open_order", {"invoice_name": NOPE, "outcome": "Không thực hiện được"}, SALE),
			(api + "return_api.get_return_options", {"invoice_name": NOPE}, SALE),
			(api + "return_api.preview_return", {"invoice_name": NOPE, "items": []}, SALE),
			(api + "return_api.return_order", {"invoice_name": NOPE, "items": [], "reason": "x", "request_id": rid}, SALE),
			(api + "return_api.mark_return_printed", {"return_name": NOPE}, SALE),
			(api + "customer_display_api.get_customer_display_config", {}, SALE),
			(api + "customer_display_api.get_customer_display_state", {}, SALE),
			(api + "customer_display_api.set_customer_display", {"phase": "idle"}, SALE),
			(api + "order_status_api.get_order_status_config", {}, POS),
			(api + "order_status_api.get_order_status_changes", {}, POS),
			(api + "order_status_api.get_order_status_board", {}, POS),
			("mypos.mypos.doctype.pos_invoice_hooks.pos_invoice_hooks.get_status_board_orders", {}, POS),
			("mypos.mypos.doctype.mypos_order_qr.mypos_order_qr.get_qr_image", {"name": qr_name}, SALE),
			("mypos.mypos.doctype.sepay.sepay.generate_qr_for_invoice", {"invoice_name": NOPE}, set()),
			# Hai hàm phụ của report: kết quả đã lọc theo quyền / User Permission của chính người gọi -> mọi user đăng nhập.
			("mypos.mypos.report.pos_shift_report.pos_shift_report.cashier_options", {}, set(ROLES) - {"Guest"}),
			("mypos.mypos.report.branch_stock_projected_qty.branch_stock_projected_qty.get_allowed_warehouses", {}, set(ROLES) - {"Guest"}),
		]
		matrix, wrong = {}, []
		for cmd, args, allowed in ENDPOINTS:
			short = cmd.rsplit(".", 1)[-1]
			for role in ROLES:
				res, e = c.call_api(role, cmd, args)
				gate_denied = isinstance(e, frappe.PermissionError) and not isinstance(e, frappe.DoesNotExistError)
				passed = not gate_denied
				matrix[(short, role)] = "QUA" if passed else "chặn"
				if passed != (role in allowed):
					leak = ""
					if passed and res is not None:
						leak = f" trả {type(res).__name__}" + (f"[{len(res)}]" if hasattr(res, "__len__") else "")
					wrong.append(f"{short} x {role}: {'QUA cổng (lẽ ra chặn)' if passed else 'BỊ CHẶN (lẽ ra được)'}{leak}"
						+ (f" ({err_text(e)[:90]})" if e and not passed else ""))
		header = "endpoint".ljust(30) + "".join(r[:6].ljust(7) for r in ROLES)
		print("   " + header)
		for cmd, _a, _al in ENDPOINTS:
			short = cmd.rsplit(".", 1)[-1]
			print("   " + short[:29].ljust(30) + "".join(matrix[(short, r)].ljust(7) for r in ROLES))
		# M1 (cổng role của API) — chủ dự án chọn "không làm đợt này" (2026-12-10): ô lệch chỉ ghi INFO, xem docs/rules/roles.md (Rủi ro đã biết).
		for w in wrong:
			c.note(f"D19 [không làm đợt này — M1] {w.split(':')[0]}", w.split(":", 1)[1].strip())
		c.note("D19", f"ma trận: {len(ENDPOINTS) * len(ROLES) - len(wrong)}/{len(ENDPOINTS) * len(ROLES)} ô khớp bảng quyền đề xuất "
			f"({len(wrong)} ô lệch — không làm đợt này, M1)")
		leak, e = c.call_api("WEB", api + "pos_api.search_customers", {"query": "0"})
		c.note(f"D19b [không làm đợt này — M1]", f"Website User gọi search_customers: {('trả ' + str(len(leak)) + ' khách') if leak is not None else err_text(e)}")
		leak, e = c.call_api("WEB", "mypos.mypos.doctype.pos_invoice_hooks.pos_invoice_hooks.get_status_board_orders", {})
		c.note(f"D19c [không làm đợt này — M1]", f"Website User gọi get_status_board_orders: {('trả ' + str(len(leak)) + ' đơn') if leak is not None else err_text(e)}")

		print("== D20. Sửa thẳng qua REST (frappe.client.*) dưới quyền thu ngân ==")
		base_total = flt(frappe.db.get_value("POS Invoice", draft_a, "grand_total"))
		_r, e = c.call_api("CA", "frappe.client.set_value", {"doctype": "POS Invoice", "name": draft_a,
			"fieldname": "additional_discount_percentage", "value": 100})
		gt = flt(frappe.db.get_value("POS Invoice", draft_a, "grand_total"))
		c.ok("D20a thu ngân đặt giảm 100% trên đơn nháp qua REST -> không làm giảm tổng", gt == base_total,
			f"grand_total {base_total} -> {gt} ({err_text(e)})")
		row = frappe.get_all("POS Invoice Item", filters={"parent": draft_a}, pluck="name")[0]
		_r, e = c.call_api("CA", "frappe.client.set_value", {"doctype": "POS Invoice Item", "name": row, "fieldname": "rate", "value": 1})
		gt2 = flt(frappe.db.get_value("POS Invoice", draft_a, "grand_total"))
		c.note(f"D20b", f"thu ngân sửa đơn giá dòng = 1 qua REST (đơn nháp): tổng {base_total} -> {gt2} — sửa được; chặn ở bước thu tiền (Q9, D20d)")
		_r, e = c.call_api("CA", "frappe.client.set_value", {"doctype": "POS Invoice", "name": draft_a, "fieldname": "pos_profile",
			"value": B["pos_profile"]})
		c.ok("D20c thu ngân A chuyển đơn nháp sang POS Profile B qua REST -> chặn",
			frappe.db.get_value("POS Invoice", draft_a, "pos_profile") == A["pos_profile"], err_text(e))
		pay, e = c.pay_cash("CA", draft_a)
		c.ok("D20d Q9: thu tiền đơn đã bị sửa giá qua REST -> CHẶN, báo lỗi tiếng Việt (giá khác bảng giá)",
			pay is None and e is not None and "bảng giá" in str(e) and frappe.db.get_value("POS Invoice", draft_a, "docstatus") == 0,
			f"{pay} {err_text(e)}")
		c.as_user("MA", P.cancel_draft_order, draft_a, 0, "Đặt nhầm", None)
		for field, value in (("grand_total", 1), ("paid_amount", 1), ("custom_kitchen_status", "Đã hoàn thành"), ("pos_profile", B["pos_profile"]),
				("owner", c.uid("CB")), ("redeemed_points", 999)):
			before = frappe.db.get_value("POS Invoice", paid_a, field)
			_r, e = c.call_api("CA", "frappe.client.set_value", {"doctype": "POS Invoice", "name": paid_a, "fieldname": field, "value": value})
			after = frappe.db.get_value("POS Invoice", paid_a, field)
			c.ok(f"D20e đơn đã thanh toán: sửa {field} qua REST -> chặn", after == before, f"{before} -> {after} ({err_text(e)})")
		cash_acc = frappe.db.get_value("Mode of Payment Account", {"parent": A["mop_cash"], "company": A["company"]}, "default_account")
		doc = {"doctype": "POS Invoice", "pos_profile": A["pos_profile"], "company": A["company"], "customer": A["walk_in"], "is_pos": 1,
			"selling_price_list": A["price_list"], "set_warehouse": frappe.db.get_value("POS Profile", A["pos_profile"], "warehouse"),
			"items": [{"item_code": A["item"], "qty": 1, "rate": 1, "price_list_rate": 1, "discount_percentage": 0}],
			"payments": [{"mode_of_payment": A["mop_cash"], "amount": 1, "account": cash_acc}], "ignore_pricing_rule": 1}
		ins, e = c.call_api("CA", "frappe.client.insert", {"doc": doc})
		sub = None
		if ins:
			sub, e = c.call_api("CA", "frappe.client.submit", {"doc": frappe.get_doc("POS Invoice", ins["name"]).as_dict()})
		gt3 = frappe.db.get_value("POS Invoice", ins["name"], ["docstatus", "grand_total", "order_channel"], as_dict=True) if ins else None
		c.note(f"D20f [không làm đợt này — H2]", f"thu ngân tạo + submit POS Invoice thẳng qua REST (giá 1đ): {gt3} ({err_text(e)})")
		if gt3 and gt3.docstatus == 1:
			c.finish_kitchen(ins["name"])

		print("== D21. Đồng thời: hủy / pha chế ==")
		o = c.sell("CA", "A", done=False, items=[{"item_code": A["item_options"], "qty": 1, "options": []}])
		out = c.parallel([("cancel", "MA", lambda: P.cancel_paid_order(o, "Khách đổi ý", None)),
			("kitchen", "KA", lambda: P.set_kitchen_status(o, "Đã làm"))])
		row = frappe.db.get_value("POS Invoice", o, ["docstatus", "custom_kitchen_status", "payment_status"], as_dict=True)
		both = all(v[0] == "ok" for v in out.values())
		c.ok("D21a hủy đơn song song 'Đã làm': không cả hai cùng thành công, trạng thái cuối nhất quán",
			not both and ((row.docstatus == 2 and row.custom_kitchen_status in ("", "Chưa làm")) or (row.docstatus == 1 and row.custom_kitchen_status == "Đã làm")),
			f"{row} / {[(k, v[0], err_text(v[1]) if v[0] != 'ok' else '') for k, v in out.items()]}")
		o2 = c.sell("CA", "A", done=False, items=[{"item_code": A["item_options"], "qty": 1, "options": []}])
		out = c.parallel([("k1", "KA", lambda: P.set_kitchen_status(o2, "Đã làm")), ("k2", "KA2", lambda: P.set_kitchen_status(o2, "Đã làm"))])
		oks = [k for k, v in out.items() if v[0] == "ok"]
		by = frappe.db.get_value("POS Invoice", o2, "kitchen_done_by")
		c.ok("D21b 2 pha chế cùng bấm 'Đã làm': đúng 1 thành công", len(oks) == 1,
			f"{oks}, kitchen_done_by={by}; {[(k, err_text(v[1])) for k, v in out.items() if v[0] != 'ok']}")
		for n in (o, o2):
			if frappe.db.get_value("POS Invoice", n, "docstatus") == 1:
				c.finish_kitchen(n)

		print("== D22. Chuỗi bất thường ==")
		combining = unicodedata.normalize("NFD", "Nguyễn Thị Ánh Tuyết")
		nasty = f"<script>alert('x')</script><img src=x onerror=alert(1)> '; DROP TABLE `tabPOS Invoice`; -- 😀☕ {combining} " + "ầ" * 600
		r, e = c.draft("CA", "A", order_note=nasty)
		note = frappe.db.get_value("POS Invoice", (r or {}).get("invoice_name"), "order_note") if r else ""
		c.ok("D22a ghi chú độc hại: tạo được, không còn <script / onerror, ≤ 500 ký tự",
			r is not None and "<script" not in (note or "").lower() and "onerror" not in (note or "").lower() and len(note or "") <= 500,
			f"{err_text(e)} / {len(note or '')} ký tự: {(note or '')[:80]!r}")
		if r:
			_x, e = c.as_user("CA", P.cancel_draft_order, r["invoice_name"], 0, "Khác", nasty[:300])
			cm = frappe.get_all("Comment", filters={"reference_doctype": "POS Invoice", "reference_name": r["invoice_name"]}, pluck="content")
			reason = frappe.db.get_value("POS Invoice", r["invoice_name"], "custom_cancel_reason") or ""
			bad = [x for x in cm + [reason] if "<script" in (x or "").lower() or "onerror" in (x or "").lower()]
			c.ok("D22b lý do hủy có HTML -> Comment / custom_cancel_reason không còn script / onerror", e is None and not bad,
				f"{err_text(e)} / {[b[:80] for b in bad]}")
		cust, e = c.as_user("CA", P.create_customer, "ZZTEST CHAOS " + "Ư" * 300, "09" + frappe.generate_hash(length=8).translate(str.maketrans("abcdef", "123456")))
		c.ok("D22c tên khách 300 ký tự -> lỗi rõ ràng (không lỗi SQL thô) hoặc cắt ngắn",
			(cust is not None) or (e is not None and "Data too long" not in str(e) and "1406" not in str(e)), err_text(e))
		for q in ("%", "%' OR 1=1 -- ", "_", "\\"):
			res, e = c.as_user("CA", P.search_customers, q)
			c.ok(f"D22d search_customers({q!r}) không lỗi SQL", e is None, err_text(e))
			if q == "%":
				c.note("D22d'", f"query '%' trả {len(res or [])} khách (ký tự đại diện LIKE không được escape)")
		r, e = c.draft("CA", "A", items=[{"item_code": A["item"], "qty": 1, "options": [{"group": "<script>", "value": "x' OR 1=1"}]}])
		c.ok("D22e options rác / HTML -> lỗi kiểm tra tùy chọn (không 500)", e is not None and isinstance(e, frappe.ValidationError), err_text(e))
		for qty in ("nan", "inf", "1e400"):
			r, e = c.draft("CA", "A", items=[{"item_code": A["item"], "qty": qty, "options": []}])
			c.ok(f"D22f /pos qty {qty!r} -> lỗi kiểm tra rõ ràng", e is not None and isinstance(e, frappe.ValidationError), err_text(e) if e else
				f"TẠO được đơn {r and r.get('invoice_name')} tổng {r and r.get('amount')}")
			if r:
				c.as_user("CA", P.cancel_draft_order, r["invoice_name"], 0, "Đặt nhầm", None)
		r, e = c.draft("CA", "A", items=[{"item_code": A["item"], "qty": 10 ** 9, "options": []}])
		c.ok("D22g /pos qty 1.000.000.000 món không tồn -> chặn (giới hạn số lượng)", e is not None,
			f"TẠO được đơn {r and r.get('invoice_name')} tổng {r and r.get('amount')}" if r else err_text(e))
		if r:
			c.as_user("CA", P.cancel_draft_order, r["invoice_name"], 0, "Đặt nhầm", None)
		r, e = c.draft("CA", "A", items=[{"item_code": A["item"], "qty": 0.5, "options": []}])
		c.ok("D22h /pos qty 0.5 (món đơn vị 'Nos') -> chặn", e is not None, f"TẠO được {r and r.get('invoice_name')}" if r else err_text(e))
		if r:
			c.as_user("CA", P.cancel_draft_order, r["invoice_name"], 0, "Đặt nhầm", None)

		print("== D23. Làm tròn VND ==")
		ip = frappe.db.get_value("Item Price", {"item_code": A["item_promo"], "price_list": A["price_list"]})
		frappe.db.set_value("Item Price", ip, "price_list_rate", 33333)
		frappe.db.commit()
		r, e = c.draft("CA", "A", items=[{"item_code": A["item_promo"], "qty": 3, "options": []},
			{"item_code": A["item"], "qty": 1, "options": []}])
		if e:
			c.ok("D23 tạo đơn giá lẻ", False, err_text(e))
		else:
			n = r["invoice_name"]
			d = frappe.db.get_value("POS Invoice", n, ["grand_total", "rounded_total", "rounding_adjustment", "net_total"], as_dict=True)
			c.note("D23a", f"33.333 x3 (-5%) + 30.000: {d}")
			pay, e = c.pay_cash("CA", n)
			pr = frappe.get_all("Sales Invoice Payment", filters={"parent": n}, pluck="amount")
			c.ok("D23a tiền thu = rounded_total, số nguyên đồng", pay and flt(sum(pr)) == flt(d.rounded_total or d.grand_total)
				and flt(sum(pr)) == int(flt(sum(pr))), f"{pr} vs {d}")
			c.finish_kitchen(n)
		frappe.db.set_value("Item Price", ip, "price_list_rate", 39000)
		frappe.db.commit()

		print("== D25. Giá lấy ở server (câu 9) ==")
		ip = frappe.db.get_value("Item Price", {"item_code": A["item"], "price_list": A["price_list"]})
		r, e = c.draft("CA", "A", items=[{"item_code": A["item"], "qty": 1, "options": [], "rate": 1, "price_list_rate": 1,
			"discount_percentage": 100, "amount": 1}])
		c.ok("D25a create_draft_order: client gửi rate / price_list_rate / discount / amount -> bị bỏ qua, giá theo Item Price (30.000)",
			r and flt(r["amount"]) == 30000, str(r and r.get("amount")) + " " + err_text(e))
		pv, e = c.as_user("CA", P.preview_pricing, frappe.as_json([{"item_code": A["item"], "qty": 1, "options": [], "rate": 1}]), None,
			A["price_list"])
		c.ok("D25b preview_pricing: client gửi rate -> bị bỏ qua", pv and flt(pv.get("grand_total")) == 30000, str(pv and pv.get("grand_total")))
		frappe.db.set_value("Item Price", ip, "price_list_rate", 32000)
		frappe.db.commit()
		r2, e = c.draft("CA", "A")
		c.ok("D25c đổi Item Price -> đơn tạo sau dùng giá mới (32.000)", r2 and flt(r2["amount"]) == 32000, str(r2 and r2.get("amount")))
		if r:
			_p, e = c.pay_cash("CA", r["invoice_name"])
			c.ok("D25d Q9: đơn nháp tạo lúc giá 30.000, thu tiền SAU khi Item Price đổi 32.000 -> chặn, nhắc tạo lại đơn",
				_p is None and e is not None and "bảng giá" in str(e), err_text(e))
			c.as_user("CA", P.cancel_draft_order, r["invoice_name"], 0, "Đặt nhầm", None)
		r3, e = c.draft("CA", "A", price_list=B["price_list"])
		c.ok("D25e Q9: gửi Price List của chi nhánh khác -> chặn", r3 is None and e is not None and "bảng giá" in str(e).lower(), err_text(e))
		r4, e = c.draft("CA", "A", items=[{"item_code": B["item"], "qty": 1, "options": []}])
		c.ok("D25f Q9: món không có trong menu chi nhánh -> chặn", r4 is None and e is not None and "menu" in str(e), err_text(e))
		frappe.db.set_value("Item Price", ip, "price_list_rate", 30000)
		frappe.db.commit()
		if r2:
			c.as_user("CA", P.cancel_draft_order, r2["invoice_name"], 0, "Đặt nhầm", None)

		print("== D24. Quanh 00:00 ==")
		r, e = c.draft("CA", "A")
		n24 = r["invoice_name"]
		yday = add_days(nowdate(), -1)
		frappe.db.set_value("POS Invoice", n24, {"posting_date": yday, "posting_time": "23:59:00", "creation": f"{yday} 23:59:00"},
			update_modified=False)
		frappe.db.commit()
		pay, e = c.pay_cash("CA", n24)
		d = frappe.db.get_value("POS Invoice", n24, ["docstatus", "posting_date", "posting_time"], as_dict=True)
		c.note("D24a", f"nháp tạo hôm qua 23:59, thu tiền hôm nay: {d} ({err_text(e)})")
		c.ok("D24a thu tiền thành công, ngày ghi sổ = hôm nay (đơn vào ca đang mở)", d.docstatus == 1 and str(d.posting_date) == nowdate(), str(d))
		c.finish_kitchen(n24)
		for n in frappe.get_all("POS Invoice", filters={"pos_profile": A["pos_profile"], "docstatus": 0}, pluck="name"):
			c.as_user("MA", P.cancel_draft_order, n, 1, "Đặt nhầm", None)
		for n in frappe.get_all("POS Invoice", filters={"pos_profile": A["pos_profile"], "docstatus": 1, "is_return": 0}, pluck="name"):
			c.finish_kitchen(n)
		expect = set(frappe.get_all("POS Invoice", filters={"pos_profile": A["pos_profile"], "docstatus": 1, "is_return": 0}, pluck="name"))
		ce, e = c.close("CA", shift_a)
		c.ok("D24b đóng ca A", ce is not None, err_text(e))
		if ce:
			got = set(frappe.get_all("POS Invoice Reference", filters={"parent": ce, "parenttype": "POS Closing Entry"}, pluck="pos_invoice"))
			c.ok("D24c phiếu đóng ca gom đủ đơn (gồm đơn thu tiền qua 0h, đơn giá lẻ)", got == expect,
				f"thiếu {sorted(expect - got)}, thừa {sorted(got - expect)}")
			doc = frappe.get_doc("POS Closing Entry", ce)
			total = flt(sum(flt(frappe.db.get_value("POS Invoice", x, "rounded_total") or frappe.db.get_value("POS Invoice", x, "grand_total"))
				for x in expect))
			exp_pay = flt(sum(flt(p.expected_amount) - flt(p.opening_amount) for p in doc.payment_reconciliation))
			c.ok("D24d tiền dự kiến theo Mode of Payment = tổng các đơn (đã làm tròn)", abs(exp_pay - total) < 1, f"{exp_pay} vs {total}")
		c.integrity("D", ["A", "B"])
	except Exception as ex:  # noqa: BLE001
		if str(ex).startswith("SKIP"):
			print(ex)
		else:
			c.ok("Lỗi ngoài dự kiến", False, f"{type(ex).__name__}: {ex}")
			traceback.print_exc()
	finally:
		c.cleanup()
	return c.summary()
