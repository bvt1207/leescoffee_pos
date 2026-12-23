def check_order_qr_url():
	"""Địa chỉ trong mã QR đặt món tự động theo request (2026-12-19, docs/rules/order-qr.md §1a).

	    bench --site <site> execute mypos.selfcheck.order_qr_url_check.check_order_qr_url

	  U1 qua ngrok (Host = tên miền ngrok, X-Forwarded-Proto https) -> https://<ngrok>/order/<token>, KHÔNG có cổng bench, in được
	  U2 localhost / 127.0.0.1 / [::1] -> cảnh báo "chỉ dùng được trên máy này", VẪN có ảnh QR (xem thử, mã hóa đúng địa chỉ), chỉ khóa In
	  U3 IP mạng riêng (192.168 / 10 / 172.16-31) -> cảnh báo "cùng mạng wifi", vẫn in; 172.32.x là công khai
	  U4 site_config mypos_public_url -> ghi đè (bỏ "/" cuối), nguồn "config"
	  U5 cổng chỉ xuất hiện khi chính request dùng cổng; developer_mode + webserver_port của bench KHÔNG bị nối
	  U6 Guest / không có request / Host lạ / X-Forwarded-Proto lạ -> không sinh địa chỉ từ header tùy ý
	  U7 lưu mã QR có request -> field order_url (giữ để tương thích) cập nhật theo địa chỉ mới
	"""
	import traceback

	import frappe

	from mypos.mypos.doctype.mypos_order_qr import mypos_order_qr as M
	from mypos.selfcheck.chaos_common import Ctx, err_text
	from mypos.selfcheck.desk_request import desk_request

	c = Ctx("order_qr_url (địa chỉ QR tự động)")
	NGROK = "example-shop.ngrok-free.dev"  # tên miền mẫu (không dùng tên miền thật)

	def info(key, base, headers=None, host=None):
		with desk_request(base, headers, host):
			res, e = c.as_user(key, M.get_qr_image, c.shops["A"]["qr_name"])
		return res or {}, e

	conf = frappe.local.conf
	saved_override = conf.get(M.PUBLIC_URL_CONF)
	frappe.set_user("Administrator")
	try:
		conf.pop(M.PUBLIC_URL_CONF, None)
		A = c.shop("A", flags={"CF": 0})
		c.mkuser("CA", ["POS CASHIER"], ["A"])
		c.qr_for("A")
		tok = frappe.db.get_value("MYPOS Order QR", A["qr_name"], "token")
		port = frappe.conf.get("webserver_port")
		c.note("U0", f"developer_mode={frappe.conf.get('developer_mode')}, webserver_port={port}, http_port={frappe.conf.get('http_port')}")

		r, e = info("CA", f"http://{NGROK}", {"X-Forwarded-Proto": "https"})
		c.ok("U1 ngrok: https://<ngrok>/order/<token>, không cổng, in được, có SVG", e is None and r.get("url") == f"https://{NGROK}/order/{tok}"
			and r.get("can_print") and r.get("host_kind") == "public" and r.get("svg") and not r.get("warning"), f"{r.get('url')} {err_text(e)}")
		c.ok("U5 developer_mode: KHÔNG nối webserver_port của bench", f":{port}" not in (r.get("url") or "") if port else True, r.get("url"))

		for base in ("http://localhost:8002", "http://127.0.0.1:8002", "http://[::1]:8002"):
			r, e = info("CA", base)
			c.ok(f"U2 {base} -> loopback: hiện ảnh QR (đúng địa chỉ trang), khóa In, cảnh báo 'chỉ dùng được trên máy này'", e is None
				and r.get("host_kind") == "loopback" and not r.get("can_print") and bool(r.get("svg")) and r.get("url") == f"{base}/order/{tok}"
				and "chỉ dùng được trên máy này" in (r.get("warning") or ""), f"{r.get('url')} svg={bool(r.get('svg'))} {err_text(e)}")

		for base, kind in (("http://192.168.1.20:8002", "private"), ("http://10.0.0.5", "private"), ("http://172.20.1.1:8002", "private"),
				("http://172.32.0.1", "public")):
			r, e = info("CA", base)
			ok = e is None and r.get("host_kind") == kind and r.get("can_print") and bool(r.get("svg"))
			if kind == "private":
				ok = ok and "cùng mạng wifi" in (r.get("warning") or "")
			c.ok(f"U3 {base} -> {kind}" + (", cảnh báo cùng wifi, vẫn in" if kind == "private" else ", không cảnh báo"), ok, f"{r.get('url')} {r.get('warning')}")
		r, e = info("CA", "http://192.168.1.20:8002")
		c.ok("U5 cổng giữ nguyên khi chính trình duyệt dùng cổng (192.168.1.20:8002)", r.get("url") == f"http://192.168.1.20:8002/order/{tok}", r.get("url"))
		r, e = info("CA", "https://pos.example.vn:8443")
		c.ok("U5 tên miền kèm cổng 8443 do trình duyệt dùng -> giữ :8443", r.get("url") == f"https://pos.example.vn:8443/order/{tok}", r.get("url"))
		r, e = info("CA", "https://pos.example.vn")
		c.ok("U5 tên miền không cổng -> không thêm cổng", r.get("url") == f"https://pos.example.vn/order/{tok}", r.get("url"))

		conf[M.PUBLIC_URL_CONF] = "https://order.example.vn/"
		try:
			r, e = info("CA", "http://localhost:8002")
		finally:
			conf.pop(M.PUBLIC_URL_CONF, None)
		c.ok("U4 mypos_public_url ghi đè (kể cả khi mở Desk bằng localhost), bỏ '/' cuối, nguồn config", r.get("url") == f"https://order.example.vn/order/{tok}"
			and r.get("source") == "config" and r.get("can_print"), f"{r.get('url')} {r.get('source')}")

		frappe.set_user("Guest")
		try:
			with desk_request(f"https://{NGROK}"):
				guest_url = M.build_order_url(tok)
		finally:
			frappe.set_user("Administrator")
		c.ok("U6 Guest -> không sinh địa chỉ từ header", guest_url == "", guest_url)
		_r, e = c.call_api("Guest", "mypos.mypos.doctype.mypos_order_qr.mypos_order_qr.get_qr_image", {"name": A["qr_name"]})
		c.ok("U6 Guest gọi get_qr_image -> bị chặn", e is not None, err_text(e))
		old_req = getattr(frappe.local, "request", None)
		frappe.local.request = None
		try:
			no_req = M.order_url_info(tok)
		finally:
			frappe.local.request = old_req
		c.ok("U6 không có request (chạy nền / console) -> không địa chỉ, không in, có lý do", no_req["url"] == "" and not no_req["can_print"]
			and no_req["warning"], str(no_req))
		r, e = info("CA", "https://pos.example.vn", host="evil.example.com/x?y")
		c.ok("U6 Host lạ (có '/', '?') -> từ chối, không ảnh QR, không in", not r.get("url") and not r.get("can_print") and not r.get("svg"),
			f"{r.get('url')} {err_text(e)}")
		r, e = info("CA", f"http://{NGROK}", {"X-Forwarded-Proto": "javascript"})
		c.ok("U6 X-Forwarded-Proto lạ -> bỏ qua, dùng scheme của request (http)", r.get("url") == f"http://{NGROK}/order/{tok}", r.get("url"))

		with desk_request(f"http://{NGROK}", {"X-Forwarded-Proto": "https"}):
			doc = frappe.get_doc("MYPOS Order QR", A["qr_name"])
			doc.note = "ZZTEST url"
			doc.save(ignore_permissions=True)
			frappe.db.commit()
		c.ok("U7 lưu mã QR -> order_url cập nhật theo địa chỉ mới (không :8002)", frappe.db.get_value("MYPOS Order QR", A["qr_name"], "order_url")
			== f"https://{NGROK}/order/{tok}", frappe.db.get_value("MYPOS Order QR", A["qr_name"], "order_url"))

		# U8 giới hạn theo IP của /order đọc site_config (mặc định + cấu hình); U9 mã build ?v= (2026-12-23)
		from mypos.asset_version import asset_version
		from mypos.mypos.api import customer_order_api as C

		DEFAULTS = {"new_customer_ip": (3, 3600), "login_ip": (10, 600), "order_ip": (20, 600)}
		c.ok("U8 đúng 3 giới hạn đổi được qua site_config", set(C.IP_LIMIT_CONF) == set(DEFAULTS), str(C.IP_LIMIT_CONF))
		saved = {key: conf[key] for key in C.IP_LIMIT_CONF.values() if key in conf}
		ip = "zztest-" + frappe.generate_hash(length=10)

		def allowed(bucket, tries):
			"""Số lần _rate cho qua trước khi báo quá giới hạn (bộ đếm Redis thật, IP giả)."""
			frappe.cache.delete_keys(f"mypos_rl:{bucket}:{ip}")
			for i in range(tries):
				try:
					C._rate(bucket, ip)
				except frappe.RateLimitExceededError:
					frappe.clear_messages()
					return i
			return tries

		try:
			for key in C.IP_LIMIT_CONF.values():
				conf.pop(key, None)
			for bucket, (limit, seconds) in DEFAULTS.items():
				key = C.IP_LIMIT_CONF[bucket]
				got = []
				for value in (None, 0, -5, "abc"):
					conf[key] = value
					got.append(C._limit_of(bucket))
				conf.pop(key, None)
				got.append(C._limit_of(bucket))
				c.ok(f"U8 {bucket}: không cấu hình / trống / 0 / âm / chữ -> mặc định {limit} lần / {seconds} giây",
					set(got) == {(limit, seconds)}, str(got))
				n = allowed(bucket, limit + 2)
				c.ok(f"U8 {bucket}: mặc định cho qua đúng {limit} lần rồi chặn", n == limit, str(n))
				for value in (limit + 5, str(limit + 5)):
					conf[key] = value
					c.ok(f"U8 {bucket}: {key} = {value!r} -> {limit + 5} lần, khoảng thời gian giữ nguyên",
						C._limit_of(bucket) == (limit + 5, seconds), str(C._limit_of(bucket)))
				n = allowed(bucket, limit + 7)
				c.ok(f"U8 {bucket}: cấu hình {limit + 5} -> cho qua đúng {limit + 5} lần rồi chặn", n == limit + 5, str(n))
				c.ok(f"U8 {bucket}: không ảnh hưởng giới hạn khác", all(C._limit_of(b) == v for b, v in C.RATE_LIMITS.items() if b != bucket))
				conf.pop(key, None)
		finally:
			frappe.cache.delete_keys("mypos_rl:*" + ip)
			for key in C.IP_LIMIT_CONF.values():
				conf.pop(key, None)
			conf.update(saved)
		for bundle, page in (("pos", "pos.html"), ("order", "mypos_order.html")):
			v = asset_version(bundle)
			with open(frappe.get_app_path("mypos", "www", page), encoding="utf-8") as f:
				html = f.read()
			c.ok(f"U9 {page}: JS + CSS có ?v=<mã build>, mã ổn định", v and v == asset_version(bundle)
				and all(f"{bundle}.{ext}?v={{{{ asset_version }}}}" in html for ext in ("js", "css")), v)
	except Exception as ex:  # noqa: BLE001
		if str(ex).startswith("SKIP"):
			print(ex)
		else:
			c.ok("Lỗi ngoài dự kiến", False, f"{type(ex).__name__}: {ex}")
			traceback.print_exc()
	finally:
		if saved_override is not None:
			conf[M.PUBLIC_URL_CONF] = saved_override
		c.cleanup()
	return c.summary()
