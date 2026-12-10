def check_transaction_discount():
	"""Khuyến mãi giảm trên CẢ hóa đơn (Pricing Rule apply_on Transaction) + đổi điểm (2026-12-05, docs/rules/options.md §10).

	    bench --site <site> execute mypos.selfcheck.transaction_discount_check.check_transaction_discount

	Quán thử ZZTEST-* + dữ liệu tạm (dọn trong finally): món T110 / T149 / T150 / T200 (giá = số nghìn), luật tạm "hóa đơn từ 150.000
	giảm 5%" (For Price List = Price List quán thử, Grand Total), luật tặng "mua 2 tặng 1" cho món FREE, Loyalty Program + khách có điểm,
	mã QR + phiên khách cho /order.
	T1 149.000 không giảm; 150.000 -> 142.500; 200.000 -> 190.000 (preview = đơn nháp, nhãn luật, không phải đổi điểm).
	T2 hàng tặng: T110 + 2 FREE (tặng 1) = 150.000 -> giảm (ngưỡng tính sau khi hàng tặng = 0).
	T3 CTKM theo món: 4 ESP (-10%) = 140.400 -> không giảm; + 1 CF = 170.400 -> giảm 5% (ngưỡng sau CTKM theo món).
	T4 tổng khớp qua các bước: preview /pos = đơn nháp = số tiền QR = sau webhook SePay (đã thu đủ, Paid) = payments; thu tiền mặt cũng vậy.
	T5 luật tắt / hết hạn -> không giảm.
	T6 /order: preview + tạo đơn của khách đều giảm.
	T7 đổi điểm + luật: nhiều số điểm (hệ số quy đổi lẻ). 2026-12-10: tiền điểm = dòng Actual âm "Đổi điểm" (tài khoản chi phí của Loyalty
	   Program), discount_amount chỉ còn phần luật (đúng 5%); thu tiền mặt KHÔNG còn lỗi "Partial Payment", tổng giữ nguyên, dòng điểm âm =
	   số điểm đổi. Đơn không đổi điểm: redeemed_points = 0, không có dòng điểm âm.
	T9 như T7 nhưng POS Profile gắn mẫu thuế 'Vietnam Tax - LC' (VAT 10% On Net Total; không có trên site -> SKIP): VAT tính TRƯỚC khi trừ điểm
	   (= 10% tiền hàng sau luật), dòng "Đổi điểm" đứng sau VAT, preview = nháp = sau thu tiền.
	T8 hai luật hóa đơn cùng khớp: preview = đơn nháp (theo cách ERPNext áp khi lưu).
	"""
	import json
	import time
	import traceback
	from collections import defaultdict

	import frappe
	from frappe.utils import add_days, flt, nowdate
	from frappe.utils.password import get_decrypted_password

	from mypos.mypos.api import customer_order_api as C
	from mypos.mypos.api import pos_api as P
	from mypos.mypos.doctype.sepay import sepay as S
	from mypos.selfcheck.sepay_sign import webhook_environ
	from mypos.selfcheck.test_shop import zz_test_shop

	DEADLOCK = getattr(frappe, "QueryDeadlockError", None) or getattr(frappe.exceptions, "QueryDeadlockError", ())
	results, extra = [], {"lp": None}

	def ok(case, cond, detail=""):
		results.append(bool(cond))
		print(f"{'PASS' if cond else 'FAIL'} {case}" + (f" — {detail}" if detail and not cond else ""))

	def retry(fn, *args, **kwargs):
		for attempt in range(3):
			try:
				res = fn(*args, **kwargs)
				frappe.db.commit()
				return res
			except DEADLOCK:
				frappe.db.rollback()
				if attempt == 2:
					raise
				time.sleep(1)

	frappe.set_user("Administrator")
	shop = zz_test_shop("create")
	if not shop.get("ok"):
		print(f"SKIP: {shop.get('reason')}")
		print("KẾT QUẢ: SKIP")
		return None
	t = shop["tag"]
	try:
		company, pl = shop["company"], shop["price_list"]
		currency = frappe.db.get_value("Price List", pl, "currency")
		group = shop["item_group"]
		items = {}
		for k in (110, 149, 150, 200):
			code = f"{t}-T{k}"
			frappe.get_doc({"doctype": "Item", "item_code": code, "item_name": f"{t} T{k}", "item_group": group, "stock_uom": "Nos",
				"is_stock_item": 0, "is_sales_item": 1, "include_item_in_manufacturing": 0}).insert(ignore_permissions=True)
			frappe.get_doc({"doctype": "Item Price", "item_code": code, "price_list": pl, "price_list_rate": k * 1000, "uom": "Nos",
				"selling": 1, "currency": currency}).insert(ignore_permissions=True)
			items[k] = code
		menu = frappe.get_doc("MYPOS Menu", shop["menu"])
		# 2026-12-10 (Q9): món phải thuộc MYPOS Menu của chi nhánh mới bán / xem trước được -> thêm cả 4 món thử vào menu.
		for k in (110, 149, 150, 200):
			menu.append("items", {"item_code": items[k]})
		menu.save(ignore_permissions=True)

		def rule(title, pct, min_amt, **kw):
			return frappe.get_doc({"doctype": "Pricing Rule", "title": f"{t} {title}", "apply_on": "Transaction",
				"price_or_product_discount": "Price", "rate_or_discount": "Discount Percentage", "discount_percentage": pct,
				"min_amt": min_amt, "apply_discount_on": "Grand Total", "for_price_list": pl, "selling": 1, "company": company,
				"currency": currency, "valid_from": nowdate(), **kw}).insert(ignore_permissions=True).name

		r5 = rule("HD tu 150k giam 5%", 5, 150000)
		frappe.get_doc({"doctype": "Pricing Rule", "title": f"{t} Mua 2 tang 1", "apply_on": "Item Code", "items": [{"item_code": shop["item_free"]}],
			"price_or_product_discount": "Product", "selling": 1, "min_qty": 2, "same_item": 1, "free_qty": 1, "company": company,
			"priority": 20}).insert(ignore_permissions=True)
		frappe.db.commit()
		label_want = f"5% · {t} HD tu 150k giam 5%"

		def L(code, qty=1):
			return [{"item_code": code, "qty": qty, "options": []}]

		def preview(rows, **kw):
			return P.preview_pricing(rows, customer=kw.pop("customer", shop["walk_in"]), price_list=pl, **kw)

		def draft(rows, **kw):
			name = P.create_draft_order(rows, "Take Away", customer_name=kw.pop("customer", shop["walk_in"]), mode_of_payment=shop["mop_cash"],
				branch_name=shop["branch"], price_list=pl, **kw)["invoice_name"]
			frappe.db.commit()
			return frappe.get_doc("POS Invoice", name)

		# T1
		for k, want_disc in ((149, 0), (150, 7500), (200, 10000)):
			pv = preview(L(items[k]))
			inv = draft(L(items[k]))
			want_grand = k * 1000 - want_disc
			ok(round(pv["transaction_discount"]) == want_disc and round(pv["grand_total"]) == want_grand and pv["loyalty_discount"] == 0,
				f"T1 {k}.000: preview giảm {want_disc:,} -> {want_grand:,}, không phải đổi điểm",
				f"giảm {pv['transaction_discount']} / tổng {pv['grand_total']} / điểm {pv['loyalty_discount']}")
			ok(round(inv.discount_amount) == want_disc and round(inv.grand_total) == want_grand and not int(flt(inv.get("redeemed_points"))),
				f"T1 {k}.000: đơn nháp = preview ({want_grand:,})", f"{inv.discount_amount} / {inv.grand_total}")
			if want_disc:
				ok(pv["transaction_discount_label"] == label_want, f"T1 {k}.000: nhãn luật '{label_want}'", str(pv["transaction_discount_label"]))
				det = P.get_order_detail(inv.name)
				ok(round(det["transaction_discount"]) == want_disc and det["loyalty_discount"] == 0,
					f"T1 {k}.000: chi tiết đơn tách 'Giảm hóa đơn', không có đổi điểm", f"{det['transaction_discount']} / {det['loyalty_discount']}")

		# T2 hàng tặng
		rows = L(items[110]) + L(shop["item_free"], 2)
		pv = preview(rows)
		inv = draft(rows)
		free = [r for r in inv.items if int(flt(r.is_free_item))]
		ok(free and round(inv.total) == 150000 and round(inv.discount_amount) == 7500 and round(pv["grand_total"]) == round(inv.grand_total) == 142500,
			"T2 hàng tặng: T110 + 2 FREE (tặng 1) = 150.000 -> giảm 7.500, preview = đơn",
			f"tặng {len(free)} / total {inv.total} / giảm {inv.discount_amount} / {pv['grand_total']} / {inv.grand_total}")

		# T3 CTKM theo món
		pv = preview(L(shop["item_promo"], 4))
		ok(round(pv["transaction_discount"]) == 0 and round(pv["grand_total"]) == 140400, "T3 4 ESP (-10%) = 140.400 -> không giảm hóa đơn",
			f"{pv['transaction_discount']} / {pv['grand_total']}")
		rows = L(shop["item_promo"], 4) + L(shop["item"])
		pv = preview(rows)
		inv = draft(rows)
		ok(round(pv["transaction_discount"]) == 8520 and round(pv["grand_total"]) == round(inv.grand_total) == 161880,
			"T3 4 ESP + 1 CF = 170.400 -> giảm 8.520 = 161.880, preview = đơn", f"{pv['transaction_discount']} / {pv['grand_total']} / {inv.grand_total}")

		# T4 tổng khớp: preview = nháp = QR = webhook (Paid) = payments; tiền mặt
		secret = get_decrypted_password("Branch", shop["branch"], "sepay_webhook_secret", raise_exception=False)
		pv = preview(L(items[150]))
		inv = draft(L(items[150]))
		qr = P.generate_qr(inv.name)
		frappe.db.commit()
		ok(round(qr["amount"]) == round(pv["grand_total"]) == round(inv.grand_total) == 142500, "T4 số tiền QR = preview = đơn nháp = 142.500",
			f"QR {qr['amount']} / preview {pv['grand_total']} / nháp {inv.grand_total}")
		body = json.dumps({"content": qr["payment_code"], "transferAmount": qr["amount"], "id": f"{t}-TD-" + frappe.generate_hash(length=6),
			"transferType": "in", "gateway": "TEST"}, ensure_ascii=False).encode("utf-8")
		from werkzeug.wrappers import Request

		old_req, old_fd = getattr(frappe.local, "request", None), frappe.local.form_dict
		frappe.local.request = Request(webhook_environ(body=body, secret=secret))  # ký HMAC như SePay (timestamp + chữ ký cùng mốc)
		frappe.local.request_ip = "127.0.0.1"
		try:
			frappe.set_user("Guest")
			res, err = S.sepay_webhook(), None
		except Exception as e:  # noqa: BLE001
			res, err = None, e
			frappe.clear_messages()
		finally:
			frappe.set_user("Administrator")
			frappe.local.request, frappe.local.form_dict = old_req, old_fd
		frappe.db.commit()
		paid = frappe.get_doc("POS Invoice", inv.name)
		pay_sum = sum(flt(p.amount) for p in paid.payments)
		ok(err is None and paid.docstatus == 1 and paid.status == "Paid" and round(paid.grand_total) == 142500 and round(pay_sum) == 142500,
			"T4 webhook SePay số tiền sau giảm -> đã thu đủ (Paid), tổng giữ 142.500, payments = tổng",
			f"lỗi {err!r} / {paid.docstatus} {paid.status} / {paid.grand_total} / payments {pay_sum}")
		inv = draft(L(items[200]))
		P.pay_cash(inv.name)
		frappe.db.commit()
		cash = frappe.get_doc("POS Invoice", inv.name)
		ok(cash.docstatus == 1 and round(cash.grand_total) == 190000 and round(sum(flt(p.amount) for p in cash.payments)) == 190000,
			"T4 thu tiền mặt đơn 200.000: submit giữ 190.000, payments = tổng", f"{cash.docstatus} / {cash.grand_total}")

		# T5 luật tắt / hết hạn
		frappe.db.set_value("Pricing Rule", r5, "disable", 1)
		ok(round(preview(L(items[200]))["grand_total"]) == 200000, "T5 luật tắt -> không giảm")
		frappe.db.set_value("Pricing Rule", r5, {"disable": 0, "valid_from": add_days(nowdate(), -10), "valid_upto": add_days(nowdate(), -1)})
		ok(round(preview(L(items[200]))["grand_total"]) == 200000, "T5 luật hết hạn -> không giảm")
		frappe.db.set_value("Pricing Rule", r5, {"valid_from": nowdate(), "valid_upto": None})
		frappe.db.commit()

		# T6 /order
		cust = frappe.get_doc({"doctype": "Customer", "customer_name": f"{t} Khach QR", "customer_type": "Individual",
			"customer_group": frappe.db.get_value("Customer", shop["walk_in"], "customer_group"),
			"territory": frappe.db.get_value("Customer", shop["walk_in"], "territory")}).insert(ignore_permissions=True).name
		qr_doc = frappe.get_doc({"doctype": "MYPOS Order QR", "branch": shop["branch"], "enabled": 1}).insert(ignore_permissions=True)
		frappe.db.commit()
		token, _exp = C._issue_session(cust, qr_doc.name, shop["branch"], "Khach QR")
		qpv = C.preview(token, L(items[150]))
		created = C.create_order(token, L(items[150]), "Take Away")
		frappe.db.commit()
		qname = created.get("invoice_name") or created.get("name")
		qgrand = flt(frappe.db.get_value("POS Invoice", qname, "grand_total")) if qname else None
		ok(round(qpv["transaction_discount"]) == 7500 and round(qpv["grand_total"]) == 142500 and qgrand is not None and round(qgrand) == 142500,
			"T6 /order: preview + đơn khách đều 142.500", f"preview {qpv.get('grand_total')} / đơn {qgrand} / {list(created)}")

		# T7 đổi điểm + luật (hệ số quy đổi lẻ để thử làm tròn)
		expense = frappe.get_cached_value("Company", company, "default_expense_account") or frappe.db.get_value(
			"Account", {"company": company, "root_type": "Expense", "is_group": 0}, "name")
		cc = frappe.get_cached_value("Company", company, "cost_center")
		lp = frappe.get_doc({"doctype": "Loyalty Program", "loyalty_program_name": f"{t} LP", "loyalty_program_type": "Single Tier Program",
			"from_date": add_days(nowdate(), -1), "conversion_factor": 333.33, "company": company, "expense_account": expense,
			"cost_center": cc, "collection_rules": [{"tier_name": "Base", "collection_factor": 1000000, "min_spent": 0}]}).insert(ignore_permissions=True)
		extra["lp"] = lp.name
		lp_expense = expense
		member = frappe.get_doc({"doctype": "Customer", "customer_name": f"{t} Thanh vien", "customer_type": "Individual",
			"customer_group": frappe.db.get_value("Customer", shop["walk_in"], "customer_group"),
			"territory": frappe.db.get_value("Customer", shop["walk_in"], "territory"), "loyalty_program": lp.name}).insert(ignore_permissions=True).name
		frappe.get_doc({"doctype": "Loyalty Point Entry", "loyalty_program": lp.name, "loyalty_program_tier": "Base", "customer": member,
			"loyalty_points": 500, "purchase_amount": 0, "expiry_date": add_days(nowdate(), 365), "posting_date": nowdate(),
			# ERPNext 16.61: invoice_type bắt buộc (điểm mẫu không gắn hóa đơn cụ thể).
			"invoice_type": "POS Invoice", "company": company}).insert(ignore_permissions=True)
		frappe.db.commit()
		for pts in (1, 2, 7, 13):
			pv = preview(L(items[200]), customer=member, redeem_points=pts)
			want_pts = flt(pts * 333.33, 0)
			disc = round(pv["transaction_discount"] + pv["loyalty_discount"])
			ok(round(pv["transaction_discount"]) == 10000 and round(pv["loyalty_discount"]) == round(want_pts)
				and round(pv["grand_total"]) == round(200000 - 10000 - want_pts),
				f"T7 preview đổi {pts} điểm: luật 10.000 + điểm {want_pts:,.0f}, tổng đúng",
				f"luật {pv['transaction_discount']} / điểm {pv['loyalty_discount']} / tổng {pv['grand_total']}")
			inv = draft(L(items[200]), customer=member, redeem_points=pts)
			rule_part, point_part, _lb = P.discount_parts(inv)
			prow = [x for x in inv.taxes if P._is_points_row(x)]
			ok(round(rule_part) == round(flt(inv.discount_amount)) == 10000 and round(point_part) == round(want_pts)
				and round(inv.grand_total) == round(pv["grand_total"]) and len(prow) == 1 and round(-flt(prow[0].tax_amount)) == round(want_pts)
				and prow[0].account_head == lp_expense,
				f"T7 đơn nháp đổi {pts} điểm: discount_amount = luật 10.000, dòng 'Đổi điểm' = -{want_pts:,.0f} (TK chi phí LP), = preview",
				f"luật {rule_part} / điểm {point_part} / {inv.discount_amount} / {inv.grand_total} / {[(x.description, x.tax_amount, x.account_head) for x in inv.taxes]}")
		_pc, err = None, None
		try:
			P.pay_cash(inv.name)
			frappe.db.commit()
		except Exception as e:  # noqa: BLE001
			frappe.db.rollback()
			err = e
		ok(err is None, "T7 thu tiền mặt đơn đổi điểm + giảm hóa đơn: không lỗi 'Partial Payment'", f"{type(err).__name__}: {err}" if err else "")
		after = frappe.get_doc("POS Invoice", inv.name)
		neg = frappe.get_all("Loyalty Point Entry", filters={"invoice": inv.name, "loyalty_points": ["<", 0]}, pluck="loyalty_points")
		ok(after.docstatus == 1 and round(after.grand_total) == round(inv.grand_total) and sum(neg) == -13,
			"T7 thu tiền đơn đổi 13 điểm: tổng giữ nguyên, dòng điểm âm = -13", f"{after.docstatus} / {after.grand_total} / {neg}")
		plain = draft(L(items[200]), customer=member)
		P.pay_cash(plain.name)
		frappe.db.commit()
		neg = frappe.get_all("Loyalty Point Entry", filters={"invoice": plain.name, "loyalty_points": ["<", 0]}, pluck="name")
		ok(not int(flt(frappe.db.get_value("POS Invoice", plain.name, "redeemed_points"))) and not neg,
			"T7 đơn chỉ có giảm hóa đơn: redeemed_points = 0, không có dòng điểm âm")

		# T9 POS Profile gắn mẫu VAT 10% (On Net Total): VAT trước khi trừ điểm
		vat_tpl = "Vietnam Tax - LC" if frappe.db.exists("Sales Taxes and Charges Template", {"name": "Vietnam Tax - LC", "company": company}) else None
		if not vat_tpl:
			print("SKIP T9: site không có mẫu thuế 'Vietnam Tax - LC' của Company quán thử")
		else:
			frappe.db.set_value("POS Profile", shop["pos_profile"], "taxes_and_charges", vat_tpl)
			frappe.db.commit()
			try:
				pts = 13
				want_pts = flt(pts * 333.33, 0)
				pv = preview(L(items[200]), customer=member, redeem_points=pts)
				inv = draft(L(items[200]), customer=member, redeem_points=pts)
				vat = [x for x in inv.taxes if x.charge_type == "On Net Total"]
				prow = [x for x in inv.taxes if P._is_points_row(x)]
				vat_amt = flt(sum(flt(x.tax_amount_after_discount_amount or x.tax_amount) for x in vat))
				ok(len(vat) == 1 and len(prow) == 1 and prow[0].idx > vat[0].idx,
					"T9 đơn có VAT + đổi điểm: có dòng VAT và dòng 'Đổi điểm' đứng SAU VAT",
					str([(x.idx, x.charge_type, x.description, x.tax_amount) for x in inv.taxes]))
				ok(round(vat_amt) == round(flt(inv.net_total) * 0.10) and round(flt(inv.net_total)) == 190000,
					"T9 VAT = 10% tiền hàng sau luật (190.000 -> 19.000), KHÔNG trừ điểm (VAT tính trước khi trừ điểm)",
					f"net {inv.net_total} / VAT {vat_amt}")
				ok(round(inv.grand_total) == round(190000 + vat_amt - want_pts) and round(pv["grand_total"]) == round(inv.grand_total),
					"T9 tổng = tiền hàng sau luật + VAT - điểm, preview = đơn nháp", f"preview {pv['grand_total']} / nháp {inv.grand_total}")
				err = None
				try:
					P.pay_cash(inv.name)
					frappe.db.commit()
				except Exception as e:  # noqa: BLE001
					frappe.db.rollback()
					err = e
				after = frappe.get_doc("POS Invoice", inv.name)
				pay_sum = flt(sum(flt(x.amount) for x in after.payments))
				ok(err is None and after.docstatus == 1 and round(after.grand_total) == round(inv.grand_total)
					and round(pay_sum) == round(after.rounded_total or after.grand_total),
					"T9 thu tiền mặt đơn có VAT + đổi điểm: submit được, tổng giữ nguyên, tiền thu = tổng",
					f"{type(err).__name__ if err else ''} {err or ''} / {after.docstatus} / {after.grand_total} / {pay_sum}")
				plain = draft(L(items[200]), customer=member)
				ok(round(plain.grand_total) == round(190000 * 1.1) and not [x for x in plain.taxes if P._is_points_row(x)],
					"T9 đơn có VAT, không đổi điểm: 190.000 + VAT 19.000 = 209.000, không có dòng 'Đổi điểm'", f"{plain.grand_total}")
			finally:
				frappe.db.set_value("POS Profile", shop["pos_profile"], "taxes_and_charges", None)
				frappe.db.commit()

		# T8 hai luật cùng khớp
		r3 = rule("HD tu 100k giam 3%", 3, 100000)
		frappe.db.commit()
		pv = preview(L(items[200]))
		inv = draft(L(items[200]))
		ok(round(pv["grand_total"]) == round(inv.grand_total), "T8 hai luật hóa đơn cùng khớp: preview = đơn nháp (theo cách ERPNext áp)",
			f"preview {pv['grand_total']} / nháp {inv.grand_total} / nhãn {pv['transaction_discount_label']}")
		frappe.db.set_value("Pricing Rule", r3, "disable", 1)
		frappe.db.commit()
	except Exception:
		ok("Lỗi ngoài dự kiến", False)  # 2026-12-10: trước đây đảo tham số -> lỗi giữa chừng vẫn báo PASS
		traceback.print_exc()
	finally:
		frappe.set_user("Administrator")
		frappe.db.rollback()
		try:
			zz_test_shop("drop", t)  # hóa đơn (+ dòng điểm), mã QR, luật, khách, món, giá, menu, profile...
		except Exception as ex:  # noqa: BLE001
			print(f"WARN dọn quán thử {t}: {str(ex)[:120]}")
		if extra["lp"]:
			try:
				for n in frappe.get_all("Loyalty Point Entry", filters={"loyalty_program": extra["lp"]}, pluck="name"):
					retry(frappe.delete_doc, "Loyalty Point Entry", n, force=1, ignore_permissions=True)
				for n in frappe.get_all("Customer", filters={"loyalty_program": extra["lp"]}, pluck="name"):
					retry(frappe.delete_doc, "Customer", n, force=1, ignore_permissions=True)
				retry(frappe.delete_doc, "Loyalty Program", extra["lp"], force=1, ignore_permissions=True)
			except Exception as ex:  # noqa: BLE001
				frappe.db.rollback()
				print(f"WARN chưa xóa được Loyalty Program tạm {extra['lp']}: {str(ex)[:120]}")
		print(f"KẾT QUẢ: {sum(results)}/{len(results)} PASS")
