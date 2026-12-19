import re
import secrets

import frappe
from frappe import _
from frappe.model.document import Document

# Đường dẫn công khai của web đặt món (frontend giai đoạn 2 phục vụ route này).
ORDER_ROUTE = "/order/"
TOKEN_BYTES = 18  # token_urlsafe(18) -> 24 ký tự, ~144 bit ngẫu nhiên


# Địa chỉ công khai của mã QR (2026-12-19, docs/rules/order-qr.md §1a) — TỰ ĐỘNG theo request của người đang mở form, đúng ở mọi môi trường
# (localhost, ngrok, tên miền cloud, IP mạng nội bộ). KHÔNG dùng frappe.utils.get_url: ở developer_mode nó nối webserver_port của bench
# (vd. https://<ngrok>:8002 — khách không vào được). Ghi đè tùy chọn: khóa `mypos_public_url` trong site_config.
PUBLIC_URL_CONF = "mypos_public_url"
HOST_RE = re.compile(r"^(\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9.-]+)(:\d{1,5})?$")
KIND_PUBLIC, KIND_PRIVATE, KIND_LOOPBACK, KIND_UNKNOWN = "public", "private", "loopback", "unknown"
MSG_LOOPBACK = "Mã QR này chỉ dùng được trên máy này; hãy mở Desk bằng tên miền công khai rồi in lại."
MSG_PRIVATE = "Mã QR dùng địa chỉ mạng nội bộ ({0}): chỉ dùng được khi điện thoại của khách cùng mạng wifi với quán."
MSG_NO_REQUEST = "Không xác định được địa chỉ của trang (cần mở form mã QR trên Desk khi đã đăng nhập, hoặc đặt mypos_public_url)."


def _public_base():
	"""-> (base 'https://tên-miền[:cổng]', nguồn 'config' | 'request') | (None, None).

	- site_config `mypos_public_url` (tùy chọn) -> dùng nguyên văn (bỏ "/" cuối).
	- Không có: chỉ khi có request của người dùng ĐÃ ĐĂNG NHẬP. Giao thức = X-Forwarded-Proto (http / https) nếu có, không thì scheme
	  của request; tên miền = Host của request — kèm cổng CHỈ KHI chính trình duyệt đã dùng cổng đó (Host header có cổng).
	  Không tự nối webserver_port / http_port của bench.
	"""
	conf = (frappe.conf.get(PUBLIC_URL_CONF) or "").strip()
	if conf:
		return conf.rstrip("/"), "config"
	request = getattr(frappe.local, "request", None)
	if not request or frappe.session.user in (None, "Guest"):
		return None, None
	host = (request.headers.get("Host") or request.host or "").strip()
	if not host or not HOST_RE.match(host):
		return None, None
	proto = (request.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower()
	if proto not in ("http", "https"):
		proto = (request.scheme or "http").lower()
	return f"{proto}://{host}", "request"


def host_kind(url):
	"""Phân loại địa chỉ: loopback (localhost / 127.x / ::1) | private (192.168 / 10 / 172.16-31 / fc00::/7 / link-local) | public | unknown."""
	import ipaddress
	from urllib.parse import urlparse

	try:
		hostname = (urlparse(url).hostname or "").strip("[]").lower()
	except ValueError:
		return KIND_UNKNOWN
	if not hostname:
		return KIND_UNKNOWN
	if hostname == "localhost" or hostname.endswith(".localhost"):
		return KIND_LOOPBACK
	try:
		ip = ipaddress.ip_address(hostname)
	except ValueError:
		return KIND_PUBLIC  # tên miền
	if ip.is_loopback or ip.is_unspecified:
		return KIND_LOOPBACK
	if ip.is_private or ip.is_link_local:
		return KIND_PRIVATE
	return KIND_PUBLIC


def build_order_url(token):
	"""URL đặt món của mã QR theo địa chỉ hiện tại ("" nếu không xác định được — vd. chạy nền / console không có request)."""
	base, _source = _public_base()
	return f"{base}{ORDER_ROUTE}{token}" if base else ""


def order_url_info(token):
	"""{url, source, host_kind, warning, can_print}: loopback -> chặn in; mạng nội bộ -> cảnh báo, vẫn in được."""
	base, source = _public_base()
	if not base:
		return {"url": "", "source": "", "host_kind": KIND_UNKNOWN, "warning": _(MSG_NO_REQUEST), "can_print": False}
	url = f"{base}{ORDER_ROUTE}{token}"
	kind = host_kind(url)
	warning = ""
	if kind == KIND_LOOPBACK:
		warning = _(MSG_LOOPBACK)
	elif kind == KIND_PRIVATE:
		from urllib.parse import urlparse

		warning = _(MSG_PRIVATE).format(urlparse(url).hostname)
	elif kind == KIND_UNKNOWN:
		warning = _(MSG_NO_REQUEST)
	return {"url": url, "source": source, "host_kind": kind, "warning": warning, "can_print": kind in (KIND_PUBLIC, KIND_PRIVATE)}


class MYPOSOrderQR(Document):
	"""Mã QR đặt món dán tại quán. Mỗi chi nhánh có thể có nhiều mã; thu hồi bằng `enabled = 0`.

	Quy tắc + mô hình bảo mật: docs/rules/order-qr.md.
	"""

	def before_insert(self):
		self.token = secrets.token_urlsafe(TOKEN_BYTES)

	def validate(self):
		if not self.token:
			self.token = secrets.token_urlsafe(TOKEN_BYTES)
		elif not self.is_new() and self.has_value_changed("token"):
			frappe.throw(_("Không được sửa mã bí mật. Hãy tắt mã này và tạo mã mới."))
		# Field cũ giữ để tương thích (danh sách / báo cáo); form + nút In luôn tính lại (get_qr_image).
		url = build_order_url(self.token)
		if url:
			self.order_url = url

		if self.enabled and not frappe.db.exists(
			"POS Profile", {"branch": self.branch, "disabled": 0}
		):
			frappe.msgprint(
				_("Chi nhánh {0} chưa có POS Profile đang bật: khách quét mã sẽ chưa đặt món được.").format(
					self.branch
				),
				indicator="orange",
			)


def qr_svg(text, scale=6):
	"""SVG (chuỗi) của mã QR. Dùng thư viện pyqrcode đi kèm Frappe (dùng cho 2FA).

	Trả None nếu thư viện không có (không thêm phụ thuộc mới).
	"""
	from io import BytesIO

	try:
		import pyqrcode
	except ImportError:
		return None

	stream = BytesIO()
	pyqrcode.create(text, error="M").svg(stream, scale=scale, xmldecl=False, svgclass="mypos-qr", omithw=True)
	return stream.getvalue().decode("utf-8")


@frappe.whitelist()
def get_qr_image(name):
	"""URL + SVG mã QR để xem / in (chỉ user đã đăng nhập có quyền đọc mã). Tính lại MỖI lần gọi theo địa chỉ hiện tại.

	-> {name, branch, enabled, url, source, host_kind, warning, can_print, svg}. Có địa chỉ -> luôn có svg (xem thử, kể cả localhost).
	Địa chỉ loopback (localhost / 127.0.0.1 / ::1) hoặc không xác định được -> can_print False (chỉ khóa nút In, 2026-12-19)."""
	doc = frappe.get_doc("MYPOS Order QR", name)
	doc.check_permission("read")
	info = order_url_info(doc.token)
	return {
		"name": doc.name,
		"branch": doc.branch,
		"enabled": doc.enabled,
		**info,
		"svg": qr_svg(info["url"]) if info["url"] else None,
	}
