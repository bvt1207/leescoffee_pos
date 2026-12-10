def check_payment_adjust():
	"""Thu bù / hoàn tiền làm TAY ngoài hệ thống + đóng ca (2026-12-10, docs/rules/sepay.md §3f).

	    bench --site <site> execute mypos.selfcheck.payment_adjust_check.check_payment_adjust

	Một ca đầy đủ trên quán thử (test_shop) + thu ngân tạm CA (chủ ca), CA2 (thu ngân khác), KA (pha chế), MA (quản lý):
	  o1 đơn thường tiền mặt 30.000
	  o2 chuyển THIẾU 20.000 -> thu ngân "Đã thu bù" 10.000 tiền mặt -> tự xác nhận (dòng chuyển khoản 20.000 + tiền mặt 10.000)
	  o3 chuyển THIẾU 25.000 -> quản lý "Đã thu bù" 5.000 chuyển khoản (ngoài SePay) -> xác nhận (chuyển khoản 30.000)
	  o4 chuyển DƯ 35.000 -> thu ngân xác nhận (Chờ hoàn 5.000) -> quản lý "Đã hoàn" 5.000 chuyển khoản
	  o5 chuyển DƯ 38.000 -> quản lý xác nhận (Chờ hoàn 8.000) -> thu ngân "Đã hoàn" 8.000 TIỀN MẶT (trừ két ca)
	  o6 chuyển DƯ 32.000 -> xác nhận, để Chờ hoàn 2.000 (cảnh báo đóng ca, cột "dư chờ hoàn")
	  + quyền (pha chế / thu ngân không phải chủ ca bị chặn), JSON lỗi + bản ghi sai cấu trúc bị bỏ qua, chặn sửa tay nhật ký trên Desk / REST,
	  /order: đơn QR đã nhận tiền thiếu -> "Đang kiểm tra thanh toán", ẩn QR, chặn sinh QR.
	Đóng ca THẬT (thu ngân): tiền dự kiến ERPNext (Cash 40.000, Bank 140.000), hoàn tiền mặt 8.000 -> tiền mặt cần đếm 32.000, chênh lệch nhập
	-8.000 giải thích hết (còn 0); POS Shift Report cùng số; cảnh báo đóng ca liệt kê o6. Dọn: hủy phiếu đóng ca, drop quán thử, xóa user tạm.
	"""
	import traceback

	import frappe
	from frappe.utils import flt

	from mypos.mypos.api import customer_order_api as Q
	from mypos.mypos.api import pos_api as P
	from mypos.mypos.doctype.pos_invoice_hooks import order_cancel as OC
	from mypos.mypos.doctype.pos_shift_hooks.pos_shift_hooks import cash_refund_check
	from mypos.mypos.doctype.sepay import payment_adjust as PA
	from mypos.mypos.doctype.sepay import sepay as SP
	from mypos.selfcheck.chaos_common import Ctx, err_text

	c = Ctx("payment_adjust (thu bù / hoàn tiền + đóng ca)")

	def pl(code, amount, tid):
		return {"content": code, "transferAmount": amount, "id": tid, "transferType": "in", "gateway": "ZZTEST"}

	def rv_of(n):
		row = frappe.db.get_value("POS Invoice", n, ["sepay_payment_log", "docstatus"], as_dict=True)
		return SP.payment_review_of(row.sepay_payment_log, row.docstatus, n)

	def ds(n):
		return frappe.db.get_value("POS Invoice", n, "docstatus")

	def pays(n):
		return sorted((r.mode_of_payment, flt(r.amount)) for r in frappe.get_all("Sales Invoice Payment",
			filters={"parent": n, "parenttype": "POS Invoice"}, fields=["mode_of_payment", "amount"]))

	def resolve(key, n, action, reason="ZZTEST", **kw):
		return c.as_user(key, P.resolve_payment_review, n, action, reason, **kw)

	frappe.set_user("Administrator")
	try:
		A = c.shop("A", flags={"CF": 0})
		c.mkuser("CA", ["POS CASHIER"], ["A"])
		c.mkuser("CA2", ["POS CASHIER"], ["A"])
		c.mkuser("KA", ["POS KITCHEN"], ["A"])
		c.mkuser("MA", ["POS MANAGER"], ["A"])
		shift, e = c.open_shift("CA", "A")
		if e:
			raise e
		sa, bank, cash = A["secret"], A["mop_bank"], A["mop_cash"]

		def qr_with(amount, tid):
			n, code, amt = c.qr_draft("CA", "A")
			r, e = c.webhook(pl(code, amount, tid), secret=sa)
			return n, amt, r, e

		print("== o1 đơn thường ==")
		o1 = c.sell("CA", "A")
		c.ok("o1 tiền mặt 30.000", pays(o1) == [(cash, 30000.0)], str(pays(o1)))

		print("== o2 thiếu -> thu bù tiền mặt (thu ngân) ==")
		o2, amt, r, e = qr_with(20000, "ZZTEST-PA-2")
		rv = rv_of(o2)
		c.ok("o2 chuyển thiếu: nháp, 'Chuyển thiếu', đã nhận 20.000 / cần 30.000", ds(o2) == 0 and rv["pending"] and rv["label"] == "Chuyển thiếu"
			and rv["received"] == 20000 and rv["expected"] == 30000, str(rv))
		_r, e = resolve("KA", o2, "collect", amount=10000, method="cash")
		c.ok("o2 POS KITCHEN ghi thu bù -> PermissionError", isinstance(e, frappe.PermissionError), err_text(e))
		_r, e = resolve("CA2", o2, "collect", amount=10000, method="cash")
		c.ok("o2 thu ngân KHÔNG phải chủ ca -> PermissionError", isinstance(e, frappe.PermissionError), err_text(e))
		_r, e = resolve("CA", o2, "collect", reason="", amount=10000, method="cash")
		c.ok("o2 thiếu lý do -> chặn", e is not None and ds(o2) == 0, err_text(e))
		_r, e = resolve("CA", o2, "collect", amount=10000, method="xyz")
		c.ok("o2 hình thức không hợp lệ -> chặn", e is not None and ds(o2) == 0, err_text(e))
		res, e = resolve("CA", o2, "collect", reason="khách trả thêm tiền mặt", amount=10000, method="cash", note="tiền mặt tại quầy")
		rv = rv_of(o2)
		c.ok("o2 'Đã thu bù' 10.000 tiền mặt -> đủ -> tự xác nhận; dòng thanh toán THẬT: chuyển khoản 20.000 + tiền mặt 10.000",
			e is None and ds(o2) == 1 and pays(o2) == sorted([(bank, 20000.0), (cash, 10000.0)]), f"{pays(o2)} {err_text(e)}")
		a = (rv["adjustments"] or [{}])[-1]
		c.ok("o2 bản ghi thu bù đủ trường (loại, hình thức, số, lý do, ghi chú, người, giờ, ca)", a.get("type") == "collect" and a.get("method") == "cash"
			and a.get("amount") == 10000 and a.get("reason") and a.get("note") and a.get("by") == c.uid("CA") and a.get("at")
			and a.get("pos_opening_entry") == shift, str(a))
		c.finish_kitchen(o2)

		print("== o3 thiếu -> thu bù chuyển khoản ngoài SePay (quản lý) ==")
		o3, amt, r, e = qr_with(25000, "ZZTEST-PA-3")
		res, e = resolve("MA", o3, "collect", reason="khách CK bù vào TK khác", amount=5000, method="bank", note="CK 5.000 vào TK phụ")
		c.ok("o3 quản lý 'Đã thu bù' 5.000 chuyển khoản -> xác nhận, 1 dòng chuyển khoản 30.000", e is None and ds(o3) == 1
			and pays(o3) == [(bank, 30000.0)], f"{pays(o3)} {err_text(e)}")
		c.finish_kitchen(o3)

		print("== o4 dư -> hoàn chuyển khoản ==")
		o4, amt, r, e = qr_with(35000, "ZZTEST-PA-4")
		res, e = resolve("CA", o4, "confirm", reason="khách chuyển dư")
		rv = rv_of(o4)
		c.ok("o4 thu ngân xác nhận đơn dư: Paid 30.000 chuyển khoản, 'Chờ hoàn' 5.000", e is None and ds(o4) == 1 and pays(o4) == [(bank, 30000.0)]
			and rv["status"] == "refund_due" and rv["refund_due"] == 5000, f"{rv} {err_text(e)}")
		res, e = resolve("MA", o4, "refund", reason="hoàn dư qua CK", amount=5000, method="bank", note="CK trả khách")
		c.ok("o4 quản lý 'Đã hoàn' 5.000 chuyển khoản -> hết Chờ hoàn", e is None and rv_of(o4)["refund_due"] == 0, err_text(e))
		c.finish_kitchen(o4)

		print("== o5 dư -> hoàn tiền mặt ==")
		o5, amt, r, e = qr_with(38000, "ZZTEST-PA-5")
		res, e = resolve("MA", o5, "confirm", reason="khách chuyển dư")
		c.ok("o5 quản lý xác nhận: Chờ hoàn 8.000", e is None and rv_of(o5)["refund_due"] == 8000, err_text(e))
		res, e = resolve("CA", o5, "refund", reason="hoàn dư tiền mặt", amount=8000, method="cash", note="đưa tiền mặt")
		rv = rv_of(o5)
		c.ok("o5 thu ngân 'Đã hoàn' 8.000 TIỀN MẶT, gắn ca đang mở", e is None and rv["refund_due"] == 0 and rv["refunded_cash"] == 8000
			and rv["adjustments"][-1]["pos_opening_entry"] == shift, f"{rv} {err_text(e)}")
		c.ok("o5 nhiều bản ghi trên một đơn (review + xác nhận + hoàn) đọc đúng", rv["count"] >= 1 and len(rv["adjustments"]) == 1
			and rv["resolution"]["resolution"] == "confirm", str(rv))
		c.finish_kitchen(o5)

		print("== o6 dư chưa hoàn ==")
		o6, amt, r, e = qr_with(32000, "ZZTEST-PA-6")
		resolve("CA", o6, "confirm", reason="khách chuyển dư, chưa hoàn")
		c.ok("o6 Chờ hoàn 2.000", rv_of(o6)["refund_due"] == 2000, str(rv_of(o6)))
		c.finish_kitchen(o6)

		print("== JSON lỗi / bản ghi sai cấu trúc / sửa tay ==")
		log6 = frappe.db.get_value("POS Invoice", o6, "sepay_payment_log")
		bad_entry = '{"adj": 1, "type": "refund", "method": "cash", "amount": "abc", "at": "x"}'
		frappe.db.set_value("POS Invoice", o6, "sepay_payment_log", log6[:-1] + ", " + bad_entry + "]", update_modified=False)
		frappe.db.set_value("POS Invoice", o1, "sepay_payment_log", '[{"review": "amount_mismatch", "adj": 1, ', update_modified=True)
		frappe.db.commit()
		c.ok("JSON: bản ghi sai cấu trúc bị bỏ qua (o6 vẫn Chờ hoàn 2.000)", rv_of(o6)["refund_due"] == 2000, str(rv_of(o6)))
		c.ok("JSON: nhật ký lỗi cú pháp (o1) -> đọc ra None, không lỗi", rv_of(o1) is None)
		det, e = c.as_user("CA", P.get_order_detail, o1)
		c.ok("JSON lỗi: chi tiết đơn vẫn mở được", e is None and det, err_text(e))
		adj = PA.shift_adjustments(shift)
		c.ok("Tổng ca: hoàn tiền mặt 8.000, hoàn CK 5.000, thu bù tiền mặt 10.000, thu bù CK 5.000, dư chờ hoàn 2.000 (bỏ qua JSON lỗi)",
			adj["cash_refunds"] == 8000 and adj["bank_refunds"] == 5000 and adj["cash_collects"] == 10000 and adj["bank_collects"] == 5000
			and adj["refund_due_in_shift"] == 2000 and [d["invoice"] for d in adj["refund_due_list"]] == [o6], str({k: v for k, v in adj.items()
				if k != "items"}))
		draft, e = c.draft("CA", "A")
		_r, e = c.call_api("CA", "frappe.client.set_value", {"doctype": "POS Invoice", "name": draft["invoice_name"],
			"fieldname": "sepay_payment_log", "value": '[{"review": "amount_mismatch", "transferAmount": 999999}]'})
		c.ok("Sửa tay nhật ký thanh toán qua REST -> chặn", e is not None and not frappe.db.get_value("POS Invoice", draft["invoice_name"],
			"sepay_payment_log"), err_text(e))
		c.as_user("CA", P.cancel_draft_order, draft["invoice_name"], 0, "Đặt nhầm", None)

		print("== /order: đơn QR đã nhận tiền thiếu ==")
		c.clear_rate_limits()
		tok = c.guest_login("A", "0914" + frappe.generate_hash(length=6).translate(str.maketrans("abcdef", "123456"))[:6], "ZZTEST CHAOS PA")
		o, e = c.guest(Q.create_order, tok, frappe.as_json([{"item_code": A["item"], "qty": 1, "options": []}]), "Take Away")
		q, e = c.guest(Q.create_payment_qr, tok, o["invoice_name"])
		c.webhook(pl(q["payment_code"], flt(q["amount"]) - 1000, "ZZTEST-PA-QR"), secret=sa)
		st, e = c.guest(Q.get_order, tok, o["invoice_name"])
		c.ok("/order: stage 'checking' ('Đang kiểm tra thanh toán'), ẩn QR, có hướng dẫn gọi nhân viên",
			st and st["stage"] == "checking" and not st["has_payment_qr"] and "nhân viên" in (st.get("stage_message") or ""), str(st))
		_q, e = c.guest(Q.create_payment_qr, tok, o["invoice_name"])
		c.ok("/order: sinh lại QR khi đang kiểm tra -> chặn", e is not None and "KHÔNG chuyển thêm" in str(e), err_text(e))
		mine, e = c.guest(Q.get_my_orders, tok)
		c.ok("/order: 'Đơn của tôi' có đơn đang kiểm tra, không lộ nhật ký", any(x["invoice_name"] == o["invoice_name"] and x["stage"] == "checking"
			for x in mine or []) and all("sepay_payment_log" not in x for x in mine or []), str([(x["invoice_name"], x["stage"]) for x in mine or []]))
		resolve("CA", o["invoice_name"], "refund", reason="khách không lấy, hoàn CK", method="bank")
		c.ok("/order: hoàn tiền + hủy -> đơn hủy, hết chờ", ds(o["invoice_name"]) == 2 and rv_of(o["invoice_name"])["refund_due"] == 0)

		print("== Đóng ca ==")
		warn = OC.closing_warnings(A["pos_profile"])
		msg = OC.closing_warning_message(warn)
		c.ok("Cảnh báo đóng ca liệt kê o6 'Chờ hoàn' (không chặn), danh sách trong hộp", o6 in [d[0] for d in warn["refund_due"]] and o6 in msg
			and "<li>" in msg, str(warn["refund_due"]))
		from erpnext.accounts.doctype.pos_closing_entry.pos_closing_entry import make_closing_entry_from_opening

		frappe.set_user(c.uid("CA"))
		try:
			ce = make_closing_entry_from_opening(frappe.get_doc("POS Opening Entry", shift))
			exp = {r.mode_of_payment: flt(r.expected_amount) for r in ce.payment_reconciliation}
			for r in ce.payment_reconciliation:
				if r.mode_of_payment == cash:
					r.closing_amount = flt(r.expected_amount) - 8000  # đếm két: thiếu đúng số đã hoàn tiền mặt
			chk = cash_refund_check(ce)
			ce.insert()
			ce.submit()
			frappe.db.commit()
			c.closings.append(ce.name)
			err = None
		except Exception as ex:  # noqa: BLE001
			frappe.db.rollback()
			err, chk, exp = ex, None, {}
			print(traceback.format_exc()[-1500:])
		finally:
			frappe.set_user("Administrator")
		c.ok("Đóng ca (thu ngân) thành công", err is None, err_text(err))
		c.ok("Tiền dự kiến ERPNext: Cash 40.000 (30.000 + thu bù 10.000), Bank 140.000 (20+30+30+30+30 nghìn); dư không vào doanh thu",
			exp.get(cash) == 40000 and exp.get(bank) == 140000, str(exp))
		c.ok("Tiền mặt cần đếm = 40.000 − hoàn 8.000 = 32.000; chênh lệch −8.000 giải thích hết (còn 0)",
			chk and chk.to_count == 32000 and chk.difference == -8000 and abs(chk.unexplained) < 0.01, str(chk))
		from mypos.mypos.report.pos_shift_report.pos_shift_report import compute

		rows, _hc, _hr = compute(frappe._dict(company=A["company"], from_date=frappe.utils.nowdate(), to_date=frappe.utils.nowdate(),
			pos_profile=A["pos_profile"]))
		row = next((r for r in rows if r["opening"] == shift), None)
		c.ok("POS Shift Report: Cash 40.000, hoàn tiền mặt 8.000, tiền mặt cần đếm 32.000, Bank 140.000, dư chờ hoàn 2.000",
			row and row["cash"] == 40000 and row["cash_refunds"] == 8000 and row["cash_to_count"] == 32000 and row["bank"] == 140000
			and row["refund_due"] == 2000, str({k: row.get(k) for k in ("cash", "cash_refunds", "cash_to_count", "bank", "refund_due")} if row else rows))
		c.integrity("payment_adjust", ["A"])
	except Exception as ex:  # noqa: BLE001
		if str(ex).startswith("SKIP"):
			print(ex)
		else:
			c.ok("Lỗi ngoài dự kiến", False, f"{type(ex).__name__}: {ex}")
			traceback.print_exc()
	finally:
		c.cleanup()
	return c.summary()
