def check_order_qr_download():
	"""Lưu ảnh QR thanh toán ở /order qua server (2026-12-15, docs/rules/order-qr.md §8).

	    bench --site <site> execute mypos.selfcheck.order_qr_download_check.check_order_qr_download

	Máy chủ ảnh VietQR được GIẢ LẬP (thay requests.get trong lúc test) -> không phụ thuộc mạng ngoài; ghi lại URL server tự ghép.
	  D1 create_payment_qr trả số phút hạn (= QR_PAY_WINDOW_MINUTES), không trả số tài khoản
	  D2 tải ảnh đơn của mình: file tải xuống, tên = mã đơn, URL do server ghép (đúng máy chủ, số tiền, mã thanh toán, tài khoản)
	  D3 đơn của phiên khác / đơn không tồn tại -> cùng lỗi "Không tìm thấy đơn", không gọi máy chủ ảnh
	  D4 không truyền được đường dẫn bất kỳ (tham số url lạ -> từ chối; URL gọi đi luôn do server ghép)
	  D5 lỗi mạng tới máy chủ ảnh / trả về không phải ảnh -> thông báo tiếng Việt
	  D6 đơn hết hạn / đã thanh toán / đang kiểm tra thanh toán -> từ chối
	"""
	import traceback
	from urllib.parse import parse_qs, urlparse

	import frappe
	import requests
	from frappe.utils import add_to_date, flt, now_datetime

	from mypos.mypos.api import customer_order_api as Q
	from mypos.mypos.doctype.pos_invoice_hooks.order_cancel import QR_PAY_WINDOW_MINUTES
	from mypos.selfcheck.chaos_common import Ctx, err_text

	c = Ctx("order_qr_download (lưu ảnh QR /order)")
	PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
	calls = []
	mode = {"kind": "ok"}
	real_get = requests.get

	class FakeRaw:
		def __init__(self, data):
			self.data = data

		def read(self, n=-1, decode_content=True):
			return self.data[:n] if n and n > 0 else self.data

	class FakeResp:
		def __init__(self, status, ctype, data):
			self.status_code = status
			self.headers = {"Content-Type": ctype}
			self.raw = FakeRaw(data)

	def fake_get(url, *a, **kw):
		calls.append(url)
		if mode["kind"] == "neterr":
			raise requests.ConnectionError("ZZTEST mất mạng")
		if mode["kind"] == "html":
			return FakeResp(200, "text/html; charset=utf-8", b"<html>not image</html>")
		return FakeResp(200, "image/png", PNG)

	def download(tok, name, **extra):
		frappe.local.response = frappe._dict()
		res, e = c.guest(Q.download_payment_qr, tok, name, **extra)
		resp = frappe.local.response
		frappe.local.response = frappe._dict()
		return resp, e

	def phone():
		return "0916" + frappe.generate_hash(length=6).translate(str.maketrans("abcdef", "123456"))[:6]

	frappe.set_user("Administrator")
	requests.get = fake_get
	try:
		A = c.shop("A", flags={"CF": 0})
		c.mkuser("CA", ["POS CASHIER"], ["A"])
		_sh, e = c.open_shift("CA", "A")
		if e:
			raise e
		c.clear_rate_limits()
		item = [{"item_code": A["item"], "qty": 1, "options": []}]
		tok = c.guest_login("A", phone(), "ZZTEST CHAOS DL Khach 1")
		o, e = c.guest(Q.create_order, tok, frappe.as_json(item), "Take Away")
		q, e = c.guest(Q.create_payment_qr, tok, o["invoice_name"])
		va = frappe.db.get_value("Branch", A["branch"], ["sepay_va_account", "sepay_bank_code"], as_dict=True)
		c.ok("D1 create_payment_qr trả số phút hạn của cấu hình, KHÔNG trả số tài khoản (VA)", e is None
			and q["pay_window_minutes"] == QR_PAY_WINDOW_MINUTES and "account" not in q and "bank_code" not in q, f"{q} {err_text(e)}")

		resp, e = download(tok, o["invoice_name"])
		url = calls[-1] if calls else ""
		p = urlparse(url)
		qs = parse_qs(p.query)
		c.ok("D2 tải ảnh đơn của mình: file tải xuống, tên = mã đơn, nội dung ảnh", e is None and resp.get("type") == "download"
			and resp.get("filename") == f"{o['invoice_name']}.png" and resp.get("filecontent") == PNG, f"{dict(resp) if resp else ''} {err_text(e)}")
		c.ok("D2 URL do server ghép: https, đúng máy chủ VietQR, số tiền / mã thanh toán / tài khoản của đơn", p.scheme == "https"
			and p.netloc == Q._qr_image_host() and qs.get("amount") == [str(int(flt(q["amount"])))] and qs.get("des") == [q["payment_code"]]
			and qs.get("acc") == [va.sepay_va_account], url)

		n_calls = len(calls)
		tok2 = c.guest_login("A", phone(), "ZZTEST CHAOS DL Khach 2")
		_r, e1 = download(tok2, o["invoice_name"])
		_r, e2 = download(tok, "ACC-PSINV-ZZTEST-KHONG-CO")
		c.ok("D3 đơn của phiên khác / không tồn tại -> 'Không tìm thấy đơn', không gọi máy chủ ảnh", isinstance(e1, frappe.DoesNotExistError)
			and isinstance(e2, frappe.DoesNotExistError) and len(calls) == n_calls, f"{err_text(e1)} | {err_text(e2)}")

		_r, e = download(tok, o["invoice_name"], url="https://evil.example.com/x.png")
		c.ok("D4 gửi kèm tham số url -> bị từ chối, không tải hộ", e is not None and len(calls) == n_calls, err_text(e))
		r, e = c.call_api("Guest", "mypos.mypos.api.customer_order_api.download_payment_qr",
			{"session_token": tok, "invoice_name": o["invoice_name"], "url": "http://127.0.0.1:22/"})
		# Frappe bỏ tham số lạ khi gọi qua HTTP -> tải bình thường, nhưng URL gọi đi vẫn do server ghép (không theo url của client).
		c.ok("D4 gọi qua HTTP kèm url -> tham số bị bỏ qua, chỉ gọi máy chủ VietQR của đơn", all("127.0.0.1" not in u and "evil" not in u
			for u in calls) and urlparse(calls[-1]).netloc == Q._qr_image_host(), f"{err_text(e)} {calls[-1:]}")

		c.clear_rate_limits()
		mode["kind"] = "neterr"
		_r, e = download(tok, o["invoice_name"])
		c.ok("D5 lỗi mạng tới máy chủ ảnh -> thông báo tiếng Việt", e is not None and "Không tải được ảnh mã QR" in str(e), err_text(e))
		mode["kind"] = "html"
		_r, e = download(tok, o["invoice_name"])
		c.ok("D5 máy chủ trả về không phải ảnh -> từ chối, thông báo tiếng Việt", e is not None and "Không tải được ảnh mã QR" in str(e), err_text(e))
		mode["kind"] = "ok"

		frappe.db.set_value("POS Invoice", o["invoice_name"], "creation", add_to_date(now_datetime(), minutes=-(QR_PAY_WINDOW_MINUTES + 2)),
			update_modified=False)
		frappe.db.commit()
		_r, e = download(tok, o["invoice_name"])
		c.ok("D6 đơn hết hạn thanh toán -> từ chối", e is not None and "hết hạn" in str(e), err_text(e))
		o2, e = c.guest(Q.create_order, tok, frappe.as_json(item), "Take Away")
		q2, e = c.guest(Q.create_payment_qr, tok, o2["invoice_name"])
		c.webhook({"content": q2["payment_code"], "transferAmount": flt(q2["amount"]) - 1000, "id": "ZZTEST-DL-CHK", "transferType": "in"},
			secret=A["secret"])
		_r, e = download(tok, o2["invoice_name"])
		c.ok("D6 đơn đang kiểm tra thanh toán (Cần xử lý) -> từ chối, nhắc không chuyển thêm", e is not None and "KHÔNG chuyển thêm" in str(e), err_text(e))
		o3, e = c.guest(Q.create_order, tok, frappe.as_json(item), "Take Away")
		q3, e = c.guest(Q.create_payment_qr, tok, o3["invoice_name"])
		c.webhook({"content": q3["payment_code"], "transferAmount": flt(q3["amount"]), "id": "ZZTEST-DL-PAID", "transferType": "in"},
			secret=A["secret"])
		_r, e = download(tok, o3["invoice_name"])
		c.ok("D6 đơn đã thanh toán -> từ chối", e is not None and frappe.db.get_value("POS Invoice", o3["invoice_name"], "docstatus") == 1,
			err_text(e))
		c.finish_kitchen(o3["invoice_name"])
		from mypos.mypos.doctype.pos_invoice_hooks import order_cancel as OC

		for n in (o["invoice_name"], o2["invoice_name"]):  # dọn như job tự hủy (đơn hết hạn / Cần xử lý)
			if frappe.db.get_value("POS Invoice", n, "docstatus") == 0:
				OC.cancel_draft(n, OC.REASON_QR_EXPIRED, OC.SOURCE_AUTO_QR)
		frappe.db.commit()
		c.integrity("order_qr_download", ["A"])
	except Exception as ex:  # noqa: BLE001
		if str(ex).startswith("SKIP"):
			print(ex)
		else:
			c.ok("Lỗi ngoài dự kiến", False, f"{type(ex).__name__}: {ex}")
			traceback.print_exc()
	finally:
		requests.get = real_get
		c.cleanup()
	return c.summary()
