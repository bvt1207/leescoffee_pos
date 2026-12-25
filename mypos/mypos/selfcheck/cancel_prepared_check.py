def check_cancel_prepared():
	"""Đơn "Đã làm": hủy + tạo lại trong một giao dịch, hủy không tạo lại (quản lý), phiếu hao hụt (2026-12-25, docs/rules/cancel_prepared.md).

	    bench --site <site> execute mypos.selfcheck.cancel_prepared_check.check_cancel_prepared

	Dựng quán A (ca của thu ngân tạm A1) + quán B, tồn nhập bằng Stock Entry Material Receipt THẬT (sổ kho thật cho món ZZTEST), tài khoản
	hao hụt + Cost Center tạm. So tồn khả dụng và sổ kho trước hủy / sau hủy / sau đóng ca. Đóng ca thật bằng thu ngân tạm.
	Món: DRK = Product Bundle (2 ING + 1 ICE), pha chế; WTR = món tồn, không pha chế; GFT = hàng tặng không pha chế (mua 2 DRK);
	DRG = bundle (3 ING) tặng khi mua 5 WTR, có pha chế.
	Dọn: phiếu đóng ca, đơn, Stock Entry + sổ, tài khoản, Cost Center, user tạm.
	"""
	import json
	import threading
	import time
	import traceback

	import frappe
	from frappe.utils import add_days, cint, flt, now_datetime, nowdate

	from mypos.mypos.api import customer_order_api as C
	from mypos.mypos.api import pos_api as P
	from mypos.mypos.api import return_api as RA
	from mypos.mypos.doctype.pos_invoice_hooks import order_return as R
	from mypos.mypos.doctype.pos_invoice_hooks import order_waste as W
	from mypos.mypos.doctype.pos_invoice_hooks import stock_availability as SA
	from mypos.selfcheck.stock_fixture import zz_stock_fixture
	from mypos.selfcheck.test_shop import zz_test_shop

	PREFIX = "zz.test.waste"
	DEADLOCK = getattr(frappe, "QueryDeadlockError", None) or getattr(frappe.exceptions, "QueryDeadlockError", ())
	FAILURES = (frappe.ValidationError, frappe.PermissionError, frappe.DoesNotExistError)
	results, users, shops, closings, extra = [], {}, {}, [], {}

	def ok(case, cond, detail=""):
		results.append((case, bool(cond)))
		print(f"{'PASS' if cond else 'FAIL'} {case}" + (f" — {detail}" if detail and not cond else ""))

	def as_user(key, fn, *args, **kw):
		"""-> (kết quả | None, lỗi | None); lỗi -> rollback phần dở (như một request HTTP)."""
		frappe.set_user(users.get(key, key))
		try:
			res = fn(*args, **kw)
			frappe.db.commit()
			return res, None
		except Exception as e:  # noqa: BLE001
			e.mypos_tb = frappe.get_traceback()
			frappe.db.rollback()
			frappe.clear_messages()
			return None, e
		finally:
			frappe.set_user("Administrator")

	def must(key, fn, *args, **kw):
		res, err = as_user(key, fn, *args, **kw)
		if err:
			raise err
		return res

	def passed(case, err, cond=True, detail=""):
		tail = "\n      ".join((getattr(err, "mypos_tb", "") or "").strip().splitlines()[-12:])
		ok(case, err is None and cond, f"{type(err).__name__}: {str(err)[:200]}\n      {tail}" if err else detail)

	def blocked(case, err, *phrases, exc=None):
		text = str(err or "").lower()
		ok(case, err is not None and all(p.lower() in text for p in phrases) and (exc is None or isinstance(err, exc)),
			f"{type(err).__name__}: {str(err)[:200]}" if err else "KHÔNG bị chặn")

	def delete_user(email):
		for _attempt in range(3):
			try:
				for dt, field in (("Contact", "email_id"), ("Notification Log", "for_user"), ("User Permission", "user")):
					for n in frappe.get_all(dt, filters={field: email}, pluck="name"):
						frappe.delete_doc(dt, n, force=1, ignore_permissions=True)
				if frappe.db.exists("User", email):
					frappe.delete_doc("User", email, force=1, ignore_permissions=True)
				frappe.db.commit()
				return
			except DEADLOCK:
				frappe.db.rollback()
				time.sleep(1)

	def mkuser(key, roles, shop_key):
		email = f"{PREFIX}.{key.lower()}@example.com"
		delete_user(email)
		u = frappe.get_doc({"doctype": "User", "email": email, "first_name": f"ZZTEST W {key}", "send_welcome_email": 0,
			"enabled": 1, "user_type": "System User", "roles": [{"role": r} for r in roles]})
		u.flags.no_welcome_mail = True
		u.insert(ignore_permissions=True)
		users[key] = email
		prof = frappe.get_doc("POS Profile", shops[shop_key]["pos_profile"])
		prof.append("applicable_for_users", {"user": email, "default": 1})
		prof.save(ignore_permissions=True)
		frappe.db.commit()

	def open_shift(key, shop_key):
		s = shops[shop_key]

		def _f():
			doc = frappe.get_doc({"doctype": "POS Opening Entry", "pos_profile": s["pos_profile"], "company": s["company"],
				"user": users[key], "period_start_date": now_datetime(), "posting_date": nowdate(),
				"balance_details": [{"mode_of_payment": m, "opening_amount": 0} for m in (s["mop_cash"], s["mop_bank"])]})
			doc.insert(ignore_permissions=True)
			doc.submit()
			return doc.name

		return must(key, _f)

	def draft(lines, key="A1", shop_key="A", **kw):
		s = shops[shop_key]
		items = [{"item_code": code, "qty": qty, "options": []} for code, qty in lines]
		return must(key, P.create_draft_order, items, kw.pop("order_type", "Take Away"), mode_of_payment=s["mop_cash"],
			branch_name=s["branch"], price_list=s["price_list"], **kw)["invoice_name"]

	def paid(lines, key="A1", shop_key="A", bank=False, prepared=True, **kw):
		"""Đơn đã thanh toán; prepared=True -> pha chế bấm "Đã làm" nếu đơn còn "Chưa làm"."""
		name = draft(lines, key, shop_key, **kw)
		if bank:
			def _bank():
				inv = frappe.get_doc("POS Invoice", name)
				inv.set("payments", [{"mode_of_payment": shops[shop_key]["mop_bank"], "amount": inv.rounded_total or inv.grand_total}])
				inv.flags.ignore_permissions = True
				inv.save()
				inv.submit()
			must(key, _bank)
		else:
			must(key, P.pay_cash, name)
		if prepared and doc(name).custom_kitchen_status == "Chưa làm":
			must("K", P.set_kitchen_status, name, "Đã làm")
		return name

	def doc(name):
		return frappe.get_doc("POS Invoice", name)

	def row_of(name, code):
		return next(r.name for r in doc(name).items if r.item_code == code)

	def cancel(name, key="M", reason="Pha nhầm", note=None, lines=None, confirmed=1):
		"""Hủy KHÔNG tạo lại (chỉ quản lý)."""
		return as_user(key, P.cancel_prepared_order, name, reason, note, json.dumps(lines) if lines is not None else None, confirmed)

	def recreate(name, lines, diff=0, key="A1", reason="Pha nhầm", choices=None, order_type="Take Away", customer=None, buzzer=None, points=0, options=()):
		"""Hủy + tạo lại (một giao dịch) -> (kết quả, lỗi)."""
		items = [{"item_code": c, "qty": q, "options": list(options)} for c, q in lines]
		return as_user(key, P.recreate_prepared_order, name, reason, None, json.dumps(choices) if choices is not None else None,
			json.dumps(items), order_type, customer, A["price_list"], None, buzzer, points, diff)

	def finish(name):
		if doc(name).custom_kitchen_status == "Chưa làm":
			must("K", P.set_kitchen_status, name, "Đã làm")
		must("A1", P.set_kitchen_status, name, "Đã hoàn thành")
		live.append(name)

	def bank_part(name):
		return sum(flt(p.amount) for p in doc(name).payments if p.type != "Cash")

	def state(name):
		"""Dấu vết đơn cũ + quán: không đổi nghĩa là chưa có gì được ghi."""
		d = doc(name)
		return (d.docstatus, d.status, d.custom_kitchen_status, d.payment_status, d.custom_cancelled_at, d.buzzer, str(d.modified), len(entries_of(name)),
			frappe.db.count("POS Invoice", {"pos_profile": A["pos_profile"]}), snap())

	def snap():
		"""{mã: (khả dụng, sổ kho)} ở kho của quán A; sổ kho = tổng Stock Ledger Entry còn hiệu lực."""
		frappe.db.commit()
		avail = SA.available_map(set(code.values()) - {code["DRK"], code["DRG"]}, wh)
		out = {}
		for k in ("ING", "ICE", "WTR", "GFT"):
			ledger = frappe.db.sql("select sum(actual_qty) from `tabStock Ledger Entry` where item_code=%s and warehouse=%s and is_cancelled=0",
				(code[k], wh))[0][0]
			out[k] = (flt(avail[code[k]][0]), flt(ledger))
		return out

	def moved(a, b, **expect):
		"""Chênh (khả dụng, sổ kho) từ a -> b đúng `expect`; mã không nêu phải bằng 0."""
		return all((b[k][0] - a[k][0], b[k][1] - a[k][1]) == tuple(map(flt, expect.get(k, (0, 0)))) for k in a)

	def entries_of(name):
		"""Mọi Stock Entry Material Issue sinh từ đơn (nhận theo ghi chú)."""
		return frappe.get_all("Stock Entry", filters={"remarks": ["like", f"%{name}%"], "docstatus": 1}, pluck="name")

	def se_items(name):
		return {r.item_code: flt(r.qty) for r in frappe.get_doc("Stock Entry", name).items}

	frappe.set_user("Administrator")
	try:
		for k in ("A", "B"):
			s = zz_test_shop("create", open_shift=False, quiet=True)
			if not s.get("ok"):
				print(f"SKIP: {s.get('reason')}")
				print("KẾT QUẢ: SKIP")
				return None
			shops[k] = s
		A = shops["A"]
		company, t = A["company"], A["tag"]
		zz_stock_fixture(A, stock={"ING": {"qty": 0}, "ICE": {"qty": 0}, "WTR": {"qty": 0, "menu": 1, "kitchen": 0},
			"GFT": {"qty": 0, "menu": 1, "kitchen": 0}},
			bundles={"DRK": {"items": {"ING": 2, "ICE": 1}, "kitchen": 1}, "DRG": {"items": {"ING": 3}, "kitchen": 1}})
		code = {k: f"{t}-{k}" for k in ("ING", "ICE", "WTR", "GFT", "DRK", "DRG")}
		wh = frappe.db.get_value("POS Profile", A["pos_profile"], "warehouse")

		# Tài khoản hao hụt + Cost Center riêng của quán thử: kiểm bút toán vào đúng tài khoản + chi nhánh.
		adjust = frappe.get_cached_value("Company", company, "stock_adjustment_account")
		extra["account"] = frappe.get_doc({"doctype": "Account", "account_name": f"{t} Hao hut", "company": company,
			"parent_account": frappe.db.get_value("Account", adjust, "parent_account"), "is_group": 0}).insert(ignore_permissions=True).name
		cc = frappe.db.get_value("POS Profile", A["pos_profile"], "cost_center")
		extra["cc"] = frappe.get_doc({"doctype": "Cost Center", "cost_center_name": f"{t} CC", "company": company, "is_group": 0,
			"parent_cost_center": frappe.db.get_value("Cost Center", cc, "parent_cost_center")}).insert(ignore_permissions=True).name
		frappe.db.set_value("POS Profile", A["pos_profile"], "cost_center", extra["cc"])
		# Quán thử mặc định dùng chung một tài khoản cho tiền mặt và chuyển khoản: tách ra như chi nhánh thật để kiểm sổ cái.
		cash_account = frappe.db.get_value("Mode of Payment Account", {"parent": A["mop_cash"], "company": company}, "default_account")
		extra["bank"] = frappe.get_doc({"doctype": "Account", "account_name": f"{t} Ngan hang", "company": company, "is_group": 0, "account_type": "Bank",
			"parent_account": frappe.db.get_value("Account", cash_account, "parent_account")}).insert(ignore_permissions=True).name
		frappe.db.set_value("Mode of Payment Account", {"parent": A["mop_bank"], "company": company}, "default_account", extra["bank"])
		frappe.db.set_value("Branch", A["branch"], W.WASTE_ACCOUNT_FIELD, extra["account"])

		rec = frappe.new_doc("Stock Entry")
		rec.update({"stock_entry_type": "Material Receipt", "purpose": "Material Receipt", "company": company})
		for k, rate in (("ING", 1000), ("ICE", 500), ("WTR", 4000), ("GFT", 2000)):
			rec.append("items", {"item_code": code[k], "t_warehouse": wh, "qty": 200, "uom": "Nos", "stock_uom": "Nos", "conversion_factor": 1,
				"basic_rate": rate, "cost_center": cc})
		rec.insert(ignore_permissions=True)
		rec.submit()
		for title, buy, qty, gift in (("tang GFT", "DRK", 2, "GFT"), ("tang DRG", "WTR", 5, "DRG")):
			frappe.get_doc({"doctype": "Pricing Rule", "title": f"{t} {title}", "apply_on": "Item Code", "items": [{"item_code": code[buy]}],
				"price_or_product_discount": "Product", "selling": 1, "min_qty": qty, "same_item": 0, "free_item": code[gift], "free_qty": 1,
				"company": company, "priority": 20}).insert(ignore_permissions=True)
		frappe.db.commit()

		mkuser("A1", ["POS CASHIER"], "A")
		mkuser("A2", ["POS CASHIER"], "A")
		mkuser("K", ["POS KITCHEN"], "A")
		mkuser("M", ["POS MANAGER"], "A")
		mkuser("MB", ["POS MANAGER"], "B")
		frappe.get_doc({"doctype": "User Permission", "user": users["M"], "allow": "POS Profile", "for_value": A["pos_profile"],
			"apply_to_all_doctypes": 1}).insert(ignore_permissions=True)
		frappe.db.commit()
		opening = open_shift("A1", "A")
		s0 = snap()
		ok("W0 Tồn thử nhập bằng Stock Entry thật: khả dụng = sổ kho = 200", all(v == (200, 200) for v in s0.values()), str(s0))
		live, dead = [], []  # đơn còn hiệu lực / đơn đã hủy của ca (đối chiếu khi đóng ca)

		print("== W1. Hỗn hợp 1 DRK + 1 WTR: ly ghi hao hụt, nước suối hoàn kho ==")
		a = snap()
		o1 = paid([(code["DRK"], 1), (code["WTR"], 1)], prepared=False)
		ok("W1a Đơn hỗn hợp sau thanh toán: 'Chưa làm', có ở màn pha chế", doc(o1).custom_kitchen_status == "Chưa làm"
			and o1 in {x["name"] for x in must("K", P.get_kitchen_orders)})
		_r, err = cancel(o1)
		_r2, err2 = recreate(o1, [(code["DRK"], 1)])
		blocked("W1b' Tạo lại khi còn 'Chưa làm': chặn", err2, "tải lại đơn")
		blocked("W1b Hủy theo luồng 'Đã làm' khi còn 'Chưa làm': chặn", err, "tải lại đơn")
		must("K", P.set_kitchen_status, o1, "Đã làm")
		b = snap()
		ok("W1c Trước hủy: khả dụng giảm theo đơn, sổ kho chưa đổi", moved(a, b, ING=(-2, 0), ICE=(-1, 0), WTR=(-1, 0)), f"{a} -> {b}")
		opts = must("A1", P.get_cancel_options, o1)
		ok("W1d Hộp thoại: DRK khóa (đã pha), WTR chọn được, đủ 4 lý do, tiền hoàn = số đã thu",
			{x["item_code"]: x["kind"] for x in opts["lines"]} == {code["DRK"]: "prepared", code["WTR"]: "counter"}
			and opts["reasons"] == ["Pha nhầm", "Khách đổi ý", "Khách không nhận", "Khác"]
			and opts["amount"] == R.invoice_amount(doc(o1)) and not opts["bank_amount"], str(opts))
		res, err = cancel(o1, reason="Khách đổi ý", note="ghi <b>chú</b>")
		c = snap()
		d1 = doc(o1)
		passed("W1e Quản lý hủy không tạo lại được", err, d1.docstatus == 2 and d1.status == "Cancelled" and d1.payment_status == "Hủy")
		ok("W1f Sau hủy: nguyên liệu giảm đúng MỘT lần ở cả khả dụng và sổ kho; nước suối về đúng số ban đầu",
			moved(a, c, ING=(-2, -2), ICE=(-1, -1)), f"{a} -> {c}")
		ok("W1g Field: cờ, lý do, ghi chú (bỏ thẻ HTML), người, giờ, phiếu; trạng thái pha chế giữ 'Đã làm'",
			d1.custom_prepared_cancel == 1 and d1.custom_prepared_cancel_reason == "Khách đổi ý" and d1.custom_cancel_note == "ghi chú"
			and d1.custom_cancelled_by == users["M"] and d1.custom_cancelled_at and d1.custom_waste_entry == (res or {}).get("waste_entry")
			and d1.custom_kitchen_status == "Đã làm", str(d1.custom_cancel_note))
		se = frappe.get_doc("Stock Entry", d1.custom_waste_entry)
		ok("W1h Phiếu hao hụt: Material Issue đã submit, đúng nguyên liệu, kho, tài khoản, Cost Center",
			se.docstatus == 1 and se.purpose == "Material Issue" and se_items(se.name) == {code["ING"]: 2, code["ICE"]: 1}
			and all(r.s_warehouse == wh and r.expense_account == extra["account"] and r.cost_center == extra["cc"] for r in se.items))
		gl = frappe.db.sql("select sum(debit - credit) from `tabGL Entry` where voucher_no=%s and account=%s and cost_center=%s and is_cancelled=0",
			(se.name, extra["account"], extra["cc"]))[0][0]
		ok("W1i Sổ cái: hao hụt 2.500 (2 x 1.000 + 500) vào đúng tài khoản + chi nhánh", flt(gl) == 2500, str(gl))
		ok("W1j Thu ngân không có quyền tạo Stock Entry (server tạo hộ)", not frappe.has_permission("Stock Entry", "create", user=users["A1"]))
		ok("W1k Quản lý chi nhánh nhận thông báo", frappe.db.exists("Notification Log", {"for_user": users["M"], "document_name": o1}))
		ok("W1l Màn pha chế gỡ đơn", o1 not in {x["name"] for x in must("M", P.get_kitchen_orders)})
		_r, err = cancel(o1)
		blocked("W1m Hủy lần hai: chặn", err, "đã được hủy")
		ok("W1n ... không có phiếu thứ hai", len(entries_of(o1)) == 1 and snap() == c, str(entries_of(o1)))
		pack = must("A1", P.get_orders_shift)
		ok("W1o Tab 'Đã hủy' của ca có đơn, 'Đã thanh toán' không còn", o1 in {x["name"] for x in pack["cancelled"]}
			and o1 not in {x["name"] for x in pack["paid"]} and pack["summary"]["counts"]["cancelled"] == 1)
		dead.append(o1)

		print("== W2. Hỗn hợp, nước suối 'Không hoàn' ==")
		a = snap()
		o2 = paid([(code["DRK"], 1), (code["WTR"], 1)])
		_r, err = cancel(o2, lines=[{"row": row_of(o2, code["WTR"]), "restock": 0}])
		b = snap()
		passed("W2a Nguyên liệu + nước suối giảm đúng một lần", err, moved(a, b, ING=(-2, -2), ICE=(-1, -1), WTR=(-1, -1)), f"{a} -> {b}")
		ok("W2b Chung MỘT phiếu", len(entries_of(o2)) == 1 and se_items(doc(o2).custom_waste_entry) == {code["ING"]: 2, code["ICE"]: 1, code["WTR"]: 1})
		dead.append(o2)

		print("== W3. Chỉ nước suối ==")
		a = snap()
		o3 = paid([(code["WTR"], 2)], prepared=False)
		ok("W3a Đơn không có món pha chế: tự 'Đã làm'", doc(o3).custom_kitchen_status == "Đã làm")
		_r, err = cancel(o3, reason="Khách không nhận")
		d3 = doc(o3)
		passed("W3b Hoàn đủ, không cờ, không phiếu; vẫn lưu lý do / người / giờ", err, snap() == a and not d3.custom_prepared_cancel
			and not d3.custom_waste_entry and not entries_of(o3) and d3.custom_prepared_cancel_reason == "Khách không nhận"
			and d3.custom_cancelled_by == users["M"] and d3.custom_cancelled_at)
		o3b = paid([(code["WTR"], 2)])
		_r, err = cancel(o3b, lines=[{"row": row_of(o3b, code["WTR"]), "restock": 0}])
		passed("W3c Chỉ nước suối, 'Không hoàn': có phiếu, vẫn không cờ", err, moved(a, snap(), WTR=(-2, -2))
			and doc(o3b).custom_waste_entry and not doc(o3b).custom_prepared_cancel)
		dead += [o3, o3b]

		print("== W4. 2 DRK + 3 WTR + hàng tặng ==")
		a = snap()
		o4 = paid([(code["DRK"], 2), (code["WTR"], 3)])
		ok("W4a Đơn có hàng tặng GFT", any(cint(r.is_free_item) and r.item_code == code["GFT"] for r in doc(o4).items))
		_r, err = cancel(o4)
		b = snap()
		passed("W4b Nguyên liệu 2 ly hao hụt; 3 nước suối + quà không pha chế hoàn đủ", err, moved(a, b, ING=(-4, -4), ICE=(-2, -2)), f"{a} -> {b}")
		a = snap()
		o4b = paid([(code["WTR"], 5)])
		ok("W4c Mua nước suối tặng món pha chế: hàng tặng khóa 'đã pha'", W.line_kinds(doc(o4b))[row_of(o4b, code["DRG"])] == "prepared")
		_r, err = cancel(o4b)
		b = snap()
		passed("W4d Hàng tặng đã pha ghi hao hụt nguyên liệu, có cờ", err, moved(a, b, ING=(-3, -3)) and doc(o4b).custom_prepared_cancel == 1,
			f"{a} -> {b}")
		dead += [o4, o4b]

		print("== W5. Ép hoàn kho món đã pha / dữ liệu sai ==")
		o5 = paid([(code["DRK"], 1), (code["WTR"], 1)])
		a = snap()
		_r, err = cancel(o5, lines=[{"row": row_of(o5, code["DRK"]), "restock": 1}])
		blocked("W5a API ép hoàn kho DRK: từ chối", err, "không hoàn kho")
		_r, err = cancel(o5, lines=[{"row": row_of(o4, code["WTR"]), "restock": 0}])
		blocked("W5b Dòng của đơn khác: từ chối", err, "không thuộc đơn")
		_r, err = cancel(o5, reason="")
		blocked("W5c Thiếu lý do: chặn", err, "chọn lý do")
		_r, err = cancel(o5, reason="Nhập sai đơn")
		blocked("W5d Lý do ngoài danh sách: chặn", err, "chọn lý do")
		_r, err = cancel(o5, reason="Khác", note="  ")
		blocked("W5e 'Khác' thiếu ghi chú: chặn", err, "nhập ghi chú")
		_r, err = cancel(o5, "K")
		blocked("W5f Pha chế gọi API: chặn", err, exc=frappe.PermissionError)
		_r, err = cancel(o5, "A1")
		blocked("W5g Thu ngân chủ ca gọi API hủy không tạo lại: chặn", err, "chỉ quản lý", exc=frappe.PermissionError)
		_r, err = recreate(o5, [(code["DRK"], 1), (code["WTR"], 1)], key="A2")
		blocked("W5g2 Thu ngân không phải chủ ca tạo lại: chặn", err, "chủ ca")
		_r, err = recreate(o5, [(code["DRK"], 1), (code["WTR"], 1)], key="K")
		blocked("W5g3 Pha chế tạo lại: chặn", err, exc=frappe.PermissionError)
		_r, err = recreate(o5, [(code["DRK"], 1), (code["WTR"], 1)], key="MB")
		blocked("W5g4 Quản lý chi nhánh khác tạo lại: chặn", err, exc=frappe.DoesNotExistError)
		ok("W5g5 Hộp thoại: chỉ quản lý có 'Hủy không tạo lại'", must("M", P.get_cancel_options, o5)["can_cancel_only"]
			and not must("A1", P.get_cancel_options, o5)["can_cancel_only"])
		_r, err = cancel(o5, "MB")
		blocked("W5h Quản lý chi nhánh khác: chặn", err, exc=frappe.DoesNotExistError)
		for key in ("M", "Administrator"):
			_r, err = as_user(key, P.cancel_paid_order, o5, "Nhập sai đơn")
			blocked(f"W5i {key} dùng cancel_paid_order cho đơn 'Đã làm': chặn", err, "hao hụt")
		ok("W5j Sau các lần bị chặn: đơn và tồn không đổi", doc(o5).docstatus == 1 and snap() == a)

		print("== W6. Lỗi giữa chừng quay lại hết ==")
		frappe.db.set_value("Branch", A["branch"], W.WASTE_ACCOUNT_FIELD, None)
		frappe.db.commit()
		_r, err = cancel(o5)
		blocked("W6a Chi nhánh chưa cấu hình tài khoản hao hụt: chặn, báo rõ", err, "tài khoản hao hụt")
		ok("W6b ... đơn còn nguyên, tồn không đổi, không phiếu", doc(o5).docstatus == 1 and snap() == a and not entries_of(o5))
		frappe.db.set_value("Branch", A["branch"], W.WASTE_ACCOUNT_FIELD, extra["account"])
		frappe.db.commit()
		original = W.make_waste_entry

		def broken(invoice, components, reason):
			original(invoice, components, reason)
			raise frappe.ValidationError("ZZTEST lỗi sau khi đã tạo phiếu")

		W.make_waste_entry = broken
		try:
			_r, err = cancel(o5)
		finally:
			W.make_waste_entry = original
		d5 = doc(o5)
		ok("W6c Lỗi SAU khi hủy đơn + tạo phiếu: quay lại hết", err is not None and d5.docstatus == 1 and d5.status == "Paid"
			and d5.payment_status == "Đã thanh toán" and not d5.custom_cancelled_at and snap() == a and not entries_of(o5), str(err))
		drain = frappe.new_doc("Stock Entry")
		drain.update({"stock_entry_type": "Material Issue", "purpose": "Material Issue", "company": company})
		drain.append("items", {"item_code": code["ING"], "s_warehouse": wh, "qty": a["ING"][1] - 1, "uom": "Nos", "stock_uom": "Nos",
			"conversion_factor": 1, "expense_account": extra["account"], "cost_center": cc})
		drain.insert(ignore_permissions=True)
		drain.submit()
		frappe.db.commit()
		_r, err = cancel(o5)
		blocked("W6d Sổ kho không đủ nguyên liệu: lỗi tiếng Việt", err, "không đủ", "chưa bị hủy")
		ok("W6e ... đơn còn nguyên, không phiếu", doc(o5).docstatus == 1 and not entries_of(o5))
		drain.reload()
		drain.cancel()
		frappe.db.commit()
		_r, err = cancel(o5, "M", reason="Khác", note="ZZTEST")
		passed("W6f Quản lý chi nhánh hủy được sau khi hết lỗi", err, moved(a, snap(), ING=(0, -2), ICE=(0, -1), WTR=(1, 0)), f"{a} -> {snap()}")
		dead.append(o5)

		print("== W7. Sửa định mức sau khi bán ==")
		a = snap()
		o7 = paid([(code["DRK"], 1)])
		bundle_row = frappe.db.sql("""select pbi.name from `tabProduct Bundle Item` pbi join `tabProduct Bundle` pb on pb.name = pbi.parent
			where pb.new_item_code = %s and pbi.item_code = %s""", (code["DRK"], code["ING"]))[0][0]
		frappe.db.set_value("Product Bundle Item", bundle_row, "qty", 7)
		frappe.db.commit()
		_r, err = cancel(o7)
		b = snap()
		passed("W7a Phiếu theo định mức LÚC BÁN (2), không theo định mức mới (7)", err, moved(a, b, ING=(-2, -2), ICE=(-1, -1)), f"{a} -> {b}")
		frappe.db.set_value("Product Bundle Item", bundle_row, "qty", 2)
		frappe.db.commit()
		dead.append(o7)

		print("== W8. Chuyển khoản, đổi điểm, thẻ bàn ==")
		o8 = paid([(code["DRK"], 1)], bank=True)
		_r, err = cancel(o8, confirmed=0)
		blocked("W8a Chưa xác nhận đã hoàn tiền: chặn", err, "xác nhận")
		res, err = cancel(o8)
		passed("W8b Tích xác nhận: hủy được, bank_amount = tiền đơn", err, res and res["bank_amount"] == res["amount"] > 0)
		dead.append(o8)
		inc = frappe.db.get_value("Company", company, "default_expense_account") or adjust
		lp = frappe.get_doc({"doctype": "Loyalty Program", "loyalty_program_name": f"{t} LP", "loyalty_program_type": "Single Tier Program",
			"from_date": add_days(nowdate(), -1), "company": company, "conversion_factor": 100, "expiry_duration": 365, "expense_account": inc,
			"cost_center": cc, "collection_rules": [{"tier_name": "Base", "collection_factor": 1000, "min_spent": 0}]}).insert(ignore_permissions=True)
		extra["lp"] = lp.name
		grp = frappe.db.get_value("Customer", A["walk_in"], ["customer_group", "territory"], as_dict=True)
		member = frappe.get_doc({"doctype": "Customer", "customer_name": f"{t} Thanh vien", "customer_type": "Individual",
			"customer_group": grp.customer_group, "territory": grp.territory, "loyalty_program": lp.name}).insert(ignore_permissions=True).name
		frappe.get_doc({"doctype": "Loyalty Point Entry", "loyalty_program": lp.name, "loyalty_program_tier": "Base", "customer": member,
			"loyalty_points": 50, "purchase_amount": 0, "expiry_date": add_days(nowdate(), 365), "posting_date": nowdate(), "company": company,
			"invoice_type": "POS Invoice"}).insert(ignore_permissions=True)
		frappe.db.commit()

		def points():
			return flt(frappe.db.sql("select sum(loyalty_points) from `tabLoyalty Point Entry` where customer=%s", member)[0][0])

		a, p0 = snap(), points()
		o8c = paid([(code["DRK"], 1), (code["WTR"], 1)], customer_name=member, redeem_points=10)
		p1 = points()
		res, err = cancel(o8c)
		passed("W8c Đơn đổi 10 điểm: hủy trả điểm về như trước khi mua, tiền hoàn = số thực thu", err,
			p1 != p0 and points() == p0 and res["amount"] == R.invoice_amount(doc(o8c)) and moved(a, snap(), ING=(-2, -2), ICE=(-1, -1)),
			f"{p0} -> {p1} -> {points()}")
		dead.append(o8c)
		o8d = paid([(code["DRK"], 1)], order_type="Dine In", buzzer=A["buzzers"][0])
		_r, err = cancel(o8d)
		card = next(x for x in must("A1", P.get_buzzers, A["branch"]) if x["name"] == A["buzzers"][0])
		passed("W8d Thẻ bàn trống lại", err, card["available"], str(card))
		dead.append(o8d)

		print("== W9. 'Chưa làm' và 'Đã hoàn thành' như trước ==")
		a = snap()
		o9 = paid([(code["DRK"], 1), (code["WTR"], 1)], prepared=False)
		_r, err = as_user("A1", P.cancel_paid_order, o9, "Nhập sai đơn")
		blocked("W9a 'Chưa làm': thu ngân vẫn không hủy được đơn đã thanh toán", err, "chỉ quản lý")
		_r, err = as_user("M", P.cancel_paid_order, o9, "Nhập sai đơn")
		d9 = doc(o9)
		passed("W9b 'Chưa làm': quản lý hủy bằng luồng cũ, hoàn đủ, có 'Lý do hủy', không cờ / phiếu", err, d9.docstatus == 2 and snap() == a
			and not d9.custom_prepared_cancel and d9.custom_prepared_cancel_reason == "Nhập sai đơn" and not d9.custom_cancelled_at and not entries_of(o9))
		dead.append(o9)
		o9r = paid([(code["DRK"], 1)], prepared=False)
		opt = must("A1", RA.get_return_options, o9r)
		_r, err = as_user("A1", RA.return_order, o9r, [{"row": row_of(o9r, code["DRK"]), "qty": 1}], "ZZTEST", frappe.generate_hash(length=24))
		passed("W9c 'Chưa làm': 'Trả đơn' vẫn trả được, hoàn đủ nguyên liệu", err, opt["mode"] != "blocked" and snap() == a, f"{a} -> {snap()}")
		o9c = paid([(code["DRK"], 1)])
		must("A1", P.set_kitchen_status, o9c, "Đã hoàn thành")
		a = snap()
		for key in ("M", "Administrator"):
			_r, err = cancel(o9c, key)
			blocked(f"W9d 'Đã hoàn thành': {key} không hủy được theo luồng này", err, "đã hoàn thành")
		_r, err = recreate(o9c, [(code["DRK"], 1)])
		blocked("W9d2 'Đã hoàn thành': không tạo lại được", err, "đã hoàn thành")
		det = must("M", P.get_order_detail, o9c)
		ok("W9e 'Đã hoàn thành': không nút hủy, ẩn 'Trả đơn', tồn không đổi", not det["can_cancel_prepared"] and not det["can_cancel_paid"]
			and not det["can_return"] and det["return_hidden"] and snap() == a and not entries_of(o9c), det["return_block_reason"])
		live.append(o9c)

		o9w = paid([(code["WTR"], 1)])
		must("A1", P.set_kitchen_status, o9w, "Đã hoàn thành")
		live.append(o9w)
		for name, c0 in ((o9c, "DRK"), (o9w, "WTR")):
			for key in ("A1", "M"):
				_r, err = as_user(key, RA.return_order, name, [{"row": row_of(name, code[c0]), "qty": 1}], "ZZTEST", frappe.generate_hash(length=24))
				blocked(f"W9f 'Đã hoàn thành' ({c0}): {key} trả đơn bị chặn", err, "đã hoàn thành")

		def desk_return_of(name):
			from erpnext.accounts.doctype.pos_invoice.pos_invoice import make_sales_return

			ret = make_sales_return(name)
			ret.flags.ignore_permissions = True
			ret.insert()

		for key in ("M", "Administrator"):
			_r, err = as_user(key, desk_return_of, o9w)
			blocked(f"W9g 'Đã hoàn thành': {key} tạo phiếu trả từ Desk bị chặn", err, exc=frappe.PermissionError)
		ok("W9h Không có chứng từ trả nào", not frappe.db.exists("POS Invoice", {"is_return": 1, "return_against": ["in", [o9c, o9w]]}))

		print("== W10. Bịt lối vòng 'Trả đơn' ==")
		o10 = paid([(code["DRK"], 1), (code["WTR"], 1)])
		a = snap()
		for c0 in ("DRK", "WTR"):
			_r, err = as_user("A1", RA.return_order, o10, [{"row": row_of(o10, code[c0]), "qty": 1}], "ZZTEST", frappe.generate_hash(length=24))
			blocked(f"W10a Trả {c0} của đơn 'Đã làm' có món pha chế: chặn", err, "vui lòng dùng Hủy đơn")

		def desk_return():
			from erpnext.accounts.doctype.pos_invoice.pos_invoice import make_sales_return

			ret = make_sales_return(o10)
			ret.flags.ignore_permissions = True
			ret.insert()

		_r, err = as_user("M", desk_return)
		ok("W10b Tạo phiếu trả từ Desk: chặn", err is not None, str(err))
		o10b = paid([(code["DRK"], 1)])
		det = must("A1", P.get_order_detail, o10b)
		ok("W10c Đơn 'Đã làm' có món pha chế: ẩn 'Trả đơn', chỉ còn 'Hủy đơn'", not det["can_return"] and det["return_hidden"]
			and det["can_cancel_prepared"], det["return_block_reason"])
		must("A1", P.resolve_open_order, o10b, "Không thực hiện được", "ZZTEST")
		det = must("A1", P.get_order_detail, o10b)
		_r, err = as_user("A1", RA.return_order, o10b, [{"row": row_of(o10b, code["DRK"]), "qty": 1}], "ZZTEST", frappe.generate_hash(length=24))
		ok("W10d Đã pha rồi 'Không thực hiện được': không trả để hoàn nguyên liệu được nữa", not det["can_return"] and err is not None, str(err))
		live.append(o10b)
		_r, err = cancel(o10)
		passed("W10e Đơn hỗn hợp ở trên hủy được", err)
		dead.append(o10)

		print("== W11. Đồng thời ==")

		def parallel(jobs):
			site, sites_path, out, barrier = frappe.local.site, frappe.local.sites_path, {}, threading.Barrier(len(jobs))
			frappe.db.commit()

			def worker(label, user, fn):
				frappe.init(site=site, sites_path=sites_path)
				frappe.connect()
				frappe.set_user(user)
				try:
					barrier.wait(30)
					fn()
					frappe.db.commit()
					out[label] = None
				except Exception as e:  # noqa: BLE001
					frappe.db.rollback()
					out[label] = e
				finally:
					frappe.destroy()

			threads = [threading.Thread(target=worker, args=j) for j in jobs]
			for th in threads:
				th.start()
			for th in threads:
				th.join(90)
			frappe.db.commit()
			return out

		a = snap()
		o11 = paid([(code["DRK"], 1)])
		out = parallel([(u, u, lambda: P.cancel_prepared_order(o11, "Pha nhầm", refund_confirmed=1)) for u in (users["M"], "Administrator")])
		ok("W11a Hai máy cùng hủy: đúng một thành công, một phiếu, trừ một lần", sum(e is None for e in out.values()) == 1
			and len(entries_of(o11)) == 1 and moved(a, snap(), ING=(-2, -2), ICE=(-1, -1)), str(out))
		dead.append(o11)
		a = snap()
		o11b = paid([(code["DRK"], 1)])
		out = parallel([("hủy", users["M"], lambda: P.cancel_prepared_order(o11b, "Pha nhầm", refund_confirmed=1)),
			("giao", users["M"], lambda: P.set_kitchen_status(o11b, "Đã hoàn thành"))])
		d11 = doc(o11b)
		won = d11.docstatus == 2 and d11.custom_kitchen_status == "Đã làm" and len(entries_of(o11b)) == 1
		lost = d11.docstatus == 1 and d11.custom_kitchen_status == "Đã hoàn thành" and not entries_of(o11b)
		ok("W11b Hủy đúng lúc chuyển 'Đã hoàn thành': chỉ một bên thắng, dữ liệu nhất quán", sum(e is None for e in out.values()) == 1
			and (won or lost), f"{out} / {d11.docstatus} {d11.custom_kitchen_status}")
		(dead if won else live).append(o11b)

		print("== W12. Field chỉ đọc + bộ lọc danh sách ==")

		def tamper():
			inv = doc(o9c)
			inv.custom_prepared_cancel = 1
			inv.flags.ignore_permissions = True
			inv.save()

		_r, err = as_user("M", tamper)
		ok("W12a Sửa tay cờ trên đơn đã thanh toán: chặn", err is not None and not doc(o9c).custom_prepared_cancel, str(err))
		o12 = draft([(code["WTR"], 1)])

		def tamper_draft():
			inv = doc(o12)
			inv.update({"custom_prepared_cancel": 1, "custom_prepared_cancel_reason": "Pha nhầm", "custom_cancelled_by": users["M"],
				"custom_waste_entry": d1.custom_waste_entry, "custom_recreated_from": o1})
			inv.flags.ignore_permissions = True
			inv.save()

		as_user("M", tamper_draft)
		d12 = doc(o12)
		ok("W12b Nhập tay trên đơn nháp / REST / Amend: server bỏ giá trị", not d12.custom_prepared_cancel and not d12.custom_prepared_cancel_reason
			and not d12.custom_cancelled_by and not d12.custom_waste_entry and not d12.custom_recreated_from)
		must("A1", P.cancel_draft_order, o12, 0, "Khách đổi ý")
		meta = frappe.get_meta("POS Invoice")
		std = [f.fieldname for f in meta.fields if f.in_standard_filter]
		i = std.index("custom_kitchen_status")
		# 2026-12-25: ô tích "Có tiền về sau khi hủy" đã bỏ khỏi thanh lọc (field + thông báo cho quản lý còn).
		ok("W12c Thanh lọc: hai ô mới ngay sau 'Trạng thái pha chế', ô cũ còn đủ, không còn 'Có tiền về sau khi hủy'",
			std[i + 1:i + 3] == ["custom_prepared_cancel", "custom_prepared_cancel_reason"] and "pos_profile" in std and "custom_late_payment" not in std, str(std))
		ok("W12d Mọi field mới: chỉ đọc, không chép khi nhân bản", all(meta.get_field(f).read_only and meta.get_field(f).no_copy
			for f in (*W.CANCEL_FIELDS, W.RECREATED_FIELD)))
		flagged = {n for n in dead if doc(n).custom_prepared_cancel}

		def listed(key, **filters):
			return set(must(key, lambda: frappe.get_list("POS Invoice", filters={"custom_prepared_cancel": 1, **filters}, pluck="name", limit=0)))

		ok("W12e Lọc 'Hủy sau pha chế' + POS Profile: đúng các đơn loại này, không lẫn đơn hủy khi 'Chưa làm' / chỉ nước suối",
			listed("Administrator", pos_profile=A["pos_profile"]) == flagged and not flagged & {o9, o3, o3b, o12})
		ok("W12f Kết hợp Lý do hủy", listed("Administrator", pos_profile=A["pos_profile"], custom_prepared_cancel_reason="Khách đổi ý") == {o1})
		open_shift("MB", "B")
		fake_b = paid([(shops["B"]["item"], 1)], key="MB", shop_key="B", prepared=False)
		must("MB", P.set_kitchen_status, fake_b, "Đã làm")
		_r, err = cancel(fake_b, "MB")
		passed("W12g Quán B: ly không quản lý tồn -> hủy được, có cờ, không cần phiếu", err, doc(fake_b).custom_prepared_cancel == 1
			and not doc(fake_b).custom_waste_entry)
		ok("W12h Quản lý A lọc chỉ thấy đơn chi nhánh mình", listed("M") == flagged, str(listed("M") ^ flagged))

		print("== W13. Trang khách /order ==")
		qr = frappe.get_doc({"doctype": "MYPOS Order QR", "branch": A["branch"], "enabled": 1}).insert(ignore_permissions=True)
		frappe.db.commit()
		frappe.local.request_ip = "127.0.0.9"
		tok = must("Guest", C.login, qr.token, "0987" + str(int(time.time()))[-6:], f"{t} Khach")["session_token"]
		guest_customer = frappe.get_all("Customer", filters={"customer_name": f"{t} Khach"}, pluck="name")[0]
		frappe.db.set_value("POS Invoice", {"name": ["in", [o1, o9]]}, {"customer": guest_customer, "order_channel": "QR", "qr_source": qr.name},
			update_modified=False)
		frappe.db.commit()
		mine = {x["invoice_name"]: x for x in must("Guest", C.get_my_orders, tok)}
		v = mine.get(o1) or {}
		ok("W13a Khách thấy 'Đã hủy' + hướng dẫn liên hệ, không lộ lý do / nhân viên", v.get("stage") == "cancelled" and v.get("stage_label") == "Đã hủy"
			and v.get("stage_message") and "Khách đổi ý" not in json.dumps(v, ensure_ascii=False, default=str) and users["M"] not in json.dumps(v, default=str), str(v)[:300])
		ok("W13b Đơn hủy khi 'Chưa làm' vẫn không liệt kê (như trước)", o9 not in mine)
		frappe.db.set_value("POS Invoice", {"name": ["in", [o1, o9]]}, {"customer": A["walk_in"], "order_channel": "POS", "qr_source": None},
			update_modified=False)
		frappe.db.commit()

		print("== W14. Hủy + tạo lại: giỏ mở ra chưa ghi gì, Thoát / F5, lỗi giữa chừng ==")
		mix = [(code["DRK"], 1), (code["WTR"], 1)]
		o14 = paid(mix, order_note="ít đá")
		mix_amount = R.invoice_amount(doc(o14))
		water = R.invoice_amount(doc(o9w))
		st = state(o14)
		data = must("A1", P.get_recreate_data, o14, json.dumps([{"row": row_of(o14, code["WTR"]), "restock": 1}]))
		ok("W14a Dữ liệu điền giỏ: đủ món, ghi chú, tiền đơn cũ, tồn cộng thêm chỉ của nước suối; không giá / quà",
			{x["item_code"]: x["qty"] for x in data["lines"]} == {code["DRK"]: 1, code["WTR"]: 1} and data["order_note"] == "ít đá"
			and data["amount"] == mix_amount and data["stock_bonus"] == {code["WTR"]: 1} and not data["skipped"] and data["customer"] is None
			and all(set(x) == {"item_code", "item_name", "qty", "options"} for x in data["lines"]), str(data)[:500])
		none = must("A1", P.get_recreate_data, o14, json.dumps([{"row": row_of(o14, code["WTR"]), "restock": 0}]))
		ok("W14b Chọn 'Không hoàn': không cộng tồn", none["stock_bonus"] == {}, str(none["stock_bonus"]))
		pv = must("A1", P.preview_pricing, json.dumps([{"item_code": code["WTR"], "qty": 1, "options": []}]), None, A["price_list"], recreate_of=o14)
		ok("W14c Xem trước trả đúng phần chênh", pv["recreate"] == {"old_amount": mix_amount, "amount": water, "difference": water - mix_amount}, str(pv.get("recreate")))
		ok("W14d Thoát / F5 / mất mạng sau khi mở giỏ: đơn cũ, kho, số đơn không đổi", state(o14) == st)
		frappe.db.set_value("Item", code["WTR"], "disabled", 1)
		frappe.db.commit()
		skip = must("A1", P.get_recreate_data, o14)
		frappe.db.set_value("Item", code["WTR"], "disabled", 0)
		frappe.db.commit()
		ok("W14e Món ngừng bán: bỏ qua, báo tên", [x["reason"] for x in skip["skipped"]] == ["ngừng bán"] and "WTR" in skip["skipped"][0]["item_name"], str(skip["skipped"]))
		_r, err = recreate(o14, [(code["WTR"], 1)], diff=0)
		blocked("W14f Số chênh khác số thu ngân đã thấy: từ chối, báo số mới", err, "số tiền đã thay đổi", "trả lại khách")
		_r, err = recreate(o14, [(code["DRK"], 1), (code["WTR"], 9999)], diff=1)
		blocked("W14g Đơn mới vượt tồn: từ chối", err)
		_r, err = recreate(o14, [])
		blocked("W14h Giỏ trống: từ chối", err, "chưa chọn món")
		_r, err = recreate(o14, mix, reason="")
		blocked("W14i Thiếu lý do: từ chối", err, "chọn lý do")
		keep = W.keep_change_row

		def broken_end(*_a):
			raise frappe.ValidationError("ZZTEST lỗi sau khi đơn mới đã submit")

		W.keep_change_row = broken_end
		try:
			_r, err = recreate(o14, mix)
		finally:
			W.keep_change_row = keep
		blocked("W14j Lỗi SAU khi hủy đơn cũ + tạo phiếu + submit đơn mới", err, "ZZTEST")
		ok("W14k ... mọi lần bị từ chối ở trên: đơn cũ, kho, số đơn y nguyên", state(o14) == st, f"{st}\n{state(o14)}")
		frappe.db.set_value("POS Opening Entry", opening, "status", "Closed", update_modified=False)
		frappe.db.commit()
		for key in ("A1", "Administrator"):
			_r, err = recreate(o14, mix, key=key)
			blocked(f"W14l Ca không còn mở: {key} không tạo lại được", err, "ca")
		frappe.db.set_value("POS Opening Entry", opening, "status", "Open", update_modified=False)
		frappe.db.commit()

		print("== W17. Tiền: bằng / cao hơn / thấp hơn x đơn cũ tiền mặt / chuyển khoản ==")
		wtr_up = 2 * water
		cases = (("bằng", mix, 0, dict(ING=(-4, -2), ICE=(-2, -1), WTR=(-1, 0))),
			("cao hơn", [(code["DRK"], 1), (code["WTR"], 3)], wtr_up, dict(ING=(-4, -2), ICE=(-2, -1), WTR=(-3, 0))),
			("thấp hơn", [(code["WTR"], 1)], water - mix_amount, dict(ING=(-2, -2), ICE=(-1, -1), WTR=(-1, 0))))
		made = {}
		for bank in (False, True):
			way = "chuyển khoản" if bank else "tiền mặt"
			for label, lines, diff, stock in cases:
				a = snap()
				old = o14 if (not bank and label == "bằng") else paid(mix, bank=bank)
				if old == o14:
					a = {k: (v[0] + {"ING": 2, "ICE": 1, "WTR": 1}.get(k, 0), v[1]) for k, v in a.items()}
				res, err = recreate(old, lines, diff=diff)
				new = (res or {}).get("invoice_name")
				d0, dn = doc(old), doc(new) if new else None
				case = f"W17 {way}, đơn mới {label}"
				passed(f"{case}: đơn cũ hủy, đơn mới đã thanh toán, vào màn pha chế", err, dn and d0.docstatus == 2 and dn.docstatus == 1 and dn.status == "Paid"
					and dn.payment_status == "Đã thanh toán" and dn.owner == users["A1"] and dn.custom_kitchen_status == ("Đã làm" if len(lines) == 1 else "Chưa làm")
					and d0.custom_cancelled_by == users["A1"] and d0.custom_prepared_cancel == 1)
				if not dn:
					continue
				dead.append(old)
				made[(way, label)] = (old, new)
				amount = R.invoice_amount(dn)
				pays = {p.type: flt(p.amount) for p in dn.payments}
				want_bank = mix_amount if bank else 0
				ok(f"{case}: chênh {diff:,.0f} chỉ vào tiền mặt, không tính tiền hai lần", res["difference"] == diff == amount - mix_amount
					and pays.get("Bank", 0) == want_bank and pays.get("Cash", 0) == max(amount - want_bank, 0) and flt(dn.change_amount) == max(want_bank - amount, 0),
					f"{pays} thối {dn.change_amount} / {amount}")
				ok(f"{case}: kho đúng, một phiếu hao hụt", moved(a, snap(), **stock) and len(entries_of(old)) == 1, f"{a} -> {snap()}")
				det_old, det_new = must("A1", P.get_order_detail, old), must("A1", P.get_order_detail, new)
				ok(f"{case}: hai đơn liên kết hai chiều", det_old["recreated_to"] == {"name": new, "docstatus": 1}
					and det_new["recreated_from"] == {"name": old, "docstatus": 2} and not det_old["can_cancel_prepared"], str((det_old["recreated_to"], det_new["recreated_from"])))
		if ("tiền mặt", "bằng") in made:
			old, done_new = made[("tiền mặt", "bằng")]
			_r, err = recreate(old, mix)
			blocked("W17z Bấm lần hai: báo mã đơn thay, không tạo thêm", err, "tạo lại thành đơn", done_new)
			ok("W17y Quản lý nhận thông báo kèm mã đơn mới", frappe.db.exists("Notification Log", {"for_user": users["M"], "document_name": old,
				"subject": ["like", f"%{done_new}%"]}))
			ok("W17x Màn pha chế có đơn mới, không có đơn cũ", (kit := {x["name"] for x in must("K", P.get_kitchen_orders)}) and done_new in kit and old not in kit)

		print("== W18. Tạo lại nhiều lần; khách chỉ có một đơn chuyển khoản bị giảm tiền ==")
		if ("chuyển khoản", "thấp hơn") in made:
			chain = made.pop(("chuyển khoản", "thấp hơn"))[1]
			res, err = recreate(chain, mix, diff=mix_amount - water)
			new = (res or {}).get("invoice_name")
			passed("W18a Tạo lại lần hai, đơn về giá đầu: tiền mặt thu lại đúng phần đã trả, chuyển khoản không đổi", err, new and not flt(doc(new).change_amount)
				and {p.type: flt(p.amount) for p in doc(new).payments if p.amount} == {"Bank": mix_amount})
			dead.append(chain)
			finish(new)
		for _old, new in made.values():
			finish(new)
		solo = frappe.get_doc({"doctype": "Customer", "customer_name": f"{t} Mot don", "customer_type": "Individual",
			"customer_group": grp.customer_group, "territory": grp.territory}).insert(ignore_permissions=True).name
		frappe.db.commit()
		old = paid(mix, bank=True, customer_name=solo)
		res, err = recreate(old, [(code["WTR"], 1)], diff=water - mix_amount, customer=solo, key="M")
		passed("W18b Quản lý tạo lại hộ: đơn mới vẫn thuộc chủ ca", err, res and doc(res["invoice_name"]).owner == users["A1"]
			and doc(old).custom_cancelled_by == users["M"])
		dead.append(old)
		finish(res["invoice_name"])
		walk = paid(mix, bank=True)
		res, err = recreate(walk, [(code["WTR"], 1)], diff=water - mix_amount)
		passed("W18c Khách lẻ, chuyển khoản, đơn mới thấp hơn (gộp chung nhiều đơn khi đóng ca)", err)
		dead.append(walk)
		finish(res["invoice_name"])

		print("== W19. Đổi điểm, hàng tặng, thẻ bàn ==")
		p0 = points()
		big = [(code["DRK"], 2), (code["WTR"], 1)]
		cap = int(p0)
		probe = must("A1", P.preview_pricing, json.dumps([{"item_code": k, "qty": q, "options": []} for k, q in big]), member, A["price_list"])
		use = min(cap, probe["max_redeem_points"])
		old = paid(big, customer_name=member, redeem_points=use, order_type="Dine In", buzzer=A["buzzers"][0])
		ok("W19a (chuẩn bị) đơn có quà, đổi điểm, thẻ bàn", use > 0 and cint(doc(old).redeemed_points) == use and any(cint(r.is_free_item) for r in doc(old).items))
		data = must("A1", P.get_recreate_data, old)
		ok("W19b Giỏ giữ khách, loại đơn, số điểm, thẻ bàn; không chép quà", data["customer"]["name"] == member and data["order_type"] == "Dine In"
			and data["redeemed_points"] == use and data["buzzer"]["name"] == A["buzzers"][0]
			and {x["item_code"] for x in data["lines"]} == {code["DRK"], code["WTR"]}, str(data)[:400])
		pv = must("A1", P.preview_pricing, json.dumps([{"item_code": k, "qty": q, "options": []} for k, q in big]), member, A["price_list"], use, recreate_of=old)
		ok("W19c Xem trước: đủ điểm dù điểm đang bị đơn cũ giữ, không chênh lệch", pv["recreate"]["difference"] == 0, str(pv["recreate"]))
		card = next(x for x in must("A1", P.get_buzzers, A["branch"]) if x["name"] == A["buzzers"][0])
		ok("W19d Thẻ đang giữ cho chính đơn cũ (giao diện vẫn cho chọn)", card["used_by"] == old, str(card))
		res, err = recreate(old, big, customer=member, points=use, order_type="Dine In", buzzer=A["buzzers"][0])
		new = (res or {}).get("invoice_name")
		dn = doc(new) if new else None
		passed("W19e Tạo lại: giữ điểm đã đổi, có quà mới, giữ thẻ bàn", err, dn and cint(dn.redeemed_points) == use and dn.buzzer == A["buzzers"][0]
			and any(cint(r.is_free_item) and r.item_code == code["GFT"] for r in dn.items) and res["difference"] == 0)
		dead.append(old)
		own = flt(frappe.db.sql("select sum(loyalty_points) from `tabLoyalty Point Entry` where customer=%s and invoice=%s", (member, new))[0][0])
		ok("W19f Điểm khách = trước khi mua + phát sinh của riêng đơn mới", points() == p0 + own, f"{p0} + {own} / {points()}")
		card = next(x for x in must("A1", P.get_buzzers, A["branch"]) if x["name"] == A["buzzers"][0])
		ok("W19g Thẻ chuyển sang đơn mới", card["used_by"] == new and frappe.db.get_value("MYPOS Buzzer", A["buzzers"][0], "status") == "Đang dùng", str(card))
		finish(new)
		old = paid(mix, customer_name=member, order_type="Dine In", buzzer=A["buzzers"][0])
		other = paid([(code["DRK"], 1)], order_type="Dine In", buzzer=A["buzzers"][1])
		st = state(old)
		_r, err = recreate(old, mix, customer=member, order_type="Dine In", buzzer=A["buzzers"][1])
		blocked("W19h Đổi sang thẻ đơn khác đang giữ: từ chối", err, "đang giữ")
		ok("W19i ... đơn cũ còn nguyên, vẫn giữ thẻ", state(old) == st)
		finish(old)
		finish(other)

		finish(paid(big, customer_name=solo))  # đơn thường có quà: đối chứng cho W15d

		print("== W20. Đồng thời ==")
		old = paid(mix)
		a, count = snap(), frappe.db.count("POS Invoice", {"pos_profile": A["pos_profile"]})
		body = json.dumps([{"item_code": k, "qty": q, "options": []} for k, q in mix])
		again = lambda: P.recreate_prepared_order(old, "Pha nhầm", items=body, order_type="Take Away", price_list=A["price_list"], expected_difference=0)  # noqa: E731
		out = parallel([("thu ngân", users["A1"], again), ("quản lý", users["M"], again)])
		ok("W20a Hai máy cùng tạo lại một đơn: đúng một máy được, một đơn mới, một phiếu", sum(e is None for e in out.values()) == 1
			and frappe.db.count("POS Invoice", {"pos_profile": A["pos_profile"]}) == count + 1 and len(entries_of(old)) == 1
			and moved(a, snap(), ING=(-2, -2), ICE=(-1, -1)), str(out))
		dead.append(old)
		finish(W.replacement_of(old).name)
		old = paid(mix)
		must("A1", P.get_recreate_data, old)
		must("M", P.set_kitchen_status, old, "Đã hoàn thành")
		st = state(old)
		_r, err = recreate(old, mix)
		blocked("W20b Bấm 'Đã hoàn thành' lúc giỏ đang mở: từ chối, báo rõ", err, "đã hoàn thành", "tải lại")
		ok("W20c ... không đổi gì", state(old) == st)
		live.append(old)

		print("== W21. SePay: giao dịch cũ theo đơn mới ==")
		from frappe.utils.password import get_decrypted_password

		from mypos.mypos.doctype.sepay import sepay as S
		from mypos.selfcheck.sepay_sign import webhook_request

		secret = get_decrypted_password("Branch", A["branch"], "sepay_webhook_secret")

		def hook(pay_code, amount, tid):
			req, fd = getattr(frappe.local, "request", None), frappe.local.form_dict
			frappe.local.request = webhook_request({"id": tid, "content": pay_code, "transferAmount": amount, "transferType": "in", "gateway": "ZZTEST",
				"referenceCode": f"ZZ{tid}", "transactionDate": str(now_datetime())[:19]}, secret)
			frappe.local.request_ip = "127.0.0.8"
			try:
				return as_user("Guest", S.sepay_webhook)
			finally:
				frappe.local.request, frappe.local.form_dict = req, fd

		old = draft(mix)
		pay_code = must("A1", P.generate_qr, old)["payment_code"]
		tid = f"ZZW{int(time.time())}"
		_r, err = hook(pay_code, mix_amount, tid)
		passed("W21a (chuẩn bị) đơn trả bằng VietQR", err, doc(old).docstatus == 1)
		must("K", P.set_kitchen_status, old, "Đã làm")
		res, err = recreate(old, mix)
		new = (res or {}).get("invoice_name")
		passed("W21b Đơn mới mang giao dịch cũ (mã giao dịch + nhật ký), không cờ cần xử lý", err, new and doc(new).transaction_ref == doc(old).transaction_ref == tid
			and tid in (doc(new).sepay_payment_log or "") and not doc(new).payment_code and not (must("A1", P.get_order_detail, new)["payment_review"] or {}).get("pending"))
		dead.append(old)
		res, err = hook(pay_code, mix_amount, tid)
		passed("W21c SePay gửi lại giao dịch cũ: đã xử lý, không báo 'tiền về sau khi hủy'", err, res.get("already_processed") and res.get("invoice_name") == new
			and not cint(doc(old).custom_late_payment) and not cint(doc(new).custom_late_payment), str(res))
		res, err = hook(pay_code, mix_amount, tid + "B")
		passed("W21d Giao dịch KHÁC bằng mã QR cũ: 'Thanh toán trùng' trên đơn mới, không ghi vào đơn cũ", err, res.get("needs_review")
			and not cint(doc(old).custom_late_payment) and (must("M", P.get_order_detail, new)["payment_review"] or {}).get("kind") == "duplicate", str(res))
		finish(new)

		print("== W22. Đơn khách đặt từ /order ==")
		old = paid(mix, bank=True)
		sid = frappe.db.get_value("POS Invoice", old, "guest_session") or "zztest-sid"
		frappe.db.set_value("POS Invoice", old, {"customer": guest_customer, "customer_name": f"{t} Khach", "order_channel": "QR", "qr_source": qr.name,
			"guest_session": sid}, update_modified=False)
		frappe.db.commit()
		data = must("A1", P.get_recreate_data, old)
		_r, err = recreate(old, mix, points=1)
		blocked("W22a Đơn QR: không đổi điểm", err, "không đổi điểm")
		res, err = recreate(old, mix, customer=member)
		new = (res or {}).get("invoice_name")
		dn = doc(new) if new else None
		passed("W22b Đơn mới giữ kênh QR, đúng khách, đúng phiên (bỏ qua khách client gửi)", err, data["order_channel"] == "QR" and dn and dn.customer == guest_customer
			and dn.order_channel == "QR" and dn.qr_source == qr.name and dn.guest_session == sid)
		dead.append(old)
		mine = {x["invoice_name"]: x for x in must("Guest", C.get_my_orders, tok)}
		short = "#" + new.split("-")[-1]
		ok("W22c Điện thoại khách: đơn mới đang làm, đơn cũ 'Đã thay bằng đơn #...'", mine.get(new, {}).get("stage") == "queued"
			and mine.get(old, {}).get("stage_label") == f"Đã thay bằng đơn {short}" and short in mine[old]["stage_message"], str(mine.get(old))[:300])
		finish(new)

		print("== W15. Đóng ca ==")
		from erpnext.accounts.doctype.pos_closing_entry.pos_closing_entry import make_closing_entry_from_opening

		before = snap()

		def close():
			ce = make_closing_entry_from_opening(frappe.get_doc("POS Opening Entry", opening))
			ce.insert()
			ce.submit()
			return ce.name

		ce_name, err = as_user("A1", close)
		passed("W15a Thu ngân đóng ca được", err)
		if ce_name:
			closings.append(ce_name)
			ce = frappe.get_doc("POS Closing Entry", ce_name)
			in_shift = {r.pos_invoice for r in (ce.get("pos_invoices") or ce.get("pos_transactions") or [])}
			ok("W15b Ca gồm mọi đơn còn hiệu lực, không có đơn đã hủy", set(live) <= in_shift and not in_shift & set(dead), str(in_shift))
			expected = sum(R.invoice_amount(doc(n)) for n in live)
			cash = sum(flt(r.expected_amount) for r in ce.payment_reconciliation if r.mode_of_payment == A["mop_cash"])
			bank = sum(flt(r.expected_amount) for r in ce.payment_reconciliation if r.mode_of_payment == A["mop_bank"])
			want_bank = sum(bank_part(n) for n in live)
			ok("W15c Tiền ca: chuyển khoản = tiền đã vào tài khoản, tiền mặt = phần còn lại (đã trừ tiền trả lại khách)",
				bank == want_bank > 0 and cash == expected - want_bank, f"tiền mặt {cash} / {expected - want_bank}, chuyển khoản {bank} / {want_bank}")
			after = snap()
			# Hàng tặng (GFT) so riêng: hóa đơn gộp của ERPNext bỏ dòng tặng, kể cả đơn bán thường (docs/rules/stock.md, tồn đọng).
			if after["GFT"][0] != before["GFT"][0]:
				print(f"WARN tồn đọng có từ trước: hàng tặng không bị trừ kho khi đóng ca (GFT {before['GFT'][0]:g} -> {after['GFT'][0]:g}); "
					"gồm một đơn bán thường, không qua tạo lại")
			ok("W15d Khả dụng không đổi khi đóng ca (không trừ lần hai)", {k: v[0] for k, v in after.items() if k != "GFT"} == {k: v[0] for k, v in before.items() if k != "GFT"},
				f"{before} -> {after}")
			ok("W15e Sau đóng ca: sổ kho = khả dụng", all(x == y for x, y in after.values()), str(after))
			sold_drk = sum(flt(r.qty) for n in live for r in doc(n).items if r.item_code == code["DRK"])
			waste = {}
			for n in dead:
				if doc(n).custom_waste_entry:
					for k, q in se_items(doc(n).custom_waste_entry).items():
						waste[k] = waste.get(k, 0) + q
			ok("W15f Tổng ING đã xuất = bán + hao hụt, mỗi đơn đúng một lần", 200 - after["ING"][1] == sold_drk * 2 + waste[code["ING"]],
				f"{200 - after['ING'][1]} / {sold_drk * 2} + {waste.get(code['ING'])}")
			sis = [x for lg in frappe.get_all("POS Invoice Merge Log", filters={"pos_closing_entry": ce_name},
				fields=["consolidated_invoice", "consolidated_credit_note"]) for x in lg.values() if x]
			revenue = sum(flt(x.rounded_total or x.grand_total) for x in frappe.get_all("Sales Invoice", filters={"name": ["in", sis]},
				fields=["rounded_total", "grand_total"]))
			ok("W15g Doanh thu gộp chỉ tính đơn còn hiệu lực", revenue == expected, f"{revenue} / {expected}")
			accounts = {m: frappe.db.get_value("Mode of Payment Account", {"parent": m, "company": company}, "default_account") for m in (A["mop_cash"], A["mop_bank"])}

			def booked(account, names):
				return flt(frappe.db.sql("select sum(debit - credit) from `tabGL Entry` where account=%s and voucher_no in %s and is_cancelled=0",
					(account, names))[0][0])

			ok("W15j Sổ cái: tiền mặt và ngân hàng khớp tiền ca", booked(accounts[A["mop_cash"]], sis) == cash and booked(accounts[A["mop_bank"]], sis) == bank,
				f"{booked(accounts[A['mop_cash']], sis)} / {cash}; {booked(accounts[A['mop_bank']], sis)} / {bank}")
			debt = [(x.name, x.outstanding_amount, booked(x.debit_to, [x.name])) for x in frappe.get_all("Sales Invoice", filters={"name": ["in", sis]},
				fields=["name", "outstanding_amount", "debit_to"])]
			ok("W15k Không hóa đơn gộp nào còn công nợ (kể cả khách chỉ có một đơn chuyển khoản + tiền trả lại)",
				all(not flt(o) and not g for _n, o, g in debt), str(debt))
			gl = flt(frappe.db.sql("""select sum(debit - credit) from `tabGL Entry` where account=%s and cost_center=%s and is_cancelled=0""",
				(extra["account"], extra["cc"]))[0][0])
			value = sum(flt(frappe.db.get_value("Stock Entry", doc(n).custom_waste_entry, "total_outgoing_value")) for n in dead if doc(n).custom_waste_entry)
			ok("W15h Tài khoản hao hụt + Cost Center chi nhánh = tổng giá trị các phiếu", gl == value > 0, f"{gl} / {value}")
			_r, err = cancel(done_new)
			blocked("W15i Đơn thuộc ca đã đóng: chặn", err)
	except Exception:  # noqa: BLE001
		ok("Lỗi ngoài dự kiến", False)
		traceback.print_exc()
	finally:
		frappe.set_user("Administrator")
		frappe.db.rollback()
		for ce_name in closings:
			for _attempt in range(3):
				try:
					logs = frappe.get_all("POS Invoice Merge Log", filters={"pos_closing_entry": ce_name},
						fields=["name", "consolidated_invoice", "consolidated_credit_note"])
					ce = frappe.get_doc("POS Closing Entry", ce_name)
					if ce.docstatus == 1:
						ce.flags.ignore_permissions = True
						ce.cancel()
					for lg in logs:
						sis = [si for si in (lg.consolidated_credit_note, lg.consolidated_invoice) if si and frappe.db.exists("Sales Invoice", si)]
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
		if extra.get("lp"):
			frappe.db.sql("update `tabCustomer` set loyalty_program=null, loyalty_program_tier=null where loyalty_program=%s", extra["lp"])
		for s in shops.values():
			zz_test_shop("drop", s["tag"], quiet=False)
		if shops.get("A"):
			zz_stock_fixture(shops["A"], "drop")
		for dt, name in (("Loyalty Program", extra.get("lp")), ("Account", extra.get("account")), ("Account", extra.get("bank")), ("Cost Center", extra.get("cc"))):
			if not name:
				continue
			try:
				if dt == "Loyalty Program":
					frappe.db.delete("Loyalty Point Entry", {"loyalty_program": name})
				frappe.delete_doc(dt, name, force=1, ignore_permissions=True)
				frappe.db.commit()
			except Exception as ex:  # noqa: BLE001
				frappe.db.rollback()
				print(f"WARN chưa xóa được {dt} {name}: {str(ex)[:160]}")
		for email in list(users.values()):
			delete_user(email)
		tag = (shops.get("A") or {}).get("tag") or "ZZTEST-?"
		left = {dt: n for dt, field in (("Stock Ledger Entry", "item_code"), ("Stock Entry Detail", "item_code"), ("GL Entry", "account"),
			("Account", "name"), ("Cost Center", "name"), ("POS Invoice", "pos_profile"), ("Item", "name"))
			if (n := frappe.db.count(dt, {field: ["like", f"{tag}%"]}))}
		ok("W16 Dọn sạch dữ liệu thử", not left, str(left))

	fails = [c for c, r in results if not r]
	print(f"KẾT QUẢ: {'PASS' if not fails else 'FAIL'} ({len(results) - len(fails)}/{len(results)})" + (f" — lỗi: {', '.join(fails)}" if fails else ""))
	return {"ok": not fails, "results": results}
