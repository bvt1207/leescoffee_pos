def check_payment_guard():
	"""Lớp bảo vệ chuyển khoản lệch / trùng (2026-12-15, docs/rules/sepay.md §3d). Thay payment_adjust_check (thu bù / hoàn đã gỡ).

	    bench --site <site> execute mypos.selfcheck.payment_guard_check.check_payment_guard

	QR thanh toán là QR động (số tiền cố định khi quét) nên chuyển dư / thiếu hiếm xảy ra. Hệ thống chỉ:
	  G1 khớp đúng số tiền -> tự xác nhận (Paid, 1 dòng chuyển khoản)
	  G2 lệch số tiền -> KHÔNG xác nhận, giữ nháp, ghi số tiền thực nhận, cờ "Cần xử lý" ở màn Đơn hàng (danh sách + chi tiết)
	  G3 webhook gửi trùng cùng giao dịch -> chỉ ghi một lần (nháp lệch tiền / đơn đã thanh toán)
	  G4 Thu tiền mặt bị khóa ở server với đơn "Cần xử lý"; Hủy được (xác nhận force) sau khi xử lý tay
	  G5 thanh toán trùng trên đơn đã thanh toán -> giữ Paid, cờ "Cần xử lý" chỉ để xem
	  G6 /order: đơn QR đã nhận tiền lệch -> "Đang kiểm tra thanh toán", không hiện / không sinh lại QR
	  G7 đóng ca: cảnh báo (không chặn) đơn nháp "Cần xử lý" + đơn QR đang chờ
	  G8 các API / cột thu bù / hoàn đã gỡ; nhật ký thanh toán không sửa tay được qua REST
	Dọn: drop quán thử, xóa user tạm.
	"""
	import traceback

	import frappe
	from frappe.utils import flt

	from mypos.mypos.api import customer_order_api as Q
	from mypos.mypos.api import pos_api as P
	from mypos.mypos.doctype.pos_invoice_hooks import order_cancel as OC
	from mypos.mypos.doctype.sepay import sepay as SP
	from mypos.selfcheck.chaos_common import Ctx, err_text

	c = Ctx("payment_guard (chuyển khoản lệch / trùng: chỉ gắn cờ)")

	def pl(code, amount, tid):
		return {"content": code, "transferAmount": amount, "id": tid, "transferType": "in", "gateway": "ZZTEST"}

	def rv_of(n):
		row = frappe.db.get_value("POS Invoice", n, ["sepay_payment_log", "docstatus"], as_dict=True)
		return SP.payment_review_of(row.sepay_payment_log, row.docstatus, n)

	def ds(n):
		return frappe.db.get_value("POS Invoice", n, "docstatus")

	def review_entries(n):
		return [e for e in SP._parse_log(frappe.db.get_value("POS Invoice", n, "sepay_payment_log"), n) if e.get("review")]

	def pays(n):
		return sorted((r.mode_of_payment, flt(r.amount)) for r in frappe.get_all("Sales Invoice Payment",
			filters={"parent": n, "parenttype": "POS Invoice"}, fields=["mode_of_payment", "amount"]))

	frappe.set_user("Administrator")
	try:
		A = c.shop("A", flags={"CF": 0})
		c.mkuser("CA", ["POS CASHIER"], ["A"])
		shift, e = c.open_shift("CA", "A")
		if e:
			raise e
		sa, bank, cash = A["secret"], A["mop_bank"], A["mop_cash"]

		print("== G1 khớp tiền -> tự xác nhận ==")
		g1, code, amt = c.qr_draft("CA", "A")
		r, e = c.webhook(pl(code, amt, "ZZTEST-PG-1"), secret=sa)
		c.ok("G1 khớp đúng số tiền -> Paid, 1 dòng chuyển khoản, không cờ", e is None and ds(g1) == 1 and pays(g1) == [(bank, amt)]
			and rv_of(g1) is None, f"{pays(g1)} {err_text(e)}")
		r, e = c.webhook(pl(code, amt, "ZZTEST-PG-1"), secret=sa)
		c.ok("G3 webhook gửi lại đúng giao dịch đã xác nhận -> already_processed, không ghi thêm", e is None and r and r.get("already_processed")
			and rv_of(g1) is None, f"{r} {err_text(e)}")
		c.finish_kitchen(g1)

		print("== G2 lệch số tiền -> giữ nháp, cờ Cần xử lý ==")
		g2, code2, amt2 = c.qr_draft("CA", "A")
		r, e = c.webhook(pl(code2, amt2 - 10000, "ZZTEST-PG-2"), secret=sa)
		rv = rv_of(g2)
		c.ok("G2 chuyển thiếu -> vẫn nháp, ghi số thực nhận, pending", e is None and r and r.get("needs_review") and ds(g2) == 0 and rv
			and rv["pending"] and rv["received"] == amt2 - 10000 and rv["expected"] == amt2, f"{rv} {err_text(e)}")
		c.ok("G2 kết quả gọn: không còn trường thu bù / hoàn", rv and not ({"refund_due", "adjustments", "resolution", "status"} & set(rv)), str(rv))
		r, e = c.webhook(pl(code2, amt2 - 10000, "ZZTEST-PG-2"), secret=sa)
		c.ok("G3 webhook lệch tiền gửi trùng -> chỉ 1 mục ghi nhận", e is None and len(review_entries(g2)) == 1, str(review_entries(g2)))
		r, e = c.webhook(pl(code2, 10000, "ZZTEST-PG-2b"), secret=sa)
		rv = rv_of(g2)
		c.ok("G2 chuyển bù đủ qua SePay -> KHÔNG tự xác nhận (đã bỏ), vẫn Cần xử lý, cộng dồn số nhận", e is None and ds(g2) == 0
			and rv["pending"] and rv["received"] == amt2 and len(review_entries(g2)) == 2, f"{rv} {err_text(e)}")
		lst, e = c.as_user("CA", P.get_orders, "draft")
		row = next((o for o in lst or [] if o["name"] == g2), None)
		c.ok("G2 màn Đơn hàng (danh sách) có payment_review.pending", row and row.get("payment_review") and row["payment_review"]["pending"],
			err_text(e))
		det, e = c.as_user("CA", P.get_order_detail, g2)
		c.ok("G2 chi tiết đơn có payment_review, không có quyền / nút xử lý (can_*)", det and det["payment_review"]["pending"]
			and not any(k.startswith("can_") for k in det["payment_review"]), err_text(e))

		print("== G4 khóa Thu tiền mặt / Hủy có xác nhận ==")
		_r, e = c.pay_cash("CA", g2)
		c.ok("G4 Thu tiền mặt đơn Cần xử lý -> server chặn", e is not None and ds(g2) == 0, err_text(e))

		print("== G7 đóng ca cảnh báo ==")
		warn = OC.closing_warnings(A["pos_profile"])
		msg = OC.closing_warning_message(warn)
		c.ok("G7 cảnh báo đóng ca liệt kê đơn Cần xử lý (không chặn ở hàm cảnh báo)", g2 in warn["money_review"] and g2 in msg
			and "Cần xử lý" in msg, str(warn))
		c.ok("G7 cảnh báo không còn khóa 'Chờ hoàn'", "refund_due" not in warn and "Chờ hoàn" not in msg and "thu bù" not in msg, str(warn))

		_r, e = c.as_user("CA", P.cancel_draft_order, g2, 0, "Khách đổi ý", None)
		c.ok("G4 Hủy đơn Cần xử lý khi chưa xác nhận (force=0) -> chặn", e is not None and ds(g2) == 0, err_text(e))
		_r, e = c.as_user("CA", P.cancel_draft_order, g2, 1, "Khách đổi ý", None)
		c.ok("G4 Hủy đơn Cần xử lý có xác nhận (đã hoàn tay) -> Cancelled", e is None and ds(g2) == 2, err_text(e))

		print("== G5 thanh toán trùng trên đơn đã thanh toán ==")
		g5, code5, amt5 = c.qr_draft("CA", "A")
		_r, e = c.pay_cash("CA", g5)  # khách đã quét QR nhưng trả tiền mặt; sau đó tiền chuyển khoản vẫn về
		c.ok("G5 thu tiền mặt đơn đã sinh QR (chưa có tiền về) -> Paid", e is None and ds(g5) == 1, err_text(e))
		r, e = c.webhook(pl(code5, amt5, "ZZTEST-PG-5"), secret=sa)
		rv = rv_of(g5)
		c.ok("G5 tiền về cho đơn đã thu tiền mặt -> vẫn Paid, cờ Cần xử lý 'Thanh toán trùng'", e is None and ds(g5) == 1 and rv and rv["pending"]
			and rv["kind"] == SP.REVIEW_DUPLICATE, f"{rv} {err_text(e)}")
		c.webhook(pl(code5, amt5, "ZZTEST-PG-5"), secret=sa)
		c.ok("G3 thanh toán trùng gửi lại -> chỉ 1 mục", len(review_entries(g5)) == 1, str(review_entries(g5)))
		c.finish_kitchen(g5)

		print("== G6 /order ==")
		c.clear_rate_limits()
		tok = c.guest_login("A", "0915" + frappe.generate_hash(length=6).translate(str.maketrans("abcdef", "123456"))[:6], "ZZTEST CHAOS PG")
		o, e = c.guest(Q.create_order, tok, frappe.as_json([{"item_code": A["item"], "qty": 1, "options": []}]), "Take Away")
		q, e = c.guest(Q.create_payment_qr, tok, o["invoice_name"])
		c.webhook(pl(q["payment_code"], flt(q["amount"]) + 5000, "ZZTEST-PG-QR"), secret=sa)
		st, e = c.guest(Q.get_order, tok, o["invoice_name"])
		c.ok("G6 /order: chuyển dư -> stage 'checking', không hiện QR", st and st["stage"] == "checking" and not st.get("has_payment_qr"), str(st))
		_q, e = c.guest(Q.create_payment_qr, tok, o["invoice_name"])
		c.ok("G6 /order: sinh lại QR -> chặn", e is not None, err_text(e))

		print("== G8 đã gỡ ==")
		gone = [n for n in ("resolve_payment_review", "get_shift_payment_adjustments", "_payment_actor_block") if hasattr(P, n)]
		gone += [n for n in ("confirm_payment", "record_adjustment", "record_resolution", "adjustments_of") if hasattr(SP, n)]
		c.ok("G8 API / hàm thu bù / hoàn đã gỡ", not gone, str(gone))
		from mypos.mypos.report.pos_shift_report import pos_shift_report as R

		cols = [col["fieldname"] for col in R._money_columns()]
		c.ok("G8 POS Shift Report không còn cột hoàn tiền mặt / tiền cần đếm / chờ hoàn",
			not ({"cash_refunds", "cash_to_count", "refund_due"} & set(cols)), str(cols))
		draft, e = c.draft("CA", "A")
		_r, e = c.call_api("CA", "frappe.client.set_value", {"doctype": "POS Invoice", "name": draft["invoice_name"],
			"fieldname": "sepay_payment_log", "value": '[{"review": "amount_mismatch", "transferAmount": 999999}]'})
		c.ok("G8 sửa tay nhật ký thanh toán qua REST -> chặn", e is not None and not frappe.db.get_value("POS Invoice", draft["invoice_name"],
			"sepay_payment_log"), err_text(e))
		c.as_user("CA", P.cancel_draft_order, draft["invoice_name"], 0, "Nhập sai đơn", None)
		c.integrity("payment_guard", ["A"], allow_drafts=(o["invoice_name"],))
	except Exception as ex:  # noqa: BLE001
		if str(ex).startswith("SKIP"):
			print(ex)
		else:
			c.ok("Lỗi ngoài dự kiến", False, f"{type(ex).__name__}: {ex}")
			traceback.print_exc()
	finally:
		c.cleanup()
	return c.summary()
