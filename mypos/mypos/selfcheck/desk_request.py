"""Giả lập request trình duyệt (Desk) cho selfcheck chạy bằng `bench execute` (không có request thật) — 2026-12-19.

Dùng khi code cần địa chỉ của trang đang mở (vd. mypos_order_qr.build_order_url: địa chỉ QR theo Host / X-Forwarded-Proto).
"""
from contextlib import contextmanager

import frappe


@contextmanager
def desk_request(base_url="https://shop.example.com", headers=None, host=None):
	"""Đặt frappe.local.request = request GET tới base_url (Host lấy từ base_url, kèm cổng nếu có) + headers; trả lại request cũ khi xong.
	host: ghi đè Host header thô (thử giá trị lạ)."""
	from werkzeug.test import EnvironBuilder
	from werkzeug.wrappers import Request

	old = getattr(frappe.local, "request", None)
	env = EnvironBuilder(method="GET", base_url=base_url, path="/app/mypos-order-qr", headers=headers or {}).get_environ()
	if host is not None:
		env["HTTP_HOST"] = host
	frappe.local.request = Request(env)
	try:
		yield frappe.local.request
	finally:
		frappe.local.request = old
