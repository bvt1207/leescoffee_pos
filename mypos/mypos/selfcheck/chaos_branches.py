def check_chaos_branches():
	"""Test "phá" nhóm A — nhiều chi nhánh chạy song song (2026-12-09).

	    bench --site <site> execute mypos.selfcheck.chaos_branches.check_chaos_branches

	A1 3 chi nhánh (3 thu ngân), mỗi nơi 2 luồng x 4 đơn tạo + thu tiền song song: không trùng số đơn, không lẫn kho / ca / profile,
	   tiền từng chi nhánh khớp.
	A2 thu ngân / quản lý A thao tác đơn của B qua API (tạo, thu tiền, hủy, trả, pha chế, xử lý, QR, chi tiết); dùng Price List của B.
	A3 một user mở ca ở 2 chi nhánh; 2 user cùng 1 profile; bấm đúp mở ca (song song).
	A4 cùng số thẻ bàn ở 2 chi nhánh; gán thẻ của chi nhánh khác.
	A5 đóng ca đồng thời 3 chi nhánh: phiếu đóng ca + Merge Log đúng đơn, tiền theo Mode of Payment khớp.
	A6 đóng ca khi còn nháp / chưa pha chế / đơn QR đang chờ; đóng ca 2 lần; ca mở từ hôm qua.
	"""
	import re
	import traceback

	import frappe
	from frappe.utils import add_days, flt, get_datetime, nowdate

	from mypos.mypos.api import pos_api as P
	from mypos.mypos.api import return_api as RA
	from mypos.selfcheck.chaos_common import Ctx, err_text, is_denied

	c = Ctx("A (nhiều chi nhánh)")
	ORDERS_PER_THREAD, THREADS_PER_BRANCH = 4, 2

	def opening_of(profile, user=None):
		f = {"pos_profile": profile, "status": "Open", "docstatus": 1}
		if user:
			f["user"] = user
		return frappe.get_all("POS Opening Entry", filters=f, pluck="name")

	frappe.set_user("Administrator")
	try:
		A = c.shop("A", stock={"STK": {"qty": 100, "menu": 1, "kitchen": 0}}, flags={"CF": 0})
		B = c.shop("B", flags={"CF": 0})
		C = c.shop("C", flags={"CF": 0})
		c.mkuser("CA", ["POS CASHIER"], ["A"])
		c.mkuser("CA2", ["POS CASHIER"], ["A"])
		c.mkuser("MA", ["POS MANAGER"], ["A"])
		c.mkuser("CB", ["POS CASHIER"], ["B"])
		c.mkuser("CC", ["POS CASHIER"], ["C"])
		c.mkuser("X", ["POS CASHIER"], ["A", "B"])

		print("== A3. Mở ca: một user 2 chi nhánh, 2 user 1 profile, bấm đúp ==")
		xa, e = c.open_shift("X", "A")
		c.ok("A3a X (thuộc A + B) mở ca ở A", xa is not None, err_text(e))
		xb, e = c.open_shift("X", "B")
		c.note("A3b", f"X mở ca thứ hai ở B khi ca A còn mở: {'ĐƯỢC (' + xb + ')' if xb else 'BỊ CHẶN: ' + err_text(e)}")
		# Câu 10 (2026-12-10): khóa hành vi — một thu ngân chỉ có MỘT ca Open (ERPNext chặn). Chạy 3 chi nhánh cùng lúc = 3 tài khoản.
		c.ok("A3b1 một user KHÔNG mở được ca thứ hai ở chi nhánh khác khi ca đầu còn mở", xb is None and e is not None
			and len(frappe.get_all("POS Opening Entry", filters={"user": c.uid("X"), "status": "Open", "docstatus": 1})) == 1, err_text(e))
		msg = str(e or "")
		vietnamese = bool(re.search(r"[ăâđêôơưáàảãạéèẻẽẹíìỉĩịóòỏõọúùủũụýỳỷỹỵ]", msg.lower()))
		c.ok("A3b2 thông báo chặn bằng tiếng Việt, nêu ca đang mở", vietnamese, f"thông báo hiện tại: {msg[:160]!r}")
		if xb:
			r, e = c.draft("X", "B")
			c.note("A3b'", f"X tạo đơn ở B trong ca B: {(r or {}).get('invoice_name') or err_text(e)}; resolve_pos_profile_name của X = "
				f"{frappe.get_all('POS Profile User', filters={'user': c.uid('X'), 'default': 1}, pluck='parent')}")
			if r:
				c.as_user("X", P.cancel_draft_order, r["invoice_name"], 0, "Nhập sai đơn", None)
		for sh in (xa, xb):
			if sh:
				_ce, e = c.close("X", sh)
				if e:
					c.ok(f"A3 dọn: đóng ca {sh} của X", False, err_text(e))

		def open_job(key, shop_key):
			s = c.shops[shop_key]

			def _f():
				from frappe.utils import now_datetime

				doc = frappe.get_doc({"doctype": "POS Opening Entry", "pos_profile": s["pos_profile"], "company": s["company"],
					"user": c.uid(key), "period_start_date": now_datetime(), "posting_date": nowdate(),
					"balance_details": [{"mode_of_payment": s["mop_cash"], "opening_amount": 0}]})
				doc.insert()
				doc.submit()
				return doc.name
			return _f

		out = c.parallel([("o1", "CC", open_job("CC", "C")), ("o2", "CC", open_job("CC", "C")), ("o3", "CC", open_job("CC", "C"))])
		opens = opening_of(C["pos_profile"])
		c.ok("A3c bấm đúp mở ca (3 request song song) -> đúng 1 ca Open", len(opens) == 1,
			f"{len(opens)} ca mở: {opens} / {[(k, v[0], err_text(v[1]) if v[0] != 'ok' else v[1]) for k, v in out.items()]}")
		for extra in opens[1:]:
			doc = frappe.get_doc("POS Opening Entry", extra)
			doc.flags.ignore_permissions = True
			doc.cancel()
			frappe.db.commit()
		shift = {"C": opens[0] if opens else None}
		shift["A"], e = c.open_shift("CA", "A")
		if e:
			raise e
		shift["B"], e = c.open_shift("CB", "B")
		if e:
			raise e
		_s, e = c.open_shift("CA2", "A")
		c.ok("A3d CA2 mở ca A khi CA đang mở -> chặn", e is not None and len(opening_of(A["pos_profile"])) == 1, err_text(e))

		print("== A1. 3 chi nhánh bán song song ==")
		stk = A["fixture"]["codes"]["STK"]

		def sell_job(key, shop_key):
			s = c.shops[shop_key]

			def _f():
				names = []
				for i in range(ORDERS_PER_THREAD):
					code = stk if (shop_key == "A" and i % 2) else s["item"]
					res = P.create_draft_order([{"item_code": code, "qty": 1, "options": []}], "Take Away", branch_name=s["branch"],
						price_list=s["price_list"])
					frappe.db.commit()
					P.pay_cash(res["invoice_name"])
					frappe.db.commit()
					P.set_kitchen_status(res["invoice_name"], "Đã hoàn thành")
					frappe.db.commit()
					names.append(res["invoice_name"])
				return names
			return _f

		jobs = []
		for sk, key in (("A", "CA"), ("B", "CB"), ("C", "CC")):
			for t in range(THREADS_PER_BRANCH):
				jobs.append((f"{sk}{t}", key, sell_job(key, sk)))
		out = c.parallel(jobs, timeout=240)
		errs = {k: err_text(v[1]) for k, v in out.items() if v[0] != "ok"}
		c.ok("A1a mọi luồng bán xong không lỗi", not errs, str(errs))
		for k, v in out.items():
			if v[0] != "ok":
				tb = [ln for ln in (getattr(v[1], "chaos_tb", "") or "").splitlines() if "1020" in ln or "Error" in ln or "File" in ln]
				print("   traceback " + k + ": " + " | ".join(tb[-8:]))
				break
		made = {sk: [n for k, v in out.items() if k.startswith(sk) and v[0] == "ok" for n in v[1]] for sk in "ABC"}
		all_names = [n for v in made.values() for n in v]
		c.ok("A1b không trùng số đơn", len(all_names) == len(set(all_names)), f"{len(all_names)} đơn")
		mism = []
		for sk, names in made.items():
			s = c.shops[sk]
			wh = frappe.db.get_value("POS Profile", s["pos_profile"], "warehouse")
			for n in names:
				d = frappe.db.get_value("POS Invoice", n, ["pos_profile", "owner", "set_warehouse", "status"], as_dict=True)
				iw = set(frappe.get_all("POS Invoice Item", filters={"parent": n}, pluck="warehouse"))
				if d.pos_profile != s["pos_profile"] or d.owner != c.uid({"A": "CA", "B": "CB", "C": "CC"}[sk]) or d.set_warehouse != wh or iw != {wh}:
					mism.append(f"{n}: {d} {iw}")
		c.ok("A1c mỗi đơn đúng POS Profile / thu ngân / kho của chi nhánh mình", not mism, str(mism[:3]))
		for sk, names in made.items():
			s = c.shops[sk]
			total = flt(sum(flt(frappe.db.get_value("POS Invoice", n, "rounded_total")) for n in names))
			expect = sum(10000 if frappe.db.get_value("POS Invoice Item", {"parent": n}, "item_code") == stk else 30000 for n in names)
			c.ok(f"A1d tiền chi nhánh {sk} khớp ({len(names)} đơn)", total == expect, f"{total} vs {expect}")

		print("== A2. Thao tác chéo chi nhánh qua API ==")
		bd, e = c.draft("CB", "B")
		b_draft = bd["invoice_name"]
		b_paid = made["B"][0] if made["B"] else None
		b_todo = c.sell("CB", "B", done=False, items=[{"item_code": B["item_options"], "qty": 1, "options": []}])
		cases = [
			("pay_cash nháp B", "CA", P.pay_cash, (b_draft,)),
			("cancel_draft_order nháp B", "CA", P.cancel_draft_order, (b_draft, 1, "Nhập sai đơn", None)),
			("generate_qr nháp B", "CA", P.generate_qr, (b_draft,)),
			("get_order_detail đơn B", "CA", P.get_order_detail, (b_paid,)),
			("set_kitchen_status đơn B", "CA", P.set_kitchen_status, (b_todo, "Đã làm")),
			("resolve_open_order đơn B", "CA", P.resolve_open_order, (b_todo, "Không thực hiện được", "ZZ")),
			("get_return_options đơn B", "CA", RA.get_return_options, (b_paid,)),
			("return_order đơn B", "CA", RA.return_order, (b_paid, "[]", "ZZ", "zztest-" + frappe.generate_hash(length=10))),
			("quản lý A cancel_paid_order đơn B", "MA", P.cancel_paid_order, (b_todo, "Khách đổi ý", None)),
			("quản lý A resolve_open_order đơn B", "MA", P.resolve_open_order, (b_todo, "Không thực hiện được", "ZZ")),
			("quản lý A get_order_detail đơn B", "MA", P.get_order_detail, (b_paid,)),
		]
		for label, key, fn, args in cases:
			_r, e = c.as_user(key, fn, *args)
			c.ok(f"A2a {label} -> chặn (không tìm thấy / không quyền)", is_denied(e), err_text(e))
		row = frappe.db.get_value("POS Invoice", b_draft, ["docstatus", "payment_status"], as_dict=True)
		c.ok("A2b đơn B không bị đổi sau các lần gọi chéo", row.docstatus == 0 and row.payment_status == "Chưa thanh toán", str(row))
		_r, e = c.draft("CA", "B", branch_name=B["branch"], price_list=B["price_list"],
			items=[{"item_code": B["item"], "qty": 1, "options": []}])
		c.ok("A2c CA tạo đơn ở chi nhánh B (branch_name=B) -> chặn", e is not None, err_text(e))
		frappe.get_doc({"doctype": "Item Price", "item_code": A["item"], "price_list": B["price_list"], "price_list_rate": 1000,
			"selling": 1, "currency": frappe.db.get_value("Price List", B["price_list"], "currency")}).insert(ignore_permissions=True)
		frappe.db.commit()
		r, e = c.draft("CA", "A", price_list=B["price_list"])
		amt = (r or {}).get("amount")
		c.ok("A2d CA tạo đơn ở A nhưng gửi Price List của B (rẻ hơn) -> chặn / vẫn tính giá Price List của A", e is not None or amt == 30000,
			f"đơn {(r or {}).get('invoice_name')} giá {amt} ({err_text(e)})")
		if r:
			c.as_user("CA", P.cancel_draft_order, r["invoice_name"], 0, "Nhập sai đơn", None)
		pv, e = c.as_user("CA", P.preview_pricing, frappe.as_json([{"item_code": A["item"], "qty": 1, "options": []}]), None, B["price_list"])
		c.ok("A2e preview_pricing với Price List của B -> chặn / giá A", e is not None or flt((pv or {}).get("grand_total")) == 30000,
			f"{(pv or {}).get('grand_total')} ({err_text(e)})")
		r, e = c.draft("CA", "A", items=[{"item_code": B["item"], "qty": 1, "options": []}], price_list=B["price_list"])
		c.ok("A2f CA bán món của menu B (không có trong menu A) -> chặn", e is not None, f"{(r or {}).get('invoice_name')} ({err_text(e)})")
		if r:
			c.as_user("CA", P.cancel_draft_order, r["invoice_name"], 0, "Nhập sai đơn", None)
		cfg, e = c.as_user("CA", P.get_pos_config, B["branch"])
		c.ok("A2g A2h: CA gọi get_pos_config(branch_name=B) -> chặn", cfg is None and isinstance(e, frappe.PermissionError), err_text(e))
		cfg_own, e = c.as_user("CA", P.get_pos_config, A["branch"])
		c.ok("A2g2 CA gọi get_pos_config(branch_name=A, chi nhánh mình) -> được", bool(cfg_own), err_text(e))
		cfg_sm, e = c.as_user("Administrator", P.get_pos_config, B["branch"])
		c.ok("A2g3 Administrator xem cấu hình chi nhánh B -> được (không giới hạn)", bool(cfg_sm), err_text(e))
		bz, e = c.as_user("CA", P.get_buzzers, B["branch"])
		c.ok("A2h CA xem thẻ bàn của chi nhánh B (get_buzzers(branch_name=B)) -> chặn", e is not None,
			f"trả {len(bz or [])} thẻ của B" if bz is not None else err_text(e))
		c.as_user("CB", P.cancel_draft_order, b_draft, 0, "Nhập sai đơn", None)

		print("== A4. Thẻ bàn ==")
		num = frappe.db.get_value("MYPOS Buzzer", A["buzzers"][0], "buzzer_number")
		try:
			doc = frappe.get_doc({"doctype": "MYPOS Buzzer", "buzzer_number": num, "branch": B["branch"], "status": "Sẵn sàng"})
			doc.insert(ignore_permissions=True)
			frappe.db.commit()
			c.extra_cleanup.append(("MYPOS Buzzer", doc.name))
			e = None
		except Exception as ex:  # noqa: BLE001
			frappe.db.rollback()
			e = ex
		c.ok("A4a tạo thẻ bàn CÙNG số ở chi nhánh B (vd. 'Bàn 5' ở cả 2 quán)", e is None, err_text(e))
		r, e = c.draft("CA", "A", order_type="Dine In", buzzer=B["buzzers"][0])
		c.ok("A4b CA gán thẻ bàn của chi nhánh B -> chặn", e is not None, err_text(e))
		r1, e1 = c.draft("CA", "A", order_type="Dine In", buzzer=A["buzzers"][1])
		r2, e2 = c.draft("CA", "A", order_type="Dine In", buzzer=A["buzzers"][1])
		c.ok("A4c 2 đơn cùng thẻ bàn ở A -> đơn thứ 2 bị chặn", r1 and e2 is not None, f"{err_text(e1)} / {err_text(e2)}")
		for r in (r1, r2):
			if r:
				c.as_user("CA", P.cancel_draft_order, r["invoice_name"], 0, "Nhập sai đơn", None)

		def dine_job(buzzer):
			def _f():
				return P.create_draft_order([{"item_code": A["item"], "qty": 1, "options": []}], "Dine In", branch_name=A["branch"],
					price_list=A["price_list"], buzzer=buzzer)["invoice_name"]
			return _f

		out = c.parallel([("d1", "CA", dine_job(A["buzzers"][0])), ("d2", "CA", dine_job(A["buzzers"][0]))])
		held = frappe.get_all("POS Invoice", filters={"buzzer": A["buzzers"][0], "docstatus": 0}, pluck="name")
		c.ok("A4d 2 đơn song song cùng thẻ bàn -> chỉ 1 đơn giữ thẻ", len(held) == 1,
			f"{held} / {[(k, v[0], err_text(v[1]) if v[0] != 'ok' else v[1]) for k, v in out.items()]}")
		for n in held:
			c.as_user("CA", P.cancel_draft_order, n, 0, "Nhập sai đơn", None)

		print("== A6. Đóng ca khi còn đơn dở ==")
		r, e = c.draft("CA", "A")
		_ce, e = c.close("CA", shift["A"])
		c.ok("A6a còn đơn nháp -> chặn đóng ca", e is not None and "chưa thanh toán" in str(e), err_text(e))
		c.pay_cash("CA", r["invoice_name"])
		c.finish_kitchen(r["invoice_name"])
		todo = c.sell("CA", "A", done=False, items=[{"item_code": A["item_options"], "qty": 1, "options": []}])
		_ce, e = c.close("CA", shift["A"])
		c.ok("A6b còn đơn đã thu tiền 'Chưa làm' -> chặn đóng ca", e is not None, err_text(e))
		c.finish_kitchen(todo)
		from mypos.mypos.api import customer_order_api as Q

		tok = c.guest_login("A", "09" + "".join(str(int(ch, 16) % 10) for ch in frappe.generate_hash(length=8)))
		o, e = c.guest(Q.create_order, tok, frappe.as_json([{"item_code": A["item"], "qty": 1, "options": []}]), "Take Away")
		if o:
			c.guest(Q.create_payment_qr, tok, o["invoice_name"])
		_ce, e = c.close("CA", shift["A"])
		c.ok("A6c còn đơn QR đang chờ chuyển khoản (< 15 phút) -> chặn đóng ca", e is not None, err_text(e))
		if o:
			c.as_user("CA", P.cancel_draft_order, o["invoice_name"], 1, "Khách đổi ý", None)
		c.finish_kitchen(b_todo)
		c.integrity("A(trước đóng ca)", ["A", "B", "C"])

		print("== A5. Đóng ca đồng thời 3 chi nhánh ==")
		expected = {}
		for sk in "ABC":
			s = c.shops[sk]
			expected[sk] = set(frappe.get_all("POS Invoice", filters={"pos_profile": s["pos_profile"], "docstatus": 1, "is_return": 0}, pluck="name"))

		def close_job(opening):
			def _f():
				from erpnext.accounts.doctype.pos_closing_entry.pos_closing_entry import make_closing_entry_from_opening

				ce = make_closing_entry_from_opening(frappe.get_doc("POS Opening Entry", opening))
				ce.insert()
				ce.submit()
				return ce.name
			return _f

		out = c.parallel([("A", "CA", close_job(shift["A"])), ("B", "CB", close_job(shift["B"])), ("C", "CC", close_job(shift["C"]))],
			timeout=240)
		for sk in "ABC":
			st, val = out.get(sk, ("?", None))
			if st == "ok":
				c.closings.append(val)
			c.ok(f"A5a đóng ca {sk} song song: thành công", st == "ok", err_text(val) if st != "ok" else val)
			if st != "ok":
				continue
			got = set(frappe.get_all("POS Invoice Reference", filters={"parent": val, "parenttype": "POS Closing Entry"}, pluck="pos_invoice"))
			c.ok(f"A5b phiếu đóng ca {sk} gom ĐÚNG đơn của chi nhánh (không thiếu, không lẫn)", got == expected[sk],
				f"thiếu {sorted(expected[sk] - got)[:5]}, thừa {sorted(got - expected[sk])[:5]}")
			logs = frappe.get_all("POS Invoice Merge Log", filters={"pos_closing_entry": val}, fields=["name", "docstatus", "consolidated_invoice"])
			merged = set()
			for lg in logs:
				merged |= set(frappe.get_all("POS Invoice Reference", filters={"parent": lg.name, "parenttype": "POS Invoice Merge Log"},
					pluck="pos_invoice"))
			c.ok(f"A5c Merge Log {sk} chỉ chứa đơn của chi nhánh, đã submit", merged == expected[sk] and all(lg.docstatus == 1 for lg in logs),
				f"{len(merged)} vs {len(expected[sk])}")
			ce = frappe.get_doc("POS Closing Entry", val)
			inv_total = flt(sum(flt(frappe.db.get_value("POS Invoice", n, "rounded_total") or frappe.db.get_value("POS Invoice", n, "grand_total"))
				for n in expected[sk]))
			exp_pay = flt(sum(flt(p.expected_amount) - flt(p.opening_amount) for p in ce.payment_reconciliation))
			c.ok(f"A5d tiền theo Mode of Payment {sk} (expected - opening) = tổng đơn", abs(exp_pay - inv_total) < 1,
				f"{exp_pay} vs {inv_total}; {[(p.mode_of_payment, p.expected_amount) for p in ce.payment_reconciliation]}")
			not_cons = [n for n in expected[sk] if frappe.db.get_value("POS Invoice", n, "status") != "Consolidated"]
			c.ok(f"A5e mọi đơn {sk} -> Consolidated", not not_cons, str(not_cons[:5]))
		c.integrity("A(sau đóng ca)", ["A", "B", "C"])

		print("== A6. Đóng ca 2 lần; ca từ hôm qua ==")
		for sk, key in (("A", "CA"), ("B", "CB"), ("C", "CC")):
			if frappe.db.get_value("POS Opening Entry", shift[sk], "status") == "Open":
				ce, e = c.close(key, shift[sk])
				c.note("A5a'", f"đóng lại ca {sk} (tuần tự) sau khi lần song song lỗi: {ce or err_text(e)}")
		_ce, e = c.close("CA", shift["A"])
		c.ok("A6d đóng ca A lần 2 (ca đã đóng) -> chặn", e is not None, err_text(e))
		yday = get_datetime(f"{add_days(nowdate(), -1)} 22:00:00")
		old, e = c.open_shift("CB", "B", start=yday)
		c.note("A6e", f"mở ca với giờ bắt đầu hôm qua 22:00: {old or err_text(e)}")
		if old:
			r, e = c.draft("CB", "B")
			c.ok("A6f ca mở từ hôm qua: tạo / thu đơn hôm nay -> chặn rõ ràng (ERPNext 'Outdated')", e is not None, err_text(e))
			if r:
				_p, e2 = c.pay_cash("CB", r["invoice_name"])
				c.note("A6f'", f"thu tiền đơn trong ca hôm qua: {err_text(e2)}")
				c.as_user("CB", P.cancel_draft_order, r["invoice_name"], 0, "Nhập sai đơn", None)
			ce, e = c.close("CB", old)
			c.ok("A6g đóng ca mở từ hôm qua (qua ngày) -> được", ce is not None, err_text(e))
		c.integrity("A", ["A", "B", "C"])
	except Exception as ex:  # noqa: BLE001
		if str(ex).startswith("SKIP"):
			print(ex)
		else:
			c.ok("Lỗi ngoài dự kiến", False, f"{type(ex).__name__}: {ex}")
			traceback.print_exc()
	finally:
		c.cleanup()
	return c.summary()
