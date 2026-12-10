def check_chaos_qr():
	"""Test "phá" nhóm B — web đặt món QR của khách /order (2026-12-09).

	    bench --site <site> execute mypos.selfcheck.chaos_qr.check_chaos_qr

	B7  quét QR khi chi nhánh CHƯA mở ca: get_shop / login / preview / create_order; có sinh POS Opening Entry ngầm không.
	B8  QR khi ca đã đóng; token QR sai / thiếu / tắt / ký tự lạ; token phiên bị sửa / hết hạn / đã thoát; phiên A dùng cho B.
	B9  gửi đơn 2 lần (tuần tự + song song): có tạo đơn trùng không.
	B10 món không thuộc menu / không tồn tại / bị tắt / hết hàng; đổi giá giữa preview và tạo đơn; qty 0 / âm / thập phân / rất lớn /
	    "nan" / "inf" / chữ; client gửi rate / discount / price_list / warehouse / redeem_points.
	B11 Guest gọi endpoint nhân viên (execute_cmd như HTTP thật); khách X xem / sinh QR đơn của khách Y; generate_qr_for_invoice.
	Quán thử A, B; thu ngân tạm CA (A), CB (B). Dọn trong finally.
	"""
	import traceback

	import frappe
	from frappe.utils import flt

	from mypos.mypos.api import customer_order_api as Q
	from mypos.selfcheck.chaos_common import Ctx, err_text

	c = Ctx("B (QR khách)")

	def items(code, qty=1, **extra):
		return frappe.as_json([{"item_code": code, "qty": qty, "options": [], **extra}])

	def drafts_of(profile):
		return frappe.db.count("POS Invoice", {"pos_profile": profile, "docstatus": 0, "order_channel": "QR"})

	def mobile():
		return "09" + "".join(str(int(ch, 16) % 10) for ch in frappe.generate_hash(length=8))

	frappe.set_user("Administrator")
	try:
		A = c.shop("A", stock={"STK": {"qty": 0, "menu": 1, "kitchen": 1}})
		B = c.shop("B")
		c.mkuser("CA", ["POS CASHIER"], ["A"])
		c.mkuser("CB", ["POS CASHIER"], ["B"])
		c.qr_for("A")
		c.qr_for("B")
		c.clear_rate_limits()

		print("== B7. Chưa mở ca ==")
		openings0 = frappe.db.count("POS Opening Entry", {"pos_profile": A["pos_profile"]})
		shop, e = c.guest(Q.get_shop, A["qr_token"])
		c.ok("B7a get_shop: is_open = False", shop and shop["is_open"] is False, err_text(e))
		tok_a = c.guest_login("A", mobile())
		c.ok("B7b đăng nhập được khi chưa mở ca (chỉ xem menu)", bool(tok_a))
		menu, e = c.guest(Q.get_menu, tok_a)
		c.ok("B7c xem menu được", menu and menu.get("menus"), err_text(e))
		_r, e = c.guest(Q.preview, tok_a, items(A["item"]))
		c.ok("B7d preview -> 'Quán chưa mở bán'", e is not None and "chưa mở bán" in str(e), err_text(e))
		_r, e = c.guest(Q.create_order, tok_a, items(A["item"]), "Take Away")
		c.ok("B7e create_order -> 'Quán chưa mở bán'", e is not None and "chưa mở bán" in str(e), err_text(e))
		c.ok("B7f KHÔNG sinh POS Opening Entry ngầm", frappe.db.count("POS Opening Entry", {"pos_profile": A["pos_profile"]}) == openings0)
		c.ok("B7g KHÔNG tạo đơn nháp", drafts_of(A["pos_profile"]) == 0)

		shift_a, e = c.open_shift("CA", "A")
		if e:
			raise e

		print("== B8. Token QR / phiên ==")
		bad_tokens = {"rỗng": "", "ngắn": "abc", "ngẫu nhiên": frappe.generate_hash(length=24), "SQL": "x' OR '1'='1' -- aaaaaaaa",
			"rất dài": "A" * 5000, "None": None, "dict": {"token": A["qr_token"]}}
		for label, t in bad_tokens.items():
			_r, e = c.guest(Q.get_shop, t)
			c.ok(f"B8a get_shop token {label} -> 'Mã QR không hợp lệ'", e is not None and "Mã QR không hợp lệ" in str(e), err_text(e))
		frappe.db.set_value("MYPOS Order QR", A["qr_name"], "enabled", 0)
		frappe.db.commit()
		_r, e = c.guest(Q.get_shop, A["qr_token"])
		c.ok("B8b QR đã tắt -> không hợp lệ", e is not None, err_text(e))
		_r, e = c.guest(Q.get_menu, tok_a)
		c.ok("B8c QR tắt -> phiên đang mở cũng bị chặn", isinstance(e, frappe.PermissionError), err_text(e))
		frappe.db.set_value("MYPOS Order QR", A["qr_name"], "enabled", 1)
		frappe.db.commit()
		body, sig = tok_a.split(".", 1)
		payload = __import__("json").loads(Q._unb64(body))
		forged_body = Q._b64(frappe.as_json({**payload, "b": B["branch"], "q": B["qr_name"]}, indent=None).encode())
		_r, e = c.guest(Q.get_menu, f"{forged_body}.{sig}")
		c.ok("B8d sửa token phiên sang chi nhánh B (giữ chữ ký cũ) -> chặn", isinstance(e, frappe.PermissionError), err_text(e))
		expired_body = Q._b64(frappe.as_json({**payload, "exp": 1}, indent=None).encode())
		_r, e = c.guest(Q.get_menu, f"{expired_body}.{Q._signature(expired_body)}")
		c.ok("B8e token phiên hết hạn (chữ ký hợp lệ) -> chặn", isinstance(e, frappe.PermissionError), err_text(e))
		for label, t in (("thiếu", ""), ("rác", "abc.def"), ("không có dấu chấm", "abcdef"), ("None", None)):
			_r, e = c.guest(Q.get_menu, t)
			c.ok(f"B8f token phiên {label} -> PermissionError", isinstance(e, frappe.PermissionError), err_text(e))
		tok_tmp = c.guest_login("A", mobile())
		c.guest(Q.logout, tok_tmp)
		_r, e = c.guest(Q.get_menu, tok_tmp)
		c.ok("B8g đã thoát -> token cũ bị chặn", isinstance(e, frappe.PermissionError), err_text(e))
		tok_b = c.guest_login("B", mobile())
		_r, e = c.guest(Q.create_order, tok_b, items(B["item"]), "Take Away")
		c.ok("B8h chi nhánh B chưa mở ca -> 'chưa mở bán' (không rơi sang ca của A)", e is not None and "chưa mở bán" in str(e), err_text(e))
		_r, e = c.guest(Q.create_order, tok_a, items(B["item"]), "Take Away")
		c.ok("B8i phiên QR A đặt món của menu B -> chặn", e is not None and "menu" in str(e), err_text(e))
		shift_b, e = c.open_shift("CB", "B")
		ce_b, e = c.close("CB", shift_b)
		c.ok("B8j đóng ca B (không đơn) thành công", ce_b is not None, err_text(e))
		_r, e = c.guest(Q.create_order, tok_b, items(B["item"]), "Take Away")
		c.ok("B8k ca đã đóng -> 'chưa mở bán', không tạo đơn", e is not None and "chưa mở bán" in str(e) and drafts_of(B["pos_profile"]) == 0,
			err_text(e))
		c.ok("B8l không sinh ca ngầm sau khi đóng", frappe.db.count("POS Opening Entry", {"pos_profile": B["pos_profile"], "status": "Open"}) == 0)

		print("== B9. Gửi đơn 2 lần ==")
		c.clear_rate_limits()
		tok9 = c.guest_login("A", mobile())
		before = drafts_of(A["pos_profile"])
		r1, e1 = c.guest(Q.create_order, tok9, items(A["item"]), "Take Away")
		r2, e2 = c.guest(Q.create_order, tok9, items(A["item"]), "Take Away")
		made = drafts_of(A["pos_profile"]) - before
		c.ok("B9a bấm đúp (2 request cùng giỏ, tuần tự) -> chỉ 1 đơn", made == 1, f"tạo {made} đơn ({err_text(e1)} / {err_text(e2)})")
		r3, e3 = c.guest(Q.create_order, tok9, items(A["item"]), "Take Away")
		c.ok("B9b lần 3 bị chặn bởi MAX_OPEN_DRAFTS (2 đơn chờ / phiên)", e3 is not None, err_text(e3))
		tok9b = c.guest_login("A", mobile())
		before = drafts_of(A["pos_profile"])

		def order_job():
			return Q.create_order(tok9b, items(A["item"]), "Take Away")

		out = c.parallel([("x1", "Guest", order_job), ("x2", "Guest", order_job), ("x3", "Guest", order_job)])
		made = drafts_of(A["pos_profile"]) - before
		c.ok("B9c 3 request song song cùng phiên (mạng chập chờn gửi lại) -> chỉ 1 đơn", made == 1,
			f"tạo {made} đơn: {[(k, v[0], err_text(v[1]) if v[0] != 'ok' else v[1]['invoice_name']) for k, v in out.items()]}")
		c.ok("B9d song song không vượt MAX_OPEN_DRAFTS = 2 mỗi phiên", made <= Q.MAX_OPEN_DRAFTS, f"tạo {made}")

		print("== B10. Món / số lượng / giá / dữ liệu giả từ client ==")
		c.clear_rate_limits()

		def try_items(case, payload, expect_ok=False, contains=None):
			tok = c.guest_login("A", mobile())
			r, e = c.guest(Q.preview, tok, payload)
			if expect_ok:
				c.ok(case, e is None, err_text(e))
			else:
				good = e is not None and isinstance(e, frappe.ValidationError) and (contains is None or contains in str(e))
				c.ok(case, good, err_text(e))
			return r, e

		try_items("B10a món của chi nhánh khác -> chặn", items(B["item"]), contains="menu")
		try_items("B10b item_code không tồn tại -> chặn", items("ZZTEST-KHONG-CO"), contains="menu")
		try_items("B10c item_code chứa SQL / HTML -> chặn", items("x' OR 1=1 -- <script>"), contains="menu")
		for label, q in (("0", 0), ("-1", -1), ("1.5", 1.5), ("21", 21), ("1e9", 1e9), ('"abc"', "abc"), ('"nan"', "nan"), ('"inf"', "inf"),
				("None", None), ("[]", [])):
			try_items(f"B10d qty {label} -> lỗi rõ (ValidationError)", items(A["item"], q))
		try_items("B10e giỏ rỗng -> lỗi", "[]", contains="trống")
		try_items("B10f giỏ không phải JSON -> lỗi", "{not json")
		try_items("B10g 31 dòng -> lỗi tối đa dòng", frappe.as_json([{"item_code": A["item"], "qty": 1, "options": []}] * 31))
		r, e = try_items("B10h client gửi rate / discount / price_list / warehouse -> bị bỏ qua", items(A["item"], 1, rate=1,
			price_list_rate=1, discount_percentage=100, discount_amount=99999, price_list="Standard Buying", warehouse="ZZ"), expect_ok=True)
		c.ok("B10h' tổng vẫn theo giá server (30.000)", r and flt(r.get("grand_total")) == 30000, str((r or {}).get("grand_total")))
		tok = c.guest_login("A", mobile())
		_r, e = c.guest(Q.preview, tok, items(A["item"]), redeem_points=100)
		c.ok("B10i redeem_points > 0 -> chặn (chưa có OTP)", e is not None and "đổi điểm" in str(e), err_text(e))
		_r, e = c.guest(Q.create_order, tok, items(A["item"]), "Take Away", None, "5")
		c.ok("B10j create_order redeem_points='5' -> chặn", e is not None and "đổi điểm" in str(e), err_text(e))
		_r, e = c.guest(Q.create_order, tok, items(A["item"]), "Delivery")
		c.ok("B10k order_type lạ -> chặn", e is not None and "Loại đơn" in str(e), err_text(e))
		stk = A["fixture"]["codes"]["STK"]
		_r, e = c.guest(Q.create_order, tok, items(stk), "Take Away")
		c.ok("B10l món hết hàng (tồn 0) -> chặn", e is not None, err_text(e))
		frappe.db.set_value("Item", A["item_free"], "disabled", 1)
		frappe.db.commit()
		menu, _e = c.guest(Q.get_menu, tok)
		in_menu = any(s["item_code"] == A["item_free"] for m in (menu or {}).get("menus", []) for it in m["items"] for s in it["sizes"])
		_r, e = c.guest(Q.create_order, tok, items(A["item_free"]), "Take Away")
		c.ok("B10m món bị tắt (Item disabled) -> không hiện trong menu và không đặt được", not in_menu and e is not None,
			f"trong menu={in_menu}, tạo đơn: {err_text(e)}")
		frappe.db.set_value("Item", A["item_free"], "disabled", 0)
		frappe.db.commit()
		tok = c.guest_login("A", mobile())
		pv, _e = c.guest(Q.preview, tok, items(A["item"], 2))
		ip = frappe.db.get_value("Item Price", {"item_code": A["item"], "price_list": A["price_list"]})
		frappe.db.set_value("Item Price", ip, "price_list_rate", 31000)
		frappe.db.commit()
		o, e = c.guest(Q.create_order, tok, items(A["item"], 2), "Take Away")
		c.note("B10n", f"preview {flt((pv or {}).get('grand_total'))} -> đổi giá 31.000 -> đơn tạo {flt((o or {}).get('amount'))} ({err_text(e)})")
		c.ok("B10n đổi giá giữa preview và đặt: đơn theo giá MỚI do server tính (client không ép được giá cũ)",
			o and flt(o["amount"]) == 62000, str((o or {}).get("amount")))
		frappe.db.set_value("Item Price", ip, "price_list_rate", 30000)
		frappe.db.commit()
		_r, e = c.guest(Q.create_order, tok, items(A["item"]), "Take Away", "<script>alert(1)</script>" + "x" * 1000)
		note = frappe.db.get_value("POS Invoice", (_r or {}).get("invoice_name"), "order_note") if _r else None
		c.ok("B10o ghi chú có HTML / quá dài -> bỏ thẻ, cắt 200 ký tự", e is not None or (note is not None and "<script" not in note and len(note) <= 200),
			f"{err_text(e)} / {len(note or '')} ký tự")

		print("== B11. Guest gọi API không dành cho họ ==")
		c.clear_rate_limits()
		some_draft = frappe.get_all("POS Invoice", filters={"pos_profile": A["pos_profile"], "docstatus": 0}, pluck="name", limit=1)
		inv_name = some_draft[0] if some_draft else "ZZTEST-NONE"
		staff = {
			"mypos.mypos.api.pos_api.get_pos_config": {},
			"mypos.mypos.api.pos_api.get_menu_items": {},
			"mypos.mypos.api.pos_api.search_customers": {"query": "09"},
			"mypos.mypos.api.pos_api.get_customer_loyalty": {"customer": A["walk_in"]},
			"mypos.mypos.api.pos_api.create_customer": {"customer_name": "ZZTEST CHAOS G", "mobile_no": "0900000001"},
			"mypos.mypos.api.pos_api.get_orders": {},
			"mypos.mypos.api.pos_api.get_order_detail": {"invoice_name": inv_name},
			"mypos.mypos.api.pos_api.pay_cash": {"invoice_name": inv_name},
			"mypos.mypos.api.pos_api.cancel_draft_order": {"invoice_name": inv_name, "force": 1, "reason": "Khách đổi ý"},
			"mypos.mypos.api.pos_api.generate_qr": {"invoice_name": inv_name},
			"mypos.mypos.api.pos_api.get_kitchen_orders": {},
			"mypos.mypos.api.pos_api.set_kitchen_status": {"invoice_name": inv_name, "status": "Đã làm"},
			"mypos.mypos.api.pos_api.get_status_board": {},
			"mypos.mypos.doctype.pos_invoice_hooks.pos_invoice_hooks.get_status_board_orders": {},
			"mypos.mypos.api.return_api.get_return_options": {"invoice_name": inv_name},
			"mypos.mypos.api.customer_display_api.get_customer_display_state": {},
			"mypos.mypos.api.order_status_api.get_order_status_board": {},
			"mypos.mypos.doctype.mypos_order_qr.mypos_order_qr.get_qr_image": {"name": A["qr_name"]},
			"mypos.mypos.doctype.sepay.sepay.generate_qr_for_invoice": {"invoice_name": inv_name},
			"mypos.mypos.report.pos_shift_report.pos_shift_report.cashier_options": {},
			"mypos.mypos.report.branch_stock_projected_qty.branch_stock_projected_qty.get_allowed_warehouses": {},
		}
		for cmd, args in staff.items():
			_r, e = c.call_api("Guest", cmd, args)
			c.ok(f"B11a Guest -> {cmd.rsplit('.', 1)[-1]}: bị từ chối", isinstance(e, frappe.PermissionError), err_text(e))
		c.ok("B11b Guest không tạo được Customer", not frappe.db.exists("Customer", {"customer_name": "ZZTEST CHAOS G"}))
		tok_x = c.guest_login("A", mobile(), "ZZTEST CHAOS X")
		tok_y = c.guest_login("A", mobile(), "ZZTEST CHAOS Y")
		oy, e = c.guest(Q.create_order, tok_y, items(A["item"]), "Take Away")
		if oy:
			_r, e = c.guest(Q.get_order, tok_x, oy["invoice_name"])
			c.ok("B11c khách X xem đơn của Y -> 'Không tìm thấy đơn'", e is not None and "Không tìm thấy" in str(e), err_text(e))
			_r, e = c.guest(Q.create_payment_qr, tok_x, oy["invoice_name"])
			c.ok("B11d khách X sinh QR cho đơn của Y -> chặn", e is not None, err_text(e))
			mine, _e = c.guest(Q.get_my_orders, tok_x)
			c.ok("B11e 'Đơn của tôi' của X không có đơn của Y", oy["invoice_name"] not in [o["invoice_name"] for o in (mine or [])])
			for cmd in ("get_order", "create_payment_qr"):
				_r, e = c.call_api("Guest", f"mypos.mypos.api.customer_order_api.{cmd}", {"session_token": "x.y", "invoice_name": oy["invoice_name"]})
				c.ok(f"B11f {cmd} với token giả qua HTTP -> PermissionError", isinstance(e, frappe.PermissionError), err_text(e))
		_r, e = c.call_api("Guest", "mypos.mypos.api.customer_order_api.create_order", {"session_token": tok_x,
			"items": [{"item_code": A["item"], "qty": 1, "options": []}], "order_type": "Take Away"}, http_method="GET")
		c.ok("B11g create_order bằng GET -> bị từ chối (chỉ POST)", e is not None, err_text(e))
		leak, e = c.guest(Q.get_my_orders, tok_x)
		keys = {k for o in (leak or []) for k in o}
		c.ok("B11h get_my_orders không trả SĐT / payment_code / customer", not keys & {"payment_code", "customer", "mobile_no", "mobile_number"},
			str(sorted(keys)))
		c.integrity("B", ["A", "B"], allow_drafts=frappe.get_all("POS Invoice", filters={"pos_profile": A["pos_profile"],
			"docstatus": 0, "order_channel": "QR"}, pluck="name"))
	except Exception as ex:  # noqa: BLE001
		if str(ex).startswith("SKIP"):
			print(ex)
		else:
			c.ok("Lỗi ngoài dự kiến", False, f"{type(ex).__name__}: {ex}")
			traceback.print_exc()
	finally:
		c.cleanup()
	return c.summary()
