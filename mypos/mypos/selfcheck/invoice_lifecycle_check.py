def check_invoice_lifecycle():
	"""Vòng đời đơn theo vai trò (2026-12-07, docs/rules/roles.md §2f): pha chế, sửa tay, kết thúc đơn dở, hủy nháp, hủy đơn đã thanh
	toán, trả hàng, chi nhánh, quyền DocType, kho / thanh toán sau khi hủy.

	    bench --site <site> execute mypos.selfcheck.invoice_lifecycle_check.check_invoice_lifecycle

	Dựng 2 quán thử (test_shop, open_shift=False): quán A — ca của thu ngân tạm A1; quán B — ca của thu ngân tạm B1.
	User tạm zz.test.lifecycle.*: A1, A2 (POS CASHIER, quán A; A2 không phải chủ ca), K (POS KITCHEN, quán A), M (POS MANAGER, quán A),
	SM (System Manager), ACC (Accounts Manager), B1 (POS CASHIER, quán B). Mỗi mục có một case bị chặn và một case hợp lệ.
	"Đơn ca cũ" giả lập bằng cách lùi giờ ghi sổ (đơn đã thanh toán) / giờ tạo (đơn nháp) về hôm qua.
	Dọn: drop 2 quán thử (đơn, ca...), xóa user tạm (Contact trước User), thử lại khi deadlock.
	"""
	import time
	import traceback

	import frappe
	from frappe.utils import add_days, cint, flt, nowdate

	from mypos.mypos.api import pos_api as P
	from mypos.mypos.api import return_api as RA
	from mypos.mypos.doctype.pos_invoice_hooks import kitchen_status as KS
	from mypos.mypos.doctype.pos_invoice_hooks import order_cancel as OC
	from mypos.mypos.doctype.pos_invoice_hooks import stock_availability as SA
	from mypos.mypos.doctype.sepay import sepay as SP
	from mypos.selfcheck.stock_fixture import zz_stock_fixture
	from mypos.selfcheck.test_shop import zz_test_shop

	PREFIX = "zz.test.lifecycle"
	DEADLOCK = getattr(frappe, "QueryDeadlockError", None) or getattr(frappe.exceptions, "QueryDeadlockError", ())
	results, users, shops, closings = [], {}, {}, []

	def ok(case, cond, extra=""):
		results.append((case, bool(cond)))
		print(f"{'PASS' if cond else 'FAIL'} {case} {extra if not cond else ''}")

	def as_user(key, fn, *args, **kw):
		"""-> (kết quả | None, lỗi | None); lỗi -> rollback phần dở."""
		frappe.set_user(users[key] if key in users else key)
		try:
			res = fn(*args, **kw)
			frappe.db.commit()
			return res, None
		except Exception as e:  # noqa: BLE001
			e.mypos_tb = frappe.get_traceback()  # in ra khi case "được" thất bại (chẩn đoán quyền)
			frappe.db.rollback()
			frappe.clear_messages()
			return None, e
		finally:
			frappe.set_user("Administrator")

	def tb_tail(err, lines=14):
		tb = getattr(err, "mypos_tb", "") or ""
		return "\n      " + "\n      ".join(tb.strip().splitlines()[-lines:]) if tb else ""

	def blocked(case, err, *phrases, exc=None):
		text = str(err or "").lower()
		good = err is not None and all(p.lower() in text for p in phrases) and (exc is None or isinstance(err, exc))
		ok(case, good, f"-> {type(err).__name__}: {str(err)[:160]}" if err else "-> KHÔNG bị chặn")

	def passed(case, err, cond=True, extra=""):
		ok(case, err is None and cond, f"-> {type(err).__name__}: {str(err)[:160]}{tb_tail(err)}" if err else extra)

	def mkuser(key, roles, shop_key=None):
		email = f"{PREFIX}.{key.lower()}@example.com"
		delete_user(email)
		u = frappe.get_doc({"doctype": "User", "email": email, "first_name": f"ZZTEST LC {key}", "send_welcome_email": 0,
			"enabled": 1, "user_type": "System User", "roles": [{"role": r} for r in roles]})
		u.flags.no_welcome_mail = True
		u.insert(ignore_permissions=True)
		users[key] = email
		if shop_key:
			prof = frappe.get_doc("POS Profile", shops[shop_key]["pos_profile"])
			prof.append("applicable_for_users", {"user": email, "default": 1})
			prof.save(ignore_permissions=True)
		frappe.db.commit()
		return email

	def delete_user(email):
		for _attempt in range(3):
			try:
				frappe.db.commit()
				for c in frappe.get_all("Contact", filters={"email_id": email}, pluck="name"):
					frappe.delete_doc("Contact", c, force=1, ignore_permissions=True)
				for nl in frappe.get_all("Notification Log", filters={"for_user": email}, pluck="name"):
					frappe.delete_doc("Notification Log", nl, force=1, ignore_permissions=True)
				if frappe.db.exists("User", email):
					frappe.clear_cache(user=email)
					frappe.delete_doc("User", email, force=1, ignore_permissions=True)
				frappe.db.commit()
				return
			except DEADLOCK:
				frappe.db.rollback()
				time.sleep(1)
			except Exception as e:  # noqa: BLE001
				frappe.db.rollback()
				print(f"WARN: không xóa được user {email}: {type(e).__name__}: {str(e)[:150]}")
				return

	def open_shift(key, shop_key):
		s = shops[shop_key]

		def _f():
			doc = frappe.get_doc({"doctype": "POS Opening Entry", "pos_profile": s["pos_profile"], "company": s["company"],
				"user": users[key], "period_start_date": frappe.utils.now_datetime(), "posting_date": nowdate(),
				"balance_details": [{"mode_of_payment": m, "opening_amount": 0} for m in (s["mop_cash"], s["mop_bank"])]})
			doc.insert(ignore_permissions=True)
			doc.submit()
			return doc.name

		name, err = as_user(key, _f)
		if err:
			raise err
		return name

	def draft(key, shop_key="A", code=None, qty=1):
		s = shops[shop_key]
		res, err = as_user(key, P.create_draft_order, [{"item_code": code or s["item"], "qty": qty, "options": []}], "Take Away",
			mode_of_payment=s["mop_cash"], branch_name=s["branch"], price_list=s["price_list"])
		if err:
			raise err
		return res["invoice_name"]

	def paid(key, shop_key="A", bank=False, code=None, qty=1):
		name = draft(key, shop_key, code, qty)
		s = shops[shop_key]
		if bank:
			def _bank():
				inv = frappe.get_doc("POS Invoice", name)
				inv.set("payments", [{"mode_of_payment": s["mop_bank"], "amount": inv.rounded_total or inv.grand_total}])
				inv.flags.ignore_permissions = True
				inv.save()
				inv.submit()
			_r, err = as_user(key, _bank)
		else:
			_r, err = as_user(key, P.pay_cash, name)
		if err:
			raise err
		return name

	def ks(name):
		return frappe.db.get_value("POS Invoice", name, "custom_kitchen_status") or ""

	def row(name):
		return frappe.db.get_value("POS Invoice", name, ["docstatus", "status", "payment_status", "custom_cancel_reason",
			"custom_kitchen_status"], as_dict=True)

	def comments(name):
		return frappe.get_all("Comment", filters={"reference_doctype": "POS Invoice", "reference_name": name, "comment_type": "Info"},
			pluck="content")

	def make_old(name, draft_doc=False):
		"""Giả lập đơn của ca cũ: lùi giờ ghi sổ (đơn đã thanh toán) / giờ tạo (đơn nháp) về hôm qua."""
		yday = add_days(nowdate(), -1)
		values = {"creation": f"{yday} 08:00:00"} if draft_doc else {"posting_date": yday, "posting_time": "08:00:00"}
		frappe.db.set_value("POS Invoice", name, values, update_modified=False)
		frappe.db.commit()

	frappe.set_user("Administrator")
	try:
		for k in ("A", "B"):
			s = zz_test_shop("create", open_shift=False, quiet=True)
			if not s.get("ok"):
				print(f"SKIP: {s.get('reason')}")
				print("KẾT QUẢ: SKIP")
				return None
			shops[k] = s
		fx = zz_stock_fixture(shops["A"], stock={"STK": {"qty": 10, "menu": 1, "kitchen": 0}})
		stk, wh = fx["codes"]["STK"], fx["warehouse"]
		mkuser("A1", ["POS CASHIER"], "A")
		mkuser("A2", ["POS CASHIER"], "A")
		mkuser("K", ["POS KITCHEN"], "A")
		mkuser("M", ["POS MANAGER"], "A")
		mkuser("SM", ["System Manager"])
		mkuser("ACC", ["Accounts Manager"])
		mkuser("B1", ["POS CASHIER"], "B")
		shift_a = open_shift("A1", "A")
		open_shift("B1", "B")
		print(f"INFO quán A {shops['A']['pos_profile']} (ca {shift_a} của A1), quán B {shops['B']['pos_profile']} (ca của B1)")

		print("== L1. Chuyển trạng thái pha chế theo vai trò (set_kitchen_status) ==")
		o1 = paid("A1")
		_r, err = as_user("A1", P.set_kitchen_status, o1, "Đã làm")
		blocked("L1a CASHIER Chưa làm -> Đã làm: chặn", err, exc=frappe.PermissionError)
		_r, err = as_user("M", P.set_kitchen_status, o1, "Đã hoàn thành")
		blocked("L1b nhảy bước Chưa làm -> Đã hoàn thành: chặn", err, "không thể chuyển")
		_r, err = as_user("K", P.set_kitchen_status, o1, "Đã làm")
		passed("L1c KITCHEN Chưa làm -> Đã làm: được", err, ks(o1) == "Đã làm")
		_r, err = as_user("K", P.set_kitchen_status, o1, "Đã hoàn thành")
		blocked("L1d KITCHEN Đã làm -> Đã hoàn thành: chặn", err, exc=frappe.PermissionError)
		_r, err = as_user("A1", P.set_kitchen_status, o1, "Đã hoàn thành")
		passed("L1e CASHIER Đã làm -> Đã hoàn thành: được", err, ks(o1) == "Đã hoàn thành")
		_r, err = as_user("M", P.set_kitchen_status, o1, "Đã làm")
		blocked("L1f đổi ngược Đã hoàn thành -> Đã làm: chặn", err, "đã kết thúc")

		print("== L2. Sửa tay trạng thái pha chế (Desk / REST) ==")
		o2 = paid("A1")

		def manual(status):
			doc = frappe.get_doc("POS Invoice", o2)
			doc.custom_kitchen_status = status
			doc.flags.ignore_permissions = True  # kiểm riêng chốt chặn của app (không phụ thuộc DocPerm)
			doc.save()

		for key in ("A1", "M", "K", "ACC"):
			_r, err = as_user(key, manual, "Đã hoàn thành")
			blocked(f"L2a {key} sửa tay custom_kitchen_status: chặn", err, "không sửa tay", exc=frappe.PermissionError)
		ok("L2b Sau các lần bị chặn: đơn vẫn 'Chưa làm'", ks(o2) == "Chưa làm", ks(o2))
		_r, err = as_user("SM", manual, "Đã làm")
		passed("L2c System Manager sửa tay: được", err, ks(o2) == "Đã làm")
		ok("L2d ... và có Comment 'Sửa tay trạng thái pha chế' (từ -> sang, người)",
			any("Sửa tay trạng thái pha chế" in (c or "") and "Chưa làm" in c and "Đã làm" in c and users["SM"] in c for c in comments(o2)))

		print("== L3. Kết thúc đơn dở (resolve_open_order) ==")
		o3 = paid("A1")
		_r, err = as_user("A1", P.resolve_open_order, o3, "Khách không nhận", "Khách bỏ về")
		blocked("L3a Chưa làm -> Khách không nhận: chặn", err, "không chuyển được")
		_r, err = as_user("A1", P.resolve_open_order, o3, "Đã hoàn thành", "Giao luôn")
		blocked("L3b Chưa làm -> Đã hoàn thành: chặn", err, "không chuyển được")
		_r, err = as_user("A2", P.resolve_open_order, o3, "Không thực hiện được", "Hết sữa")
		blocked("L3c CASHIER không phải chủ ca xử lý đơn ca người khác: chặn", err, "ca đang mở của chính mình", exc=frappe.PermissionError)
		_r, err = as_user("A1", P.resolve_open_order, o3, "Không thực hiện được", "Hết sữa")
		passed("L3d chủ ca Chưa làm -> Không thực hiện được (lý do): được", err, ks(o3) == "Không thực hiện được")
		o3b = paid("A1")
		as_user("K", P.set_kitchen_status, o3b, "Đã làm")
		_r, err = as_user("A1", P.resolve_open_order, o3b, "Khách không nhận", "Gọi 3 lần")
		passed("L3e Đã làm -> Khách không nhận: được", err, ks(o3b) == "Khách không nhận")
		o3c = paid("A1")
		make_old(o3c)
		_r, err = as_user("A1", P.resolve_open_order, o3c, "Không thực hiện được", "x")
		blocked("L3f CASHIER xử lý đơn ca cũ: chặn", err, exc=frappe.PermissionError)
		_r, err = as_user("M", P.resolve_open_order, o3c, "Không thực hiện được", "Dọn đơn ca cũ")
		passed("L3g MANAGER xử lý đơn ca cũ: được", err, ks(o3c) == "Không thực hiện được")

		print("== L4. Hủy đơn nháp ==")
		d1 = draft("A1")
		_r, err = as_user("A2", P.cancel_draft_order, d1, 0, "Nhập sai đơn")
		blocked("L4a CASHIER không phải người tạo / chủ ca: chặn", err, exc=frappe.PermissionError)
		_r, err = as_user("A1", P.cancel_draft_order, d1, 0, OC.REASON_WRONG_ORDER)
		passed("L4b người tạo hủy (lý do 'Nhập sai đơn'): được", err,
			row(d1).docstatus == 2 and OC.REASON_WRONG_ORDER in (row(d1).custom_cancel_reason or ""))
		d2 = draft("A1")
		make_old(d2, draft_doc=True)
		_r, err = as_user("A1", P.cancel_draft_order, d2, 0, "Nhập sai đơn")
		blocked("L4c CASHIER hủy nháp ca cũ: chặn (chỉ quản lý)", err, "chỉ quản lý", exc=frappe.PermissionError)
		_r, err = as_user("M", P.cancel_draft_order, d2, 0, "Khác", "")
		blocked("L4d 'Khác' thiếu ghi chú: chặn", err, "nhập ghi chú")
		_r, err = as_user("M", P.cancel_draft_order, d2, 0, "Khác", "Đơn treo từ hôm qua")
		passed("L4e MANAGER hủy nháp ca cũ: được", err, row(d2).docstatus == 2)

		print("== L5. Hủy đơn đã thanh toán (cancel_paid_order) ==")
		p1 = paid("A1")
		_r, err = as_user("A1", P.cancel_paid_order, p1, "Nhập sai đơn")
		blocked("L5a CASHIER hủy đơn đã thanh toán: chặn", err, "chỉ quản lý", exc=frappe.PermissionError)
		_r, err = as_user("ACC", P.cancel_paid_order, p1, "Nhập sai đơn")
		blocked("L5b Accounts Manager (không kèm role POS MANAGER / SM): chặn", err, exc=frappe.PermissionError)

		def desk_cancel(name):
			doc = frappe.get_doc("POS Invoice", name)
			doc.flags.ignore_permissions = True
			doc.cancel()

		for key in ("ACC", "SM"):
			_r, err = as_user(key, desk_cancel, p1)
			blocked(f"L5c {key} bấm Cancel chuẩn (không qua MYPOS, không lý do): chặn", err, "chỉ làm bằng nút", exc=frappe.PermissionError)
		_r, err = as_user("M", P.cancel_paid_order, p1, "")
		blocked("L5d thiếu lý do: chặn", err, "chọn lý do")
		_r, err = as_user("M", P.cancel_paid_order, p1, OC.REASON_WRONG_ORDER)
		r1 = row(p1)
		passed("L5e MANAGER hủy đơn Chưa làm trong ca: Cancelled + payment_status Hủy + lý do 'Thủ công (đã thanh toán)'", err,
			r1.docstatus == 2 and r1.payment_status == "Hủy" and (r1.custom_cancel_reason or "").startswith(OC.SOURCE_MANUAL_PAID))
		ok("L5f Comment 'Hủy đơn đã thanh toán' (lý do, trạng thái pha chế, người)",
			any("Hủy đơn đã thanh toán" in (c or "") and users["M"] in c for c in comments(p1)))
		p2 = paid("A1")
		as_user("K", P.set_kitchen_status, p2, "Đã làm")
		_r, err = as_user("M", P.cancel_paid_order, p2, "Nhập sai đơn")
		blocked("L5g MANAGER hủy đơn bếp đã làm bằng cancel_paid_order: chặn (dùng Hủy đơn, ghi hao hụt)", err, "chưa làm", "hao hụt")
		_r, err = as_user("SM", P.cancel_paid_order, p2, "Khác")
		blocked("L5h System Manager thiếu ghi chú cho 'Khác': chặn", err, "nhập ghi chú")
		_r, err = as_user("SM", P.cancel_paid_order, p2, "Khác", "Sửa sai dữ liệu")
		# 2026-12-25: trước đây quản trị hủy được và nguyên liệu đã pha tự hoàn kho; nay phải đi cancel_prepared_order (cancel_prepared_check).
		blocked("L5i System Manager hủy đơn 'Đã làm' bằng cancel_paid_order: chặn, đơn còn nguyên", err, "hao hụt")
		ok("L5i2 đơn 'Đã làm' vẫn docstatus 1", row(p2).docstatus == 1)
		p2d = paid("A1")
		as_user("K", P.set_kitchen_status, p2d, "Đã làm")
		as_user("A1", P.set_kitchen_status, p2d, "Đã hoàn thành")
		_r, err = as_user("SM", P.cancel_paid_order, p2d, "Khác", "Sửa sai dữ liệu")
		passed("L5i3 System Manager hủy đơn 'Đã hoàn thành' (bỏ qua điều kiện, có lý do): được như trước", err, row(p2d).docstatus == 2)
		p3 = paid("A1")
		as_user("A1", P.set_kitchen_status, p3, "Đã làm")  # bị chặn (CASHIER), đơn vẫn Chưa làm
		as_user("K", P.set_kitchen_status, p3, "Đã làm")
		as_user("A1", P.set_kitchen_status, p3, "Đã hoàn thành")
		_r, err = as_user("M", P.cancel_paid_order, p3, "Nhập sai đơn")
		blocked("L5j MANAGER hủy đơn Đã hoàn thành: chặn", err, "chưa làm")
		p4 = paid("A1")
		make_old(p4)
		_r, err = as_user("M", P.cancel_paid_order, p4, "Nhập sai đơn")
		blocked("L5k MANAGER hủy đơn ca cũ: chặn", err, "không thuộc ca đang mở")
		pq = paid("A1", bank=True)
		res, err = as_user("M", P.cancel_paid_order, pq, "Khách đổi ý")
		passed("L5l Đơn chuyển khoản (QR): MANAGER hủy được, báo hoàn tiền làm tay", err,
			res and cint(res.get("paid_by_bank")) and "chuyển khoản" in (res.get("message") or ""))
		pr = paid("A1", qty=2)
		rows_pr = {r.item_code: r.name for r in frappe.get_doc("POS Invoice", pr).items}
		_r, err = as_user("A1", RA.return_order, pr, [{"row": rows_pr[shops["A"]["item"]], "qty": 1}], "Khách đổi ý",
			frappe.generate_hash(length=24))
		passed("L5m (chuẩn bị) chủ ca trả 1 món", err)
		_r, err = as_user("SM", P.cancel_paid_order, pr, "Nhập sai đơn")
		blocked("L5n Đơn đã có chứng từ trả: chặn hủy (kể cả quản trị)", err, "chứng từ trả")

		print("== L6. Kho + thanh toán sau khi hủy ==")
		before = SA.available_map([stk], wh)[stk][0]
		ps = paid("A1", code=stk, qty=2)
		mid = SA.available_map([stk], wh)[stk][0]
		# Món quầy: tự "Đã làm" khi thanh toán -> hủy bằng cancel_prepared_order (2026-12-25), mặc định hoàn kho.
		_r, err = as_user("SM", P.cancel_prepared_order, ps, "Khách đổi ý", refund_confirmed=1)
		after = SA.available_map([stk], wh)[stk][0]
		ok("L6a Bán giữ tồn (-2), hủy trả tồn về như cũ", err is None and flt(mid) == flt(before) - 2 and flt(after) == flt(before),
			f"({before} / {mid} / {after}; {err})")
		from erpnext.accounts.doctype.pos_closing_entry.pos_closing_entry import get_invoices

		data = get_invoices(frappe.db.get_value("POS Opening Entry", shift_a, "period_start_date"), frappe.utils.now_datetime(),
			shops["A"]["pos_profile"], users["A1"])
		names = {d.name for d in data.get("invoices") or []}
		ok("L6b Đóng ca không gom đơn đã hủy (thanh toán của đơn hủy không tính), vẫn gom đơn còn hiệu lực",
			not names & {p1, p2d, pq, ps} and {o1, p2} <= names, f"({sorted(names)[:8]})")

		print("== L7. Trả hàng: chỉ chủ ca + quản lý ==")
		t1 = paid("A1", qty=2)
		rows_t1 = {r.item_code: r.name for r in frappe.get_doc("POS Invoice", t1).items}
		item_row = rows_t1[shops["A"]["item"]]
		_r, err = as_user("A2", RA.get_return_options, t1)
		blocked("L7a CASHIER không phải chủ ca xem / trả: chặn", err, "chủ ca", exc=frappe.PermissionError)
		det, _e = as_user("A2", P.get_order_detail, t1)
		ok("L7b get_order_detail của A2: can_return = false (giao diện ẩn nút)", det and not det["can_return"], str(det and det.get("return_block_reason")))
		_r, err = as_user("A1", RA.return_order, t1, [{"row": item_row, "qty": 1}], "Khách đổi ý", frappe.generate_hash(length=24))
		passed("L7c chủ ca trả: được", err)
		_r, err = as_user("M", RA.return_order, t1, [{"row": item_row, "qty": 1}], "Khách đổi ý", frappe.generate_hash(length=24))
		passed("L7d quản lý trả phần còn lại: được", err, frappe.db.get_value("POS Invoice", t1, "custom_return_state") == "Đã trả toàn bộ")

		print("== L8. Khác chi nhánh ==")
		bd = draft("B1", "B")
		bp = paid("B1", "B")
		for key, fn, args in (
			("M", P.cancel_draft_order, (bd, 0, "Nhập sai đơn")),
			("A1", P.pay_cash, (bd,)),
			("K", P.set_kitchen_status, (bp, "Đã làm")),
			("M", P.resolve_open_order, (bp, "Không thực hiện được", "x")),
			("M", P.cancel_paid_order, (bp, "Nhập sai đơn")),
			("A1", P.get_order_detail, (bp,)),
		):
			_r, err = as_user(key, fn, *args)
			blocked(f"L8a {key} {fn.__name__} đơn chi nhánh B: chặn", err, exc=frappe.DoesNotExistError)
		_r, err = as_user("B1", P.cancel_draft_order, bd, 0, "Nhập sai đơn")
		passed("L8b thu ngân chi nhánh B hủy nháp của mình: được", err, row(bd).docstatus == 2)

		print("== L9. Quyền DocType + đường vòng ==")
		for key in ("A1", "M", "K"):
			for ptype in ("cancel", "delete", "amend"):
				ok(f"L9a {key} không có quyền {ptype} trên POS Invoice",
					not frappe.has_permission("POS Invoice", ptype, user=users[key]))
		try:
			frappe.is_whitelisted(SP.generate_qr_for_invoice)
			whitelisted = True
		except frappe.PermissionError:
			frappe.clear_messages()
			whitelisted = False
		ok("L9b sepay.generate_qr_for_invoice không còn gọi thẳng qua HTTP (bỏ whitelist)", not whitelisted)
		_r, err = as_user("K", P.generate_qr, bp)
		blocked("L9c KITCHEN gọi generate_qr: chặn", err, exc=frappe.PermissionError)

		print("== L10. Cờ cho giao diện (get_order_detail) ==")
		dd = draft("A1")
		pd = paid("A1")
		g_a1 = as_user("A1", P.get_order_detail, dd)[0]
		g_a2 = as_user("A2", P.get_order_detail, dd)[0]
		ok("L10a Nháp: chủ ca can_cancel_draft, A2 không (có lý do)", g_a1 and g_a1["can_cancel_draft"] and g_a2
			and not g_a2["can_cancel_draft"] and g_a2["cancel_block_reason"])
		g_c = as_user("A1", P.get_order_detail, pd)[0]
		g_m = as_user("M", P.get_order_detail, pd)[0]
		ok("L10b Đã thanh toán Chưa làm: CASHIER không can_cancel_paid, MANAGER có",
			g_c and not g_c["can_cancel_paid"] and g_m and g_m["can_cancel_paid"])
		ok("L10c resolve_outcomes theo trạng thái: Chưa làm -> chỉ 'Không thực hiện được'",
			g_c and g_c["resolve_outcomes"] == [KS.OUTCOME_FAILED], str(g_c and g_c["resolve_outcomes"]))
		as_user("M", P.cancel_draft_order, dd, 0, "Nhập sai đơn")
		as_user("M", P.resolve_open_order, pd, "Không thực hiện được", "dọn")

		print("== L11. Lệnh chỉ đọc liệt kê đơn bất thường ==")
		from mypos.selfcheck.kitchen_anomalies import list_kitchen_anomalies

		rep = list_kitchen_anomalies(days=1, limit=50)
		ok("L11 list_kitchen_anomalies chạy được, trả {rows, counts}", isinstance(rep, dict) and "rows" in rep and "counts" in rep)

		print("== L13. Đóng ca THẬT sau khi thu hẹp quyền (CASHIER không Create / Submit POS Invoice Merge Log) ==")
		print("   đơn tiền mặt + chuyển khoản, đóng ca bằng chính thu ngân; quản lý đóng thay")
		from erpnext.accounts.doctype.pos_closing_entry.pos_closing_entry import make_closing_entry_from_opening

		for k in ("C", "D"):
			s = zz_test_shop("create", open_shift=False, quiet=True)
			if not s.get("ok"):
				raise RuntimeError(f"Không dựng được quán thử {k}: {s.get('reason')}")
			shops[k] = s
			zz_stock_fixture(s, flags={"CF": 0})  # món quầy: thanh toán xong là "Đã làm", thu ngân giao -> "Đã hoàn thành"
		mkuser("C1", ["POS CASHIER"], "C")
		mkuser("D1", ["POS CASHIER"], "D")
		mkuser("MD", ["POS MANAGER"], "D")
		# POS Invoice: GIỮ Write / Submit (đóng ca cần) + Create (trả hàng cần) — đã thử bỏ, lỗi thật (setup/roles.py _POS_INVOICE).
		for key in ("C1", "MD"):
			for ptype in ("write", "submit", "create"):
				ok(f"L13a {key} vẫn có quyền {ptype} trên POS Invoice (đóng ca / trả hàng cần)",
					frappe.has_permission("POS Invoice", ptype, user=users[key]))
		for ptype in ("create", "submit"):
			ok(f"L13a C1 không có quyền {ptype} trên POS Invoice Merge Log",
				not frappe.has_permission("POS Invoice Merge Log", ptype, user=users["C1"]))

		def sell_done(key, shop_key, bank=False):
			name = paid(key, shop_key, bank=bank)
			_r, err = as_user(key, P.set_kitchen_status, name, "Đã hoàn thành")
			if err:
				raise err
			return name

		def close(key, opening):
			def _f():
				ce = make_closing_entry_from_opening(frappe.get_doc("POS Opening Entry", opening))
				ce.insert()  # KHÔNG ignore_permissions: như người dùng bấm trên Desk
				ce.submit()
				return ce.name
			return as_user(key, _f)

		def verify(label, ce_name, invoices):
			closings.append(ce_name)
			ce = frappe.db.get_value("POS Closing Entry", ce_name, ["docstatus", "status", "error_message"], as_dict=True)
			logs = frappe.get_all("POS Invoice Merge Log", filters={"pos_closing_entry": ce_name},
				fields=["name", "docstatus", "consolidated_invoice"])
			sis = [lg.consolidated_invoice for lg in logs if lg.consolidated_invoice]
			si_ok = sis and all(frappe.db.get_value("Sales Invoice", si, "docstatus") == 1 for si in sis)
			inv_ok = all(frappe.db.get_value("POS Invoice", n, "status") == "Consolidated"
				and frappe.db.get_value("POS Invoice", n, "consolidated_invoice") in sis for n in invoices)
			ok(f"{label} POS Closing Entry submit thành công", ce and ce.docstatus == 1 and ce.status == "Submitted", str(ce))
			ok(f"{label} Merge Log đã submit + Sales Invoice gộp đã submit", logs and all(lg.docstatus == 1 for lg in logs) and si_ok,
				str(logs))
			ok(f"{label} các POS Invoice (tiền mặt + chuyển khoản) chuyển Consolidated, trỏ đúng Sales Invoice", inv_ok)

		shift_c = open_shift("C1", "C")
		c_invs = [sell_done("C1", "C"), sell_done("C1", "C"), sell_done("C1", "C", bank=True)]
		ce_c, err = close("C1", shift_c)
		ok("L13b Thu ngân (POS CASHIER) tự đóng ca: không lỗi", err is None, f"-> {type(err).__name__}: {str(err)[:300]}{tb_tail(err, 30)}" if err else "")
		if ce_c:
			verify("L13c", ce_c, c_invs)
		shift_d = open_shift("D1", "D")
		d_invs = [sell_done("D1", "D"), sell_done("D1", "D", bank=True)]
		ce_d, err = close("MD", shift_d)
		ok("L13d Quản lý (POS MANAGER) đóng thay ca thu ngân: không lỗi", err is None,
			f"-> {type(err).__name__}: {str(err)[:300]}{tb_tail(err, 30)}" if err else "")
		if ce_d:
			verify("L13e", ce_d, d_invs)
	except Exception:
		ok("Lỗi ngoài dự kiến", False)
		traceback.print_exc()
	finally:
		frappe.set_user("Administrator")
		try:
			frappe.db.rollback()
		except Exception:  # noqa: BLE001
			pass
		# Ca đã đóng (L13): hủy phiếu đóng ca (ERPNext bỏ gộp), hủy + xóa Merge Log / Sales Invoice gộp, rồi mới drop quán thử.
		for ce_name in closings:
			for _attempt in range(3):
				try:
					logs = frappe.get_all("POS Invoice Merge Log", filters={"pos_closing_entry": ce_name},
						fields=["name", "consolidated_invoice", "consolidated_credit_note"])
					c = frappe.get_doc("POS Closing Entry", ce_name)
					if c.docstatus == 1:
						c.flags.ignore_permissions = True
						c.cancel()
					for lg in logs:
						sis = [si for si in (lg.consolidated_invoice, lg.consolidated_credit_note) if si and frappe.db.exists("Sales Invoice", si)]
						for si in sis:
							if frappe.db.get_value("Sales Invoice", si, "docstatus") == 1:
								frappe.get_doc("Sales Invoice", si).cancel()
							for ledger in ("GL Entry", "Payment Ledger Entry", "Stock Ledger Entry"):
								frappe.db.delete(ledger, {"voucher_type": "Sales Invoice", "voucher_no": si})
						if frappe.db.exists("POS Invoice Merge Log", lg.name):
							if frappe.db.get_value("POS Invoice Merge Log", lg.name, "docstatus") == 1:
								frappe.get_doc("POS Invoice Merge Log", lg.name).cancel()
							frappe.delete_doc("POS Invoice Merge Log", lg.name, force=1, ignore_permissions=True)
						for si in sis:
							frappe.delete_doc("Sales Invoice", si, force=1, ignore_permissions=True)
					frappe.delete_doc("POS Closing Entry", ce_name, force=1, ignore_permissions=True)
					frappe.db.commit()
					break
				except DEADLOCK:
					frappe.db.rollback()
					time.sleep(1)
				except Exception as ex:  # noqa: BLE001
					frappe.db.rollback()
					print(f"WARN chưa dọn được phiếu đóng ca {ce_name}: {str(ex)[:200]}")
					break
		for s in shops.values():
			zz_test_shop("drop", s["tag"], quiet=True)
		if shops.get("A"):
			zz_stock_fixture(shops["A"], "drop")
		for k in ("C", "D"):
			if shops.get(k):
				zz_stock_fixture(shops[k], "drop")
		for email in list(users.values()):
			delete_user(email)
		left = frappe.get_all("User", filters={"name": ["like", PREFIX + ".%"]}, pluck="name")
		ok("L12 Dọn dữ liệu: không còn user tạm", not left, str(left))

	fails = [c for c, r in results if not r]
	print(f"KẾT QUẢ: {'PASS' if not fails else 'FAIL'} ({len(results) - len(fails)}/{len(results)})"
		+ (f" — lỗi: {', '.join(fails)}" if fails else ""))
	return {"ok": not fails, "results": results}
