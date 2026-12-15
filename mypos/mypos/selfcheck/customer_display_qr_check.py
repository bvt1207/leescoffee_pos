def check_customer_display_qr():
	"""Đóng QR trên POS đồng bộ màn khách (2026-12-15, docs/rules/customer_display.md §2, sepay.md §3d).

	    bench --site <site> execute mypos.selfcheck.customer_display_qr_check.check_customer_display_qr

	Hai quán thử A / B, thu ngân CA (A), CB (B):
	  Q1 sinh QR -> màn khách phase "qr"
	  Q2 đóng QR -> payment_status "Đã đóng", màn khách về "order" (không QR), realtime mypos_customer_display tới đúng CA; gọi lại không lỗi
	  Q3 mở lại QR -> "Đang chờ", cùng mã thanh toán, màn khách lại "qr"
	  Q4 đóng QR rồi thu tiền mặt -> "paid" (màn khách "Thanh toán thành công")
	  Q5 đóng QR rồi hủy: không xác nhận -> chặn; có xác nhận -> Cancelled, màn khách "idle"
	  Q6 hai thu ngân hai chi nhánh: đóng QR của CA không đụng màn khách CB; CA không đóng được đơn của B
	  Q7 tiền chuyển khoản đủ về SAU khi đóng QR, đơn còn nháp -> tự xác nhận (Paid, chuyển khoản), màn khách "paid"
	  Q8 đóng QR -> thu tiền mặt -> tiền chuyển khoản vẫn về -> "Thanh toán trùng": Notification Log + get_payment_alerts cho CA, không cho CB
	"""
	import traceback

	import frappe

	from mypos.mypos.api import customer_display_api as CD
	from mypos.mypos.api import pos_api as P
	from mypos.selfcheck.chaos_common import Ctx, err_text

	c = Ctx("customer_display_qr (đóng QR đồng bộ màn khách)")

	def pl(code, amount, tid):
		return {"content": code, "transferAmount": amount, "id": tid, "transferType": "in", "gateway": "ZZTEST"}

	def state(key):
		res, e = c.as_user(key, CD.get_customer_display_state, 0)
		return res or {"error": err_text(e)}

	def inv(n, *f):
		return frappe.db.get_value("POS Invoice", n, list(f or ("docstatus", "payment_status", "payment_code")), as_dict=True)

	events = []
	real_publish = frappe.publish_realtime

	def spy(event=None, message=None, *a, **kw):
		events.append((event, kw.get("user")))
		return real_publish(event, message, *a, **kw)

	frappe.set_user("Administrator")
	try:
		A = c.shop("A", flags={"CF": 0})
		B = c.shop("B", flags={"CF": 0})
		c.mkuser("CA", ["POS CASHIER"], ["A"])
		c.mkuser("CB", ["POS CASHIER"], ["B"])
		for k, s in (("CA", "A"), ("CB", "B")):
			_sh, e = c.open_shift(k, s)
			if e:
				raise e
		sa = A["secret"]

		print("== Q1 / Q2 / Q3 đóng + mở lại ==")
		q1, code1, amt1 = c.qr_draft("CA", "A")
		st = state("CA")
		c.ok("Q1 sinh QR -> màn khách CA phase 'qr' có mã QR", st.get("phase") == "qr" and st.get("qr", {}).get("payment_code") == code1, str(st)[:300])
		frappe.publish_realtime = spy
		try:
			res, e = c.as_user("CA", P.close_qr, q1)
		finally:
			frappe.publish_realtime = real_publish
		st = state("CA")
		c.ok("Q2 đóng QR -> payment_status 'Đã đóng', giữ mã thanh toán", e is None and res["closed"] and inv(q1).payment_status == "Đã đóng"
			and inv(q1).payment_code == code1, f"{res} {err_text(e)}")
		c.ok("Q2 màn khách về 'order' (vẫn hiện đơn), KHÔNG còn QR", st.get("phase") == "order" and "qr" not in st
			and (st.get("order") or {}).get("invoice") == q1, str(st)[:300])
		c.ok("Q2 bắn realtime mypos_customer_display tới đúng thu ngân CA", ("mypos_customer_display", c.uid("CA")) in events, str(events))
		res, e = c.as_user("CA", P.close_qr, q1)
		c.ok("Q2 đóng lại lần nữa -> không lỗi, không đổi", e is None and not res["closed"] and inv(q1).payment_status == "Đã đóng", err_text(e))
		qr2, e = c.as_user("CA", P.generate_qr, q1)
		st = state("CA")
		c.ok("Q3 mở lại QR -> 'Đang chờ', cùng mã, màn khách lại 'qr'", e is None and qr2["payment_code"] == code1
			and inv(q1).payment_status == "Đang chờ" and st.get("phase") == "qr", f"{st.get('phase')} {err_text(e)}")

		print("== Q4 đóng QR rồi thu tiền mặt ==")
		c.as_user("CA", P.close_qr, q1)
		_r, e = c.pay_cash("CA", q1)
		st = state("CA")
		c.ok("Q4 thu tiền mặt sau khi đóng QR -> Paid, 'Đã thanh toán', màn khách 'paid'", e is None and inv(q1).docstatus == 1
			and inv(q1).payment_status == "Đã thanh toán" and st.get("phase") == "paid", f"{st.get('phase')} {err_text(e)}")
		c.finish_kitchen(q1)

		print("== Q5 đóng QR rồi hủy ==")
		q5, code5, amt5 = c.qr_draft("CA", "A")
		c.as_user("CA", P.close_qr, q5)
		_r, e = c.as_user("CA", P.cancel_draft_order, q5, 0, "Khách đổi ý", None)
		c.ok("Q5 hủy đơn 'Đã đóng' khi chưa xác nhận (force=0) -> chặn", e is not None and inv(q5).docstatus == 0, err_text(e))
		_r, e = c.as_user("CA", P.cancel_draft_order, q5, 1, "Khách đổi ý", None)
		st = state("CA")
		c.ok("Q5 hủy có xác nhận -> Cancelled, màn khách 'idle'", e is None and inv(q5).docstatus == 2 and st.get("phase") == "idle",
			f"{st.get('phase')} {err_text(e)}")

		print("== Q6 hai thu ngân hai chi nhánh ==")
		qa, codea, amta = c.qr_draft("CA", "A")
		qb, codeb, amtb = c.qr_draft("CB", "B")
		c.as_user("CA", P.close_qr, qa)
		sa_, sb_ = state("CA"), state("CB")
		c.ok("Q6 CA đóng QR của mình: màn khách CA 'order', màn khách CB vẫn 'qr' đơn của B", sa_.get("phase") == "order"
			and sb_.get("phase") == "qr" and (sb_.get("order") or {}).get("invoice") == qb, f"CA={sa_.get('phase')} CB={sb_.get('phase')}")
		_r, e = c.as_user("CA", P.close_qr, qb)
		c.ok("Q6 CA đóng QR đơn của chi nhánh B -> chặn, đơn B vẫn 'Đang chờ'", e is not None and inv(qb).payment_status == "Đang chờ"
			and state("CB").get("phase") == "qr", err_text(e))

		print("== Q7 tiền đủ về sau khi đóng QR (đơn còn nháp) ==")
		r, e = c.webhook(pl(codea, amta, "ZZTEST-CDQ-7"), secret=sa)
		st = state("CA")
		c.ok("Q7 webhook đủ tiền sau khi đóng QR -> tự xác nhận (Paid, chuyển khoản), màn khách CA 'paid'", e is None and inv(qa).docstatus == 1
			and inv(qa).payment_status == "Đã thanh toán" and st.get("phase") == "paid", f"{r} {st.get('phase')} {err_text(e)}")
		c.finish_kitchen(qa)
		c.as_user("CB", P.cancel_draft_order, qb, 1, "Khách đổi ý", None)

		print("== Q8 đóng QR -> tiền mặt -> tiền chuyển khoản vẫn về ==")
		q8, code8, amt8 = c.qr_draft("CA", "A")
		c.as_user("CA", P.close_qr, q8)
		c.pay_cash("CA", q8)
		r, e = c.webhook(pl(code8, amt8, "ZZTEST-CDQ-8"), secret=sa)
		nl = frappe.get_all("Notification Log", filters={"for_user": c.uid("CA"), "document_name": q8}, pluck="name")
		al, e1 = c.as_user("CA", P.get_payment_alerts)
		bl, e2 = c.as_user("CB", P.get_payment_alerts)
		c.ok("Q8 'Thanh toán trùng': đơn vẫn Paid (tiền mặt), needs_review", e is None and (r or {}).get("needs_review") and inv(q8).docstatus == 1,
			f"{r} {err_text(e)}")
		c.ok("Q8 Notification Log cho thu ngân tạo đơn (CA)", bool(nl), str(nl))
		c.ok("Q8 get_payment_alerts: CA thấy đơn, CB (chi nhánh khác) không thấy", e1 is None and e2 is None
			and [a["name"] for a in al or []] == [q8] and not bl and (al or [{}])[0].get("label") == "Thanh toán trùng", f"{al} / {bl}")
		c.finish_kitchen(q8)
		c.integrity("customer_display_qr", ["A", "B"])
	except Exception as ex:  # noqa: BLE001
		if str(ex).startswith("SKIP"):
			print(ex)
		else:
			c.ok("Lỗi ngoài dự kiến", False, f"{type(ex).__name__}: {ex}")
			traceback.print_exc()
	finally:
		frappe.publish_realtime = real_publish
		c.cleanup()
	return c.summary()
