"""Giả lập SePay báo tiền chuyển khoản về cho MỘT đơn (chỉ dùng trên site dev / kiểm thử UAT, không chuyển tiền thật).

Đọc payment_code + số cần thu của đơn và secret HMAC của Branch từ site, ký đúng như SePay ("sha256=" + HMAC-SHA256(secret,
"{timestamp}." + body)), rồi POST vào webhook THẬT của site qua HTTP (đi đúng đường SePay gọi vào). Không in secret.

Chạy bằng python của bench, từ ~/frappe-bench/sites:
    PY=~/frappe-bench/env/bin/python
    REPO="/mnt/c/Users/ADMIN/OneDrive/Pictures/Năm 4 UIT/ERPNEXT/PROJECTPOS"
    cd ~/frappe-bench/sites
    "$PY" "$REPO/tools/uat/sepay_pay.py" --invoice 02801                 # chuyển ĐỦ số cần thu
    "$PY" "$REPO/tools/uat/sepay_pay.py" --invoice 02801 --delta -10000  # chuyển THIẾU 10.000
    "$PY" "$REPO/tools/uat/sepay_pay.py" --invoice 02801 --delta 5000    # chuyển DƯ 5.000
    "$PY" "$REPO/tools/uat/sepay_pay.py" --invoice 02801 --amount 10000  # chuyển đúng 10.000 (vd. chuyển bù)
    "$PY" "$REPO/tools/uat/sepay_pay.py" --invoice 02801 --tid UAT-1      # gửi lại cùng mã giao dịch (thử chống trùng)

--invoice: tên đầy đủ (ACC-PSINV-2026-02801) hoặc số cuối trên màn Đơn hàng (#02801 -> 02801 / 2801).
--url: địa chỉ site (mặc định http://localhost:8002). Đơn phải đã có mã thanh toán (đã bấm "QR" ở Đơn hàng / khách đã đặt ở /order).
"""
import argparse
import json
import os
import sys
import time

DEFAULT_URL = "http://localhost:8002"
WEBHOOK = "/api/method/mypos.mypos.doctype.sepay.sepay.sepay_webhook"


def _find_invoice(frappe, ref):
    ref = ref.strip().lstrip("#")
    if frappe.db.exists("POS Invoice", ref):
        return ref
    digits = "".join(ch for ch in ref if ch.isdigit())
    if not digits:
        return None
    rows = frappe.get_all("POS Invoice", filters={"name": ["like", f"%-{digits.zfill(5)}"], "is_return": 0}, pluck="name",
                          order_by="creation desc", limit=2)
    if len(rows) > 1:
        print(f"Có nhiều đơn khớp '{ref}': {rows} -> gõ tên đầy đủ")
        sys.exit(1)
    return rows[0] if rows else None


def main():
    ap = argparse.ArgumentParser(description="Giả lập SePay báo tiền về (site dev)")
    ap.add_argument("--invoice", required=True)
    ap.add_argument("--amount", type=float, help="số tiền chuyển (mặc định = số cần thu của đơn)")
    ap.add_argument("--delta", type=float, default=0, help="cộng / trừ vào số cần thu (vd. -10000 = chuyển thiếu)")
    ap.add_argument("--tid", help="mã giao dịch SePay (mặc định tự sinh, khác nhau mỗi lần)")
    ap.add_argument("--url", default=os.environ.get("UAT_SITE_URL", DEFAULT_URL))
    ap.add_argument("--site", default="local.com")
    a = ap.parse_args()

    import frappe
    import requests

    frappe.init(site=a.site, sites_path=".")
    frappe.connect()
    try:
        name = _find_invoice(frappe, a.invoice)
        if not name:
            print(f"Không tìm thấy POS Invoice '{a.invoice}'")
            return 1
        inv = frappe.db.get_value("POS Invoice", name, ["payment_code", "rounded_total", "grand_total", "pos_profile", "docstatus"],
                                  as_dict=True)
        if not inv.payment_code:
            print(f"Đơn {name} chưa có mã thanh toán: bấm 'QR' ở màn Đơn hàng (hoặc khách đặt ở /order) trước")
            return 1
        branch = frappe.db.get_value("POS Profile", inv.pos_profile, "branch")
        from frappe.utils.password import get_decrypted_password

        secret = get_decrypted_password("Branch", branch, "sepay_webhook_secret", raise_exception=False)
        if not secret:
            print(f"Branch '{branch}' chưa có Secret HMAC (sepay_webhook_secret) -> chi nhánh này chưa test QR được")
            return 1
        from mypos.mypos.doctype.sepay.sepay import sepay_signature

        due = float(inv.rounded_total or inv.grand_total or 0)
        amount = a.amount if a.amount is not None else due + a.delta
        tid = a.tid or f"UAT-{int(time.time() * 1000)}"
        body = json.dumps({"content": inv.payment_code, "code": inv.payment_code, "transferAmount": amount, "id": tid,
                           "referenceCode": tid, "transferType": "in", "gateway": "UAT-GIA-LAP",
                           "transactionDate": frappe.utils.now()}, ensure_ascii=False, separators=(",", ":"))
        ts = str(int(time.time()))
        sig = sepay_signature(secret, ts, body)
    finally:
        frappe.destroy()

    print(f"Đơn {name} | cần thu {due:,.0f} | gửi {amount:,.0f} | mã giao dịch {tid} -> {a.url}")
    r = requests.post(a.url.rstrip("/") + WEBHOOK, data=body.encode("utf-8"), timeout=60,
                      headers={"Content-Type": "application/json", "X-SePay-Timestamp": ts, "X-SePay-Signature": sig})
    print(f"HTTP {r.status_code}")
    try:
        print(json.dumps(r.json().get("message", r.json()), ensure_ascii=False, indent=1)[:1500])
    except ValueError:
        print(r.text[:800])
    return 0 if r.ok else 1


if __name__ == "__main__":
    sys.exit(main())
