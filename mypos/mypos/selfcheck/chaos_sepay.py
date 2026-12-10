def check_chaos_sepay():
	"""Test "phá" nhóm C — webhook SePay / thanh toán chuyển khoản (2026-12-09). Không gọi SePay thật: request giả ký HMAC.

	    bench --site <site> execute mypos.selfcheck.chaos_sepay.check_chaos_sepay

	C12 chữ ký / JSON / trường thiếu / trường rất dài; Error Log do request CHƯA xác thực.
	C13 trùng giao dịch: tuần tự + song song (khác chữ ký, cùng chữ ký).
	C14 số tiền thiếu / dư / 0 / âm; nội dung hoa-thường / khoảng trắng / bỏ "-" / nhiều mã / nội dung có chữ ngân hàng thêm vào.
	C15 mã đơn chi nhánh B, ký bằng secret A; ký bằng secret B nhưng accountNumber là VA của A.
	C16 webhook trước khi có đơn; sau khi hủy / trả hàng / đã thu tiền mặt.
	C17 hai webhook khác nhau cùng đơn song song; webhook song song với thu tiền mặt / hủy nháp.
	C18 webhook khi ca đã đóng (không ca mở / ca mới của người khác): tiền ghi vào đâu, phiếu đóng ca có lệch không.
	Quán thử A, B (test_shop), thu ngân tạm CA (A), CB (B), CA2 (A), quản lý MA (A). Dọn trong finally.
	"""
	import traceback

	import frappe
	from frappe.utils import add_to_date, flt, now_datetime

	from mypos.mypos.api import pos_api as P
	from mypos.selfcheck.chaos_common import Ctx, err_text

	c = Ctx("C (SePay)")

	def inv(name, *fields):
		return frappe.db.get_value("POS Invoice", name, list(fields or ("docstatus", "status", "payment_status", "transaction_ref")),
			as_dict=True)

	def pay_rows(name):
		return frappe.get_all("Sales Invoice Payment", filters={"parent": name, "parenttype": "POS Invoice"},
			fields=["mode_of_payment", "amount"])

	def errlog_count(prefix="SePay"):
		return frappe.db.count("Error Log", {"method": ["like", f"{prefix}%"]})

	def pl(code, amount, tid=None, **extra):
		return {"content": code, "transferAmount": amount, "id": tid or ("ZZTEST-CH-" + frappe.generate_hash(length=10)),
			"transferType": "in", "gateway": "ZZTEST", **extra}

	frappe.set_user("Administrator")
	try:
		A = c.shop("A")
		B = c.shop("B")
		c.mkuser("CA", ["POS CASHIER"], ["A"])
		c.mkuser("CA2", ["POS CASHIER"], ["A"])
		c.mkuser("CB", ["POS CASHIER"], ["B"])
		c.mkuser("MA", ["POS MANAGER"], ["A"])
		c.mkuser("MB", ["POS MANAGER"], ["B"])
		shift_a, e = c.open_shift("CA", "A")
		if e:
			raise e
		shift_b, e = c.open_shift("CB", "B")
		if e:
			raise e
		sa, sb = A["secret"], B["secret"]

		print("== C12. Chữ ký / JSON / trường thiếu / trường dài ==")
		name, code, amt = c.qr_draft("CA", "A")
		n0 = errlog_count()
		errs = []
		for i in range(5):
			_r, e = c.webhook(pl("ZZTEST-NOPE-" + frappe.generate_hash(length=6), 1000), secret="sai-" + frappe.generate_hash(length=8))
			errs.append(e)
		grew = errlog_count() - n0
		c.ok("C12a chữ ký SAI -> 403 ngay (không tiết lộ mã có / không tồn tại)", all(isinstance(x, frappe.PermissionError) for x in errs),
			err_text(errs[-1]))
		c.ok("C12b mỗi request chữ ký sai ghi ĐÚNG 1 Error Log (M4, kiểm chữ ký trước khi tra đơn)", grew == 5,
			f"Error Log SePay tăng {grew} sau 5 request giả")
		_r, e_real = c.webhook(pl(code, amt), secret="sai-" + frappe.generate_hash(length=8))
		c.ok("C12a2 chữ ký sai với MÃ ĐƠN CÓ THẬT -> cùng 403 như mã không tồn tại (không dò được mã)",
			isinstance(e_real, frappe.PermissionError) and str(e_real) == str(errs[-1]) and inv(name).docstatus == 0, err_text(e_real))
		_r, e = c.webhook(body=b"{not json", secret=sa)
		c.ok("C12c body không phải JSON (ký đúng) -> lỗi, không 500 ngầm", e is not None and not isinstance(e, (TypeError, AttributeError)), err_text(e))
		_r, e = c.webhook(body=b"[1,2,3]", secret=sa)
		c.ok("C12d body JSON là mảng -> lỗi có kiểm soát", e is not None, err_text(e))
		_r, e = c.webhook({"transferAmount": amt, "id": "x"}, secret=sa)
		c.ok("C12e thiếu content -> lỗi", e is not None and "nội dung" in str(e).lower(), err_text(e))
		_r, e = c.webhook(pl(code, amt, tid="Z" * 3000), secret=sa)
		row = inv(name, "docstatus", "transaction_ref")
		c.ok("C12f mã giao dịch 3000 ký tự: không làm hỏng đơn (hoặc thanh toán, hoặc lỗi rõ)", row.docstatus in (0, 1), err_text(e))
		c.note("C12f'", f"docstatus={row.docstatus}, len(transaction_ref)={len(row.transaction_ref or '')}, lỗi={err_text(e)}")
		if row.docstatus == 0:
			_r, e = c.webhook(pl(code, amt), secret=sa)
			c.ok("C12g gửi lại giao dịch hợp lệ sau lỗi -> Paid", inv(name).docstatus == 1, err_text(e))
		n1 = errlog_count()
		_r, e = c.webhook(pl("X" * 20000, 1000), secret="sai")
		big = frappe.get_all("Error Log", filters={"method": ["like", "SePay%"], "creation": [">=", add_to_date(now_datetime(), seconds=-30)]},
			fields=["error"], order_by="creation desc", limit=3)
		c.ok("C12h nội dung 20.000 ký tự, chữ ký sai -> không ghi nguyên nội dung vào Error Log", all(len(x.error or "") < 20000 for x in big),
			f"độ dài log: {[len(x.error or '') for x in big]}")

		print("== C13. Trùng giao dịch ==")
		name, code, amt = c.qr_draft("CA", "A")
		tid = "ZZTEST-DUP-" + frappe.generate_hash(length=8)
		r1, e1 = c.webhook(pl(code, amt, tid), secret=sa)
		r2, e2 = c.webhook(pl(code, amt, tid), secret=sa)
		c.ok("C13a lần 1 Paid, lần 2 (ký mới) already_processed", inv(name).docstatus == 1 and (r2 or {}).get("already_processed"),
			f"{err_text(e1)} / {r2 or err_text(e2)}")
		c.ok("C13b chỉ 1 dòng thanh toán = tổng đơn", len(pay_rows(name)) == 1 and flt(pay_rows(name)[0].amount) == amt, str(pay_rows(name)))

		name, code, amt = c.qr_draft("CA", "A")
		tid = "ZZTEST-PAR-" + frappe.generate_hash(length=8)
		Sx = __import__("mypos.selfcheck.sepay_sign", fromlist=["x"])

		def hook_job(payload, secret, ts=None, sig=None):
			def _f():
				from werkzeug.wrappers import Request

				from mypos.mypos.doctype.sepay import sepay as S

				env = Sx.webhook_environ(payload, secret, timestamp=ts, signature=sig)
				frappe.local.request = Request(env)
				return S.sepay_webhook()
			return _f

		out = c.parallel([("w1", "Guest", hook_job(pl(code, amt, tid), sa)), ("w2", "Guest", hook_job(pl(code, amt, tid), sa)),
			("w3", "Guest", hook_job(pl(code, amt, tid), sa))])
		ok_n = sum(1 for v in out.values() if v[0] == "ok" and not (v[1] or {}).get("already_processed") and (v[1] or {}).get("docstatus") == 1)
		c.ok("C13c 3 webhook CÙNG giao dịch song song: đúng 1 lần xác nhận, đơn Paid 1 lần", ok_n == 1 and inv(name).docstatus == 1,
			str({k: (v[0], (v[1] if v[0] == "ok" else err_text(v[1]))) for k, v in out.items()}))
		c.ok("C13d sau song song: 1 dòng thanh toán", len(pay_rows(name)) == 1, str(pay_rows(name)))

		name, code, amt = c.qr_draft("CA", "A")
		from mypos.mypos.doctype.sepay import sepay as S

		body = frappe.as_json(pl(code, amt)).encode()
		ts = Sx.next_timestamp()
		sig = S.sepay_signature(sa, ts, body)

		def same_sig_job():
			from werkzeug.wrappers import Request

			frappe.local.request = Request(Sx.webhook_environ(body=body, secret=sa, timestamp=ts, signature=sig))
			return S.sepay_webhook()

		out = c.parallel([("r1", "Guest", same_sig_job), ("r2", "Guest", same_sig_job)])
		c.ok("C13e phát lại ĐÚNG request (cùng chữ ký) song song: đơn Paid 1 lần", inv(name).docstatus == 1 and len(pay_rows(name)) == 1,
			str({k: (v[0], err_text(v[1]) if v[0] != "ok" else "ok") for k, v in out.items()}))

		print("== C14. Số tiền / nội dung ==")
		from mypos.mypos.doctype.pos_invoice_hooks import order_cancel as OC
		from mypos.mypos.doctype.sepay import sepay as SP

		def review(n):
			row = frappe.db.get_value("POS Invoice", n, ["sepay_payment_log", "docstatus"], as_dict=True)
			return SP.payment_review_of(row.sepay_payment_log, row.docstatus, n)

		def notified(n):
			return frappe.db.count("Notification Log", {"document_type": "POS Invoice", "document_name": n, "for_user": c.uid("MA")})

		def comments(n):
			return frappe.get_all("Comment", filters={"reference_doctype": "POS Invoice", "reference_name": n, "comment_type": "Info"},
				pluck="content")

		# 2026-12-10 (câu 4): lệch số tiền -> giữ Draft, ghi số tiền thực nhận lên đơn, báo quản lý, KHÔNG ném lỗi.
		short, code_s, amt_s = c.qr_draft("CA", "A")
		r, e = c.webhook(pl(code_s, amt_s - 1000, "ZZTEST-SHORT-1"), secret=sa)
		rv = review(short)
		c.ok("C14a1 chuyển THIẾU 1.000 -> giữ Draft, needs_review (không lỗi)", inv(short).docstatus == 0 and (r or {}).get("needs_review"),
			f"{r or err_text(e)}")
		c.ok("C14a2 ghi số tiền thực nhận lên đơn: nhận amt-1000, diff -1000, nhãn 'Chuyển thiếu'",
			rv and rv["received"] == amt_s - 1000 and rv["diff"] == -1000 and rv["label"] == "Chuyển thiếu" and rv["kind"] == "amount_mismatch", str(rv))
		c.ok("C14a3 Comment trên đơn + Notification Log cho quản lý chi nhánh", any("Chuyển thiếu" in x for x in comments(short)) and notified(short) >= 1,
			f"comment={len(comments(short))}, notify={notified(short)}")
		r, e = c.webhook(pl(code_s, amt_s - 1000, "ZZTEST-SHORT-1"), secret=sa)
		c.ok("C14a4 SePay gửi lại CÙNG giao dịch -> không ghi thêm (idempotent)", review(short)["count"] == 1 and (r or {}).get("needs_review"),
			str(review(short)))
		r, e = c.webhook(pl(code_s, 1000, "ZZTEST-SHORT-2"), secret=sa)
		rv = review(short)
		# 2026-12-10 (chủ dự án): khách chuyển BÙ qua SePay làm tổng ĐỦ -> tự xác nhận; dòng thanh toán chuyển khoản = đúng số cần thu.
		c.ok("C14a5 khách chuyển bù 1.000 qua SePay (giao dịch thứ 2) -> tổng đủ -> TỰ XÁC NHẬN, 1 dòng chuyển khoản = tổng đơn",
			inv(short).docstatus == 1 and not rv["pending"] and rv["refund_due"] == 0
			and [(x.mode_of_payment, flt(x.amount)) for x in pay_rows(short)] == [(A["mop_bank"], amt_s)], f"{rv} {r or err_text(e)}")
		c.finish_kitchen(short)
		short, code_s, amt_s = c.qr_draft("CA", "A")  # đơn thiếu mới cho các bước sau
		c.webhook(pl(code_s, amt_s - 1000, "ZZTEST-SHORT-3"), secret=sa)
		over, code_o, amt_o = c.qr_draft("CA", "A")
		r, e = c.webhook(pl(code_o, amt_o + 5000, "ZZTEST-OVER-1"), secret=sa)
		rv = review(over)
		c.ok("C14a6 chuyển DƯ 5.000 -> giữ Draft, nhãn 'Chuyển dư', diff +5000",
			inv(over).docstatus == 0 and rv and rv["diff"] == 5000 and rv["label"] == "Chuyển dư", str(rv))
		lst, e = c.as_user("CA", P.get_orders, "draft")
		got = {o["name"]: o.get("payment_review") for o in (lst or [])}
		c.ok("C14a7 màn Đơn hàng (get_orders) trả payment_review cho đơn lệch, không lộ sepay_payment_log",
			bool(got.get(short) and got.get(over)) and all("sepay_payment_log" not in o for o in (lst or [])),
			str({k: v for k, v in got.items() if v}) + err_text(e))
		det, e = c.as_user("MA", P.get_order_detail, short)
		c.ok("C14a8 chi tiết đơn (quản lý) có payment_review", bool(det and det.get("payment_review") and det["payment_review"]["received"] == amt_s - 1000),
			str((det or {}).get("payment_review")) + " " + err_text(e))
		stale = set(OC._stale_drafts(False, 0))
		c.ok("C14a9 job tự hủy BỎ QUA đơn đã có tiền về cần xử lý", short not in stale and over not in stale, f"{short in stale}, {over in stale}")
		warn = OC.closing_warnings(A["pos_profile"])
		c.ok("C14a10 đóng ca: đơn lệch nằm trong cảnh báo 'tiền về cần xử lý'", short in warn["money_review"] and over in warn["money_review"], str(warn))
		name, code, amt = c.qr_draft("CA", "A")
		for label, money in (("0", 0), ("âm", -amt)):
			_r, e = c.webhook(pl(code, money), secret=sa)
			c.ok(f"C14a11 số tiền {label} -> lỗi, không thanh toán, không ghi nhận", inv(name).docstatus == 0 and e is not None and not review(name),
				err_text(e))
		# Q3c: đơn có tiền CK chờ xử lý -> chặn Thu tiền mặt / Hủy nháp ở SERVER (mọi role).
		_r, e = c.pay_cash("CA", over)
		c.ok("C14b1 Thu tiền mặt đơn đã nhận CK (chờ xử lý) -> chặn ở server", e is not None and "chờ xử lý" in str(e) and inv(over).docstatus == 0,
			err_text(e))
		_r, e = c.as_user("MA", P.cancel_draft_order, over, 1, "Khác", "thử hủy")
		c.ok("C14b2 Hủy nháp đơn đã nhận CK -> chặn (phải dùng Hoàn tiền)", e is not None and inv(over).docstatus == 0, err_text(e))
		# 2026-12-10: thu ngân CHỦ CA và quản lý chi nhánh đều xử lý được; thu ngân KHÔNG phải chủ ca / pha chế bị chặn; lý do bắt buộc.
		_r, e = c.as_user("CA2", P.resolve_payment_review, over, "confirm", "thu ngân không phải chủ ca")
		c.ok("C14b3 POS CASHIER không phải chủ ca -> PermissionError", isinstance(e, frappe.PermissionError), err_text(e))
		_r, e = c.as_user("MB", P.resolve_payment_review, over, "confirm", "quản lý chi nhánh B")
		c.ok("C14b4 POS MANAGER chi nhánh KHÁC -> chặn", e is not None and inv(over).docstatus == 0, err_text(e))
		_r, e = c.as_user("MA", P.resolve_payment_review, over, "confirm", "")
		c.ok("C14b5 thiếu lý do -> chặn", e is not None and "lý do" in str(e), err_text(e))
		short2, code_s2, amt_s2 = c.qr_draft("CA", "A")
		c.webhook(pl(code_s2, amt_s2 - 2000, "ZZTEST-SHORT2-1"), secret=sa)
		_r, e = c.as_user("MA", P.resolve_payment_review, short2, "confirm", "khách nói đã chuyển đủ")
		c.ok("C14b6 xác nhận đơn chuyển THIẾU -> chặn (thu bù / hoàn tiền)", e is not None and inv(short2).docstatus == 0, err_text(e))
		res, e = c.as_user("MA", P.resolve_payment_review, short2, "refund", "khách hủy, hoàn tiền", amount=amt_s2 - 2000, method="bank",
			note="CK hoàn về TK khách 0123")
		rv2 = review(short2)
		adj = (rv2 or {}).get("adjustments") or []
		c.ok("C14b7 Hoàn tiền + hủy đơn thiếu: đơn Hủy, bản ghi hoàn (hình thức, số, người, giờ, lý do, ghi chú), không còn chờ hoàn",
			e is None and inv(short2).docstatus == 2 and rv2 and not rv2["pending"] and rv2["refund_due"] == 0 and len(adj) == 1
			and adj[0]["type"] == "refund" and adj[0]["method"] == "bank" and adj[0]["amount"] == amt_s2 - 2000 and adj[0]["by"] == c.uid("MA")
			and adj[0]["reason"] and "0123" in adj[0]["note"] and adj[0]["at"], f"{rv2} {err_text(e)}")
		_r, e = c.as_user("CA", P.resolve_payment_review, short, "collect", "khách đưa thêm tiền mặt", amount=2000, method="cash")
		c.ok("C14b8a thu bù VƯỢT phần thiếu -> chặn", e is not None and inv(short).docstatus == 0, err_text(e))
		res, e = c.as_user("CA", P.resolve_payment_review, short, "collect", "khách đưa thêm tiền mặt", amount=1000, method="cash")
		rv = review(short)
		rows = sorted((x.mode_of_payment, flt(x.amount)) for x in pay_rows(short))
		c.ok("C14b8 THU NGÂN chủ ca 'Đã thu bù' 1.000 tiền mặt -> đủ -> tự xác nhận; dòng thanh toán: chuyển khoản + tiền mặt",
			e is None and inv(short).docstatus == 1 and rows == sorted([(A["mop_bank"], amt_s - 1000), (A["mop_cash"], 1000.0)])
			and rv["resolution"]["resolution"] == "confirm" and not rv["pending"] and rv["refund_due"] == 0, f"{rows} {rv} {err_text(e)}")
		res, e = c.as_user("MA", P.resolve_payment_review, over, "confirm", "khách chuyển dư")
		rv = review(over)
		c.ok("C14b9 Xác nhận đơn chuyển DƯ: Paid đúng tổng đơn, phần dư 5.000 -> 'Chờ hoàn'",
			e is None and inv(over).docstatus == 1 and flt(sum(x.amount for x in pay_rows(over))) == amt_o and rv["refund_due"] == 5000
			and rv["status"] == "refund_due" and rv["label"] == "Chờ hoàn", f"{rv} {err_text(e)}")
		det, e = c.as_user("CA", P.get_order_detail, over)
		c.ok("C14b10 chi tiết đơn (thu ngân chủ ca) thấy Chờ hoàn + nút Đã hoàn", det and det["payment_review"]["refund_due"] == 5000
			and det["payment_review"]["can_refund"], str((det or {}).get("payment_review")))
		_r, e = c.as_user("CA", P.resolve_payment_review, over, "refund", "hoàn dư", amount=6000, method="cash")
		c.ok("C14b11 Đã hoàn vượt số chờ hoàn -> chặn", e is not None and review(over)["refund_due"] == 5000, err_text(e))
		_r, e = c.as_user("CA", P.resolve_payment_review, over, "refund", "hoàn dư tại quầy", amount=5000, method="cash", note="đưa tiền mặt")
		rv = review(over)
		c.ok("C14b12 Đã hoàn 5.000 tiền mặt: hết Chờ hoàn, bản ghi gắn ca đang mở", e is None and rv["refund_due"] == 0 and rv["refunded_cash"] == 5000
			and rv["adjustments"][-1]["pos_opening_entry"] == shift_a, f"{rv} {err_text(e)}")
		for n_ in (short, over):
			c.finish_kitchen(n_)
		_r, e = c.webhook(pl("  " + code.lower() + "  ", amt), secret=sa)
		c.ok("C14b chữ thường + khoảng trắng -> vẫn khớp, Paid", inv(name).docstatus == 1, err_text(e))
		name, code, amt = c.qr_draft("CA", "A")
		_r, e = c.webhook(pl(code.replace("-", ""), amt), secret=sa)
		c.ok("C14c bỏ dấu '-' -> khớp, Paid", inv(name).docstatus == 1, err_text(e))
		name, code, amt = c.qr_draft("CA", "A")
		name2, code2, amt2 = c.qr_draft("CA", "A")
		_r, e = c.webhook(pl(f"{code} {code2}", amt), secret=sa)
		c.ok("C14d nội dung chứa 2 mã -> không thanh toán nhầm đơn nào", inv(name).docstatus == 0 and inv(name2).docstatus == 0, err_text(e))
		c.ok("C14d2 nhiều mã -> gắn cờ 'nhiều mã' cho quản lý trên cả 2 đơn", (review(name) or {}).get("kind") == "ambiguous"
			and (review(name2) or {}).get("kind") == "ambiguous", f"{review(name)} / {review(name2)}")
		for n_ in (name, name2):
			c.as_user("MA", P.resolve_payment_review, n_, "refund", "ZZTEST dọn C14d", method="bank")
		name, code, amt = c.qr_draft("CA", "A")
		name2, code2, amt2 = c.qr_draft("CA", "A")
		noisy = f"MBVCB.9988776.{code}.CT tu 0123456 toi ZZ"
		_r, e = c.webhook({**pl(noisy, amt), "code": code}, secret=sa)
		c.ok("C14e content có chữ ngân hàng thêm vào + field code = mã đúng -> Paid", inv(name).docstatus == 1, err_text(e))
		_r, e = c.webhook(pl(f"chuyen tien {code2} cam on", amt2), secret=sa)
		c.ok("C14f content có mã đơn ở giữa câu (không có field code) -> Paid", inv(name2).docstatus == 1, err_text(e))
		for n_ in (name, name2):
			if inv(n_).docstatus == 0:
				c.as_user("CA", P.cancel_draft_order, n_, 1, "Khác", "ZZTEST dọn C14")

		print("== C14x. Giá lệch bảng giá lúc tiền về (Q9) ==")
		pm, code_p, amt_p = c.qr_draft("CA", "A")
		ip = frappe.db.get_value("Item Price", {"item_code": A["item"], "price_list": A["price_list"]})
		frappe.db.set_value("Item Price", ip, "price_list_rate", 31000)
		frappe.db.commit()
		r, e = c.webhook(pl(code_p, amt_p, "ZZTEST-PRICE-1"), secret=sa)
		frappe.db.set_value("Item Price", ip, "price_list_rate", 30000)
		frappe.db.commit()
		rv = review(pm)
		c.ok("C14x1 Item Price đổi sau khi sinh QR, tiền về đúng số cũ -> không tự xác nhận, 'Giá đơn lệch bảng giá'",
			inv(pm).docstatus == 0 and rv and rv["kind"] == "price_mismatch", f"{rv} {err_text(e)}")
		_r, e = c.as_user("MA", P.resolve_payment_review, pm, "confirm", "giữ giá lúc khách đặt")
		c.ok("C14x2 quản lý xác nhận đơn lệch giá (chấp nhận giá lúc đặt) -> Paid", e is None and inv(pm).docstatus == 1, err_text(e))
		c.finish_kitchen(pm)

		print("== C15. Chéo chi nhánh ==")
		nb, codeb, amtb = c.qr_draft("CB", "B")
		_r, e = c.webhook(pl(codeb, amtb), secret=sa)
		# M4 (2026-12-10): chữ ký A hợp lệ -> chỉ tra đơn trong chi nhánh A -> mã của B "không tìm thấy"; đơn B không đổi.
		c.ok("C15a mã đơn B ký bằng secret A -> không khớp (chỉ tra trong chi nhánh A), đơn B vẫn Draft",
			e is not None and not (_r or {}).get("success") and inv(nb).docstatus == 0 and not review(nb), err_text(e))
		va_a = frappe.db.get_value("Branch", A["branch"], "sepay_va_account")
		frappe.db.set_value("Branch", A["branch"], "sepay_va_account", "ZZTESTVA-A")
		frappe.db.set_value("Branch", B["branch"], "sepay_va_account", "ZZTESTVA-B")
		frappe.db.commit()
		_r, e = c.webhook({**pl(codeb, amtb), "accountNumber": "ZZTESTVA-A"}, secret=sb)
		row = inv(nb)
		# Câu 2 (2026-12-10): giữ nguyên cách xác thực SePay hiện tại -> chỉ ghi nhận hành vi.
		c.note("C15b", f"tiền vào VA của A (accountNumber) nhưng mã đơn B, ký secret B: docstatus={row.docstatus} "
			f"(webhook không đối chiếu accountNumber; giữ nguyên theo quyết định) {err_text(e)}")
		frappe.db.set_value("Branch", A["branch"], "sepay_va_account", va_a)
		frappe.db.commit()
		if inv(nb).docstatus == 0:
			c.as_user("CB", P.cancel_draft_order, nb, 1, "Khác", "ZZTEST dọn C15")

		print("== C16. Webhook trước / sau vòng đời đơn ==")
		n0 = errlog_count("SePay POS Invoice Not Found")
		_r, e = c.webhook(pl("POS-ZZTEST-CHUA-CO-20261209-ABCDEF", 30000), secret=sa)
		c.ok("C16a mã chưa có đơn -> lỗi 'không tìm thấy' (SePay gửi lại sau)", e is not None, err_text(e))
		c.note("C16a'", f"Error Log 'Not Found' +{errlog_count('SePay POS Invoice Not Found') - n0}; không có cơ chế tự khớp lại khi đơn xuất hiện sau.")
		name, code, amt = c.qr_draft("CA", "A")
		c.as_user("CA", P.cancel_draft_order, name, 1, "Khách đổi ý", None)
		r, e = c.webhook(pl(code, amt, "ZZTEST-LATE-1"), secret=sa)
		row = inv(name, "docstatus", "custom_late_payment")
		c.ok("C16b sau khi hủy -> không mở lại đơn, cờ tiền về sau hủy", row.docstatus == 2 and row.custom_late_payment == 1 and (r or {}).get("needs_review"),
			f"{row} / {r or err_text(e)}")
		name, code, amt = c.qr_draft("CA", "A")
		c.pay_cash("CA", name)
		r, e = c.webhook(pl(code, amt), secret=sa)
		c.ok("C16c đã thu tiền mặt rồi tiền CK về -> needs_review, không ghi đè thanh toán tiền mặt",
			(r or {}).get("needs_review") and [p.mode_of_payment for p in pay_rows(name)] == [A["mop_cash"]], f"{r or err_text(e)} / {pay_rows(name)}")
		rv = review(name)
		c.ok("C16c2 Q6b: ghi 'Thanh toán trùng' lên đơn + Comment + báo quản lý, toàn bộ tiền trùng -> Chờ hoàn", rv and rv["kind"] == "duplicate"
			and rv["refund_due"] == amt and notified(name) >= 1 and any("Thanh toán trùng" in x for x in comments(name)), f"{rv}, notify={notified(name)}")
		_r, e = c.as_user("MA", P.resolve_payment_review, name, "confirm", "thử xác nhận")
		c.ok("C16c3 đơn đã thanh toán: không 'xác nhận' lại được", e is not None, err_text(e))
		_r, e = c.as_user("MA", P.resolve_payment_review, name, "refund", "khách chuyển trùng, đã hoàn", amount=amt, method="bank", note="hoàn CK")
		rv = review(name)
		c.ok("C16c4 quản lý ghi 'Đã hoàn' tiền trùng: đơn vẫn đã thanh toán (tiền mặt), hết Chờ hoàn", e is None and inv(name).docstatus == 1
			and rv["refunded_bank"] == amt and rv["refund_due"] == 0, f"{rv} {err_text(e)}")
		pc = frappe.db.get_value("POS Invoice", name, ["payment_code", "payment_status"], as_dict=True)
		c.note("C16c2", f"câu 6: thu tiền mặt sau khi đã sinh QR -> payment_code còn trên đơn: {bool(pc.payment_code)}, "
			f"payment_status={pc.payment_status}")
		# Câu 6: đơn QR khách tự đặt đã quá 15 phút (khách thấy "Hết hạn") nhưng còn trong 5 phút đệm, ca còn mở.
		from mypos.mypos.api import customer_order_api as Q6
		from mypos.mypos.doctype.pos_invoice_hooks import order_cancel as OC6

		c.clear_rate_limits()
		tok6 = c.guest_login("A", "0913" + frappe.generate_hash(length=6).translate(str.maketrans("abcdef", "123456"))[:6], "ZZTEST CHAOS Q6")
		o6, e = c.guest(Q6.create_order, tok6, frappe.as_json([{"item_code": A["item"], "qty": 1, "options": []}]), "Take Away")
		q6, e = c.guest(Q6.create_payment_qr, tok6, o6["invoice_name"])
		frappe.db.set_value("POS Invoice", o6["invoice_name"], "creation", add_to_date(now_datetime(), minutes=-17), update_modified=False)
		frappe.db.commit()
		st, _e = c.guest(Q6.get_order, tok6, o6["invoice_name"])
		_q, eq = c.guest(Q6.create_payment_qr, tok6, o6["invoice_name"])
		r, e = c.webhook(pl(q6["payment_code"], flt(q6["amount"]), "ZZTEST-Q6-LATE"), secret=sa)
		row = inv(o6["invoice_name"])
		st2, _e = c.guest(Q6.get_order, tok6, o6["invoice_name"])
		c.note("C16e", f"đơn QR 17 phút: khách thấy stage={st and st['stage']}, sinh lại QR: {err_text(eq)}; webhook về trong 5 phút đệm: "
			f"docstatus={row.docstatus}, stage sau đó={st2 and st2['stage']} ({(r or {}).get('message') or err_text(e)})")
		rv = review(o6["invoice_name"])
		c.ok("C16e Q6a: tiền về sau khi đơn QR quá hạn (khách thấy 'Hết hạn') -> giữ nháp, 'Tiền về sau hết hạn', báo quản lý",
			row.docstatus == 0 and rv and rv["kind"] == "qr_expired" and (r or {}).get("needs_review"), f"{row} {rv} {err_text(e)}")
		_r, e = c.as_user("MA", P.resolve_payment_review, o6["invoice_name"], "confirm", "khách vẫn muốn lấy món")
		c.ok("C16e2 quản lý xác nhận đơn QR hết hạn -> Paid", e is None and inv(o6["invoice_name"]).docstatus == 1, err_text(e))
		c.finish_kitchen(o6["invoice_name"])
		o7, e = c.guest(Q6.create_order, tok6, frappe.as_json([{"item_code": A["item"], "qty": 1, "options": []}]), "Take Away")
		q7, e = c.guest(Q6.create_payment_qr, tok6, o7["invoice_name"])
		OC6.cancel_draft(o7["invoice_name"], OC6.REASON_QR_EXPIRED, OC6.SOURCE_AUTO_QR)  # như job sau 15 + 5 phút
		frappe.db.commit()
		r, e = c.webhook(pl(q7["payment_code"], flt(q7["amount"]), "ZZTEST-Q6-AFTER-JOB"), secret=sa)
		row = inv(o7["invoice_name"], "docstatus", "custom_late_payment", "payment_status")
		c.ok("C16f webhook sau khi job đã hủy đơn QR hết hạn: không thanh toán, cờ 'tiền về sau hủy'",
			row.docstatus == 2 and row.custom_late_payment == 1 and not pay_rows(o7["invoice_name"]) or (row.docstatus == 2 and row.custom_late_payment == 1),
			f"{row} / {r or err_text(e)}")
		name, code, amt = c.qr_draft("CA", "A")
		c.webhook(pl(code, amt, "ZZTEST-RET-1"), secret=sa)
		from mypos.mypos.api import return_api as RA

		det, _e = c.as_user("CA", P.get_order_detail, name)
		ret, e = c.as_user("CA", RA.return_order, name, frappe.as_json([{"row": det["items"][0]["row"], "qty": 1}]) if det else "[]",
			"ZZTEST trả", "zztest-" + frappe.generate_hash(length=12))
		r, e2 = c.webhook(pl(code, amt, "ZZTEST-RET-2"), secret=sa)
		c.ok("C16d đơn đã trả hàng, tiền CK về lần 2 -> needs_review, không tạo thêm thanh toán", (r or {}).get("needs_review") and len(pay_rows(name)) == 1,
			f"trả: {ret or err_text(e)} / webhook: {r or err_text(e2)}")

		print("== C17. Đồng thời ==")
		name, code, amt = c.qr_draft("CA", "A")
		out = c.parallel([("w_a", "Guest", hook_job(pl(code, amt, "ZZTEST-T1-" + frappe.generate_hash(length=5)), sa)),
			("w_b", "Guest", hook_job(pl(code, amt, "ZZTEST-T2-" + frappe.generate_hash(length=5)), sa))])
		row = inv(name)
		c.ok("C17a 2 giao dịch KHÁC nhau cùng đơn song song: đơn Paid đúng 1 lần, 1 dòng thanh toán", row.docstatus == 1 and len(pay_rows(name)) == 1,
			str({k: (v[0], err_text(v[1]) if v[0] != "ok" else v[1].get("message")) for k, v in out.items()}))
		c.note("C17a'", "Giao dịch thua (tiền thật thứ 2) -> " + str([err_text(v[1]) if v[0] != "ok" else v[1].get("message") for v in out.values()]))

		name, code, amt = c.qr_draft("CA", "A")

		def cash_job():
			return P.pay_cash(name)

		out = c.parallel([("webhook", "Guest", hook_job(pl(code, amt, "ZZTEST-WC-" + frappe.generate_hash(length=5)), sa)),
			("cash", "CA", cash_job)])
		row = inv(name)
		rows = pay_rows(name)
		c.ok("C17b webhook song song thu tiền mặt: đúng 1 lần submit, 1 dòng thanh toán", row.docstatus == 1 and len(rows) == 1,
			str({k: (v[0], err_text(v[1]) if v[0] != "ok" else "ok") for k, v in out.items()}) + f" / {rows}")
		both_ok = all(v[0] == "ok" for v in out.values())
		c.ok("C17c không có chuyện CẢ HAI báo thành công (một bên phải biết mình thua)", not both_ok,
			str({k: v[0] for k, v in out.items()}))

		name, code, amt = c.qr_draft("CA", "A")

		def cancel_job():
			from mypos.mypos.doctype.pos_invoice_hooks import order_cancel as OC

			return P.cancel_draft_order(name, 1, "Khách đổi ý", None)

		out = c.parallel([("webhook", "Guest", hook_job(pl(code, amt, "ZZTEST-WX-" + frappe.generate_hash(length=5)), sa)),
			("cancel", "CA", cancel_job)])
		row = inv(name, "docstatus", "status", "payment_status", "custom_late_payment", "transaction_ref")
		consistent = (row.docstatus == 1 and row.payment_status == "Đã thanh toán") or (row.docstatus == 2 and row.payment_status == "Hủy")
		outs = {k: (v[0], err_text(v[1]) if v[0] != "ok" else "ok") for k, v in out.items()}
		c.ok("C17d webhook song song hủy nháp: trạng thái cuối nhất quán (Paid hoặc Hủy, không lai)", consistent, f"{row} / {outs}")
		if row.docstatus == 2:
			c.note("C17d'", f"hủy thắng; tiền về sau hủy -> custom_late_payment={row.custom_late_payment} (webhook gửi lại sẽ gắn cờ)")

		print("== C18. Webhook khi ca đã đóng ==")
		c.integrity("C(trước C18)", ["A", "B"])
		from mypos.mypos.api import customer_order_api as Q

		tok = c.guest_login("A", "0912" + frappe.generate_hash(length=6).translate(str.maketrans("abcdef", "123456"))[:6], "ZZTEST CHAOS C18")
		o, e = c.guest(Q.create_order, tok, frappe.as_json([{"item_code": A["item"], "qty": 1, "options": []}]), "Take Away")
		if e:
			raise e
		name = o["invoice_name"]
		q, e = c.guest(Q.create_payment_qr, tok, name)
		if e:
			raise e
		code, amt = q["payment_code"], flt(q["amount"])
		# Đơn QR quá 15 phút (không chặn đóng ca theo order_cancel.closing_blockers) nhưng còn trong 5 phút đệm webhook.
		frappe.db.set_value("POS Invoice", name, "creation", add_to_date(now_datetime(), minutes=-16), update_modified=False)
		frappe.db.commit()
		for inv_name in frappe.get_all("POS Invoice", filters={"pos_profile": A["pos_profile"], "docstatus": 1, "is_return": 0}, pluck="name"):
			c.finish_kitchen(inv_name)
		ce, e = c.close("CA", shift_a)
		c.ok("C18a đóng ca A khi còn đơn QR 16 phút đang chờ -> được (theo quy tắc hiện tại)", ce is not None, err_text(e))
		r, e = c.webhook(pl(code, amt, "ZZTEST-AFTER-CLOSE"), secret=sa)
		row = inv(name, "docstatus", "payment_status", "sepay_payment_log", "custom_late_payment")
		rv = review(name)
		c.ok("C18b tiền về sau khi đóng ca (không có ca mở): giữ Draft, needs_review, KHÔNG lỗi",
			row.docstatus == 0 and (r or {}).get("needs_review"), f"docstatus={row.docstatus}, {r or err_text(e)}")
		c.ok("C18b2 gắn 'Tiền về sau đóng ca' + số tiền nhận + báo quản lý",
			bool(rv and rv["kind"] == "closed_shift" and rv["label"] == "Tiền về sau đóng ca" and rv["received"] == amt and notified(name) >= 1),
			f"{rv}, notify={notified(name)}")
		shift_a2, e = c.open_shift("CA2", "A")
		if e:
			c.ok("C18c CA2 mở ca mới", False, err_text(e))
		else:
			r, e = c.webhook(pl(code, amt, "ZZTEST-AFTER-CLOSE-2"), secret=sa)
			row = inv(name, "docstatus", "owner", "status")
			c.ok("C18c ca mới của NGƯỜI KHÁC (CA2) đang mở, SePay gửi giao dịch khác: vẫn KHÔNG submit, không đổi owner",
				row.docstatus == 0 and row.owner == c.uid("CA") and review(name)["count"] == 2, f"{row} / {r or err_text(e)}")
			warn = OC.closing_warnings(A["pos_profile"])
			c.ok("C18c2 cảnh báo đóng ca liệt kê đơn này (không chặn)", name in warn["money_review"], str(warn))
			for inv_name in frappe.get_all("POS Invoice", filters={"pos_profile": A["pos_profile"], "docstatus": 1, "is_return": 0,
					"status": ["!=", "Consolidated"]}, pluck="name"):
				c.finish_kitchen(inv_name)
			ce2, e2 = c.close("CA2", shift_a2)
			row = inv(name, "docstatus", "status", "owner")
			c.ok("C18d đóng ca CA2 vẫn được (cảnh báo, không chặn); đơn không thành Paid mồ côi", ce2 is not None and row.docstatus == 0,
				f"đơn {name}: {row}, đóng ca CA2: {ce2 or err_text(e2)}")
		c.ok("C18e job tự hủy không hủy đơn có tiền về sau đóng ca", name not in set(OC._stale_drafts(True, 0)))
		_r, e = c.as_user("MA", P.resolve_payment_review, name, "confirm", "thử xác nhận")
		c.ok("C18f xác nhận đơn tiền về sau đóng ca khi ca người tạo đã đóng -> chặn (đơn sẽ mồ côi)", e is not None and inv(name).docstatus == 0,
			err_text(e))
		_r, e = c.as_user("MA", P.resolve_payment_review, name, "refund", "ca đã đóng, hoàn tiền cho khách", method="bank", note="hoàn CK")
		rv = review(name)
		c.ok("C18g hoàn tiền + hủy: đơn Hủy, số hoàn mặc định = tổng đã nhận (2 giao dịch), hết Chờ hoàn", e is None and inv(name).docstatus == 2
			and rv["refunded_bank"] == 2 * amt and rv["refund_due"] == 0, f"{rv} {err_text(e)}")
		c.integrity("C", ["A", "B"], allow_drafts=[name])

	except Exception as ex:  # noqa: BLE001
		if str(ex).startswith("SKIP"):
			print(ex)
		else:
			c.ok("Lỗi ngoài dự kiến", False, f"{type(ex).__name__}: {ex}")
			traceback.print_exc()
	finally:
		c.cleanup()
	return c.summary()
