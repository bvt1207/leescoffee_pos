"""Mã build cho file frontend tên cố định (pos.js, pos.css, order.js, order.css) — 2026-12-23.

nginx / Cloudflare / trình duyệt giữ cache /assets lâu, mà tên file không đổi giữa các lần build -> trang nạp
`?v=<mã build>`: build lại (nội dung đổi) -> mã đổi -> trình duyệt tải bản mới. Mã = băm nội dung file, đọc lại khi
file đổi (mtime + dung lượng), không cần khởi động lại bench.
"""

import hashlib
import os

import mypos

_cache = {}  # bundle -> (dấu file, mã)


def asset_version(bundle):
	"""bundle: "pos" | "order" (public/<bundle>/<bundle>.js + .css) -> chuỗi hex 10 ký tự; chưa build -> số phiên bản app."""
	folder = os.path.join(os.path.dirname(os.path.abspath(mypos.__file__)), "public", bundle)
	paths = [os.path.join(folder, f"{bundle}.{ext}") for ext in ("js", "css")]
	try:
		stamp = tuple((s.st_mtime_ns, s.st_size) for s in map(os.stat, paths))
		cached = _cache.get(bundle)
		if cached and cached[0] == stamp:
			return cached[1]
		digest = hashlib.sha256()
		for path in paths:
			with open(path, "rb") as f:
				digest.update(f.read())
	except OSError:
		return mypos.__version__
	version = digest.hexdigest()[:10]
	_cache[bundle] = (stamp, version)
	return version
