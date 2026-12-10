import frappe
from frappe import _
import hashlib
import hmac
import re
import secrets
import time
from datetime import datetime
import json as _json
from contextlib import contextmanager
from frappe.utils import cint, flt

# Xác thực webhook SePay bằng HMAC-SHA256 (2026-11-28, docs/rules/sepay.md §1). SePay gửi:
#   X-SePay-Timestamp: <unix giây lúc ký>
#   X-SePay-Signature: sha256=<hex HMAC-SHA256(secret, "{timestamp}." + raw_body)>
# Secret: Branch.sepay_webhook_secret (Password) của chi nhánh của đơn.
SIGNATURE_HEADER = "X-SePay-Signature"
TIMESTAMP_HEADER = "X-SePay-Timestamp"
SIGNATURE_TOLERANCE_SECONDS = 300
# Chống phát lại: chữ ký đã xử lý thành công được nhớ trong Redis (đặt sau commit; rollback -> không nhớ, SePay gửi lại được).
REPLAY_CACHE_PREFIX = "mypos_sepay_sig:"
REPLAY_TTL_SECONDS = 2 * SIGNATURE_TOLERANCE_SECONDS

# Import helper functions from branch_config module
from ..branch_config.branch_config import (
    get_va_bank_config,
    get_sepay_qr_url,
)
from ..pos_invoice_hooks.pos_invoice_hooks import PAYMENT_CANCELLED, PAYMENT_PAID, PAYMENT_WAITING

# 2026-12-07: KHÔNG còn @frappe.whitelist — trước đây mọi user đăng nhập gọi thẳng được (không kiểm role / chi nhánh).
# Chỉ gọi nội bộ: pos_api.generate_qr (đã kiểm role + chi nhánh), customer_order_api.create_payment_qr (token phiên khách).
def generate_qr_for_invoice(invoice_name):
    """Generate VietQR dynamic code for a POS Invoice.

    This method creates a unique payment_code and VietQR URL for the invoice.
    The invoice status remains Draft until payment is confirmed via webhook.

    Args:
        invoice_name (str): Name of the POS Invoice document.

    Returns:
        dict: Dictionary containing invoice details and payment info:
            - invoice_name: The invoice document name
            - payment_code: Unique payment reference code
            - qr_url: VietQR image URL for display
            - amount: Invoice grand total amount
            - payment_status: "Đang chờ" (chờ chuyển khoản)

    Logic:
        1. Validates invoice exists and doesn't already have a payment_code
        2. Retrieves VA account and bank code from Branch (fallback to Settings)
        3. Generates unique payment_code using invoice name + timestamp + hash
        4. Builds VietQR URL using the VietQR API format
        5. Saves payment_code and status to the invoice
        6. Returns all information for frontend display
    """
    try:
        invoice = frappe.get_doc("POS Invoice", invoice_name)

        # Check if invoice already has a payment_code (idempotent)
        if invoice.payment_code:
            return {
                "invoice_name": invoice_name,
                "payment_code": invoice.payment_code,
                "qr_url": _get_existing_qr_url(invoice.payment_code, invoice),
                "amount": invoice.rounded_total or invoice.grand_total,
                "payment_status": invoice.payment_status or PAYMENT_WAITING,
                "idempotent": True,
            }

        # Get VA and bank config for this invoice's branch
        va_config = get_va_bank_config(invoice_name)
        va_account = va_config.get("va_account", "")
        bank_code = va_config.get("bank_code", "")

        # Generate unique payment code
        # Format: POS-{invoice_name}-{YYYYMMDD}-{hash}
        timestamp = datetime.now().strftime("%Y%m%d")
        unique_hash = secrets.token_hex(3).upper()
        payment_code = f"POS-{invoice_name}-{timestamp}-{unique_hash}"

        # Build VietQR URL
        qr_url = get_sepay_qr_url(va_account, bank_code, invoice.rounded_total or invoice.grand_total, payment_code)

        # 2026-11-28: dòng thanh toán = mode chuyển khoản (Bank) của POS Profile của đơn (không giữ mode lúc tạo đơn,
        # không lấy mode ngoài profile; profile thiếu mode Bank -> lỗi rõ).
        _set_bank_mode(invoice)

        # Update invoice with payment info (status still Draft)
        invoice.payment_code = payment_code
        invoice.payment_status = PAYMENT_WAITING  # 2026-11-25: trước ghi "Chưa thanh toán" (lệch với Orders / Desk)
        # transaction_ref cleared for new payment
        if invoice.transaction_ref:
            invoice.transaction_ref = ""
        # Clear payment log for new payment
        invoice.sepay_payment_log = ""

        # Invoice đã tồn tại → chỉ save, không insert lại. Cờ: đường ghi hợp lệ của sepay_payment_log (guard_payment_log).
        invoice.flags.mypos_payment_log = True
        invoice.save(ignore_permissions=True)

        return {
            "invoice_name": invoice_name,
            "payment_code": payment_code,
            "qr_url": qr_url,
            "amount": invoice.rounded_total or invoice.grand_total,
            "payment_status": PAYMENT_WAITING,
            "idempotent": False,
        }

    except Exception as e:
        frappe.log_error(
            title="SePay Generate QR Error",
            message=f"{str(e)}\n{frappe.get_traceback()}",
        )
        frappe.throw(_("Lỗi khi tạo mã QR thanh toán: {0}").format(str(e)))


def _set_bank_mode(invoice):
    """Đặt dòng thanh toán của đơn = mode Bank đầu tiên trong bảng Payments của POS Profile (thứ tự dòng, white-label)."""
    from ...api.pos_api import set_invoice_payment_mode

    if not invoice.pos_profile:
        frappe.throw(_("Đơn {0} không có POS Profile.").format(invoice.name))
    return set_invoice_payment_mode(invoice, frappe.get_doc("POS Profile", invoice.pos_profile), "Bank")


def _get_existing_qr_url(payment_code, invoice):
    """Get existing QR URL for an invoice that already has a payment_code.

    Args:
        payment_code (str): Payment code of the invoice
        invoice (doc): POS Invoice document

    Returns:
        str: VietQR URL
    """
    # Get VA and bank config for this invoice's branch
    va_config = get_va_bank_config(invoice.name)
    va_account = va_config.get("va_account", "")
    bank_code = va_config.get("bank_code", "")

    return get_sepay_qr_url(va_account, bank_code, invoice.rounded_total or invoice.grand_total, payment_code)


@frappe.whitelist(allow_guest=True)
def sepay_webhook():
    """Receive SePay webhook and update POS Invoice payment."""

    try:
        # 0. Có đủ header chữ ký + timestamp còn hạn + chưa xử lý (chống phát lại) — TRƯỚC khi đọc DB.
        signed = _check_signature_headers()
        # 0b. (2026-12-10, M4) Chữ ký phải khớp secret của MỘT Branch TRƯỚC khi tra đơn: request giả -> 403 chung, 1 Error Log,
        #     không lộ mã đơn có tồn tại hay không.
        auth_branch = _authenticate_branch(signed)

        # 1. Đọc JSON theo format SePay
        payload = frappe.request.get_json(silent=True) or {}

        if not payload or not isinstance(payload, dict):
            frappe.throw(_("Không có dữ liệu JSON từ SePay"))

        code_field = str(payload.get("code") or "").strip()
        content = str(payload.get("content") or "").strip() or code_field

        amount = flt(payload.get("transferAmount") or 0)

        transaction_id = str(
            payload.get("id") or payload.get("referenceCode") or ""
        ).strip()

        transfer_type = str(
            payload.get("transferType") or ""
        ).strip().lower()

        if not content:
            frappe.throw(_("SePay không gửi mã nội dung chuyển khoản"))

        if amount <= 0:
            frappe.throw(_("Số tiền chuyển khoản không hợp lệ"))

        # Chỉ nhận giao dịch chuyển tiền vào
        if transfer_type and transfer_type != "in":
            return {
                "success": False,
                "message": "Không phải giao dịch chuyển tiền vào",
            }

        # 2-3. Tìm đơn (2026-12-10, M5): field `code` trước; không có / không khớp -> tìm mã POS-... trong `content` (kể cả khi ngân hàng
        #      thêm chữ hoặc bỏ dấu "-"). Chỉ trong chi nhánh đã xác thực. Nhiều mã khác nhau -> không tự khớp, gắn cờ cho quản lý.
        matches = _match_invoices(code_field, content, auth_branch)

        if not matches:
            frappe.log_error(
                title="SePay POS Invoice Not Found",
                message=f"branch={auth_branch}\ncode={code_field[:120]}\ncontent={content[:300]}",
            )
            frappe.throw(
                _("Không tìm thấy POS Invoice có payment_code khớp với nội dung SePay")
            )

        if len(matches) > 1:
            return _record_ambiguous(matches, payload, transaction_id, amount)

        invoice = frappe.get_doc(
            "POS Invoice", matches[0]
        )

        # 3b. Đơn phải thuộc đúng Branch đã xác thực (secret của Branch của đơn). Ghi nhớ chữ ký (chống phát lại) sau commit.
        _verify_sepay_signature(invoice, signed)

        # 3a. Đơn đã hủy (docstatus 2: hủy tay / job hết hạn) mà tiền vẫn về -> đánh dấu trên chính đơn,
        #     báo quản lý; không thanh toán lại đơn. Idempotent theo transaction_id (custom_late_payment_ref).
        if invoice.docstatus == 2:
            return _record_late_payment(invoice, payload, transaction_id, amount)

        # 3b'. Đơn đã submit: KHÔNG BAO GIỜ xác nhận lại.
        #      already_processed CHỈ khi: docstatus = 1 VÀ payment_status = "Đã thanh toán"
        #      VÀ transaction_ref = transaction_id của webhook (SePay gửi lại đúng giao dịch).
        if invoice.docstatus == 1:
            if (
                invoice.payment_status == PAYMENT_PAID
                and transaction_id
                and (invoice.transaction_ref or "") == transaction_id
            ):
                return {
                    "success": True,
                    "message": "Giao dịch đã được xử lý trước đó",
                    "invoice_name": invoice.name,
                    "already_processed": True,
                }
            # Đơn đã submit nhưng giao dịch khác (khách chuyển 2 lần, hoặc đơn đã thu tiền mặt) -> "Thanh toán trùng" (2026-12-10, Q6b):
            # ghi lên đơn + Comment + báo quản lý (trước: chỉ Error Log). Không xác nhận lại, không trả dữ liệu đơn.
            res = _record_review_payment(invoice, payload, transaction_id, amount,
                flt(invoice.rounded_total or invoice.grand_total), REVIEW_DUPLICATE)
            res["message"] = "Mã thanh toán đã được sử dụng; giao dịch được ghi nhận để đối soát."
            return res

        # 3c. Đơn Draft: LUÔN đi tiếp (khớp số tiền, ghi thanh toán, submit). Không có nhánh
        #     already_processed nào cho Draft. transaction_id đã có trên đơn khác chỉ ghi cảnh báo
        #     (id do SePay cấp; trùng thường do test thủ công dùng lại id) — không chặn thanh toán.
        if transaction_id and frappe.db.exists(
            "POS Invoice",
            {"transaction_ref": transaction_id, "docstatus": 1, "name": ["!=", invoice.name]},
        ):
            frappe.log_error(
                title="SePay: transaction_id đã có trên đơn khác",
                message=f"invoice={invoice.name}\ntransaction_id={transaction_id}\ncontent={content}",
            )

        if invoice.payment_status == PAYMENT_CANCELLED:
            frappe.throw(_("Giao dịch thuộc POS Invoice đã bị hủy"))

        if invoice.docstatus != 0:
            frappe.throw(_("POS Invoice không còn ở trạng thái Draft"))

        # 5. Kiểm tra số tiền
        expected_amount = flt(
            invoice.rounded_total or invoice.grand_total
        )

        # 5a. Ca của người tạo đơn đã đóng (2026-12-10, docs/rules/sepay.md §3d): KHÔNG submit (ERPNext gom đơn theo owner ->
        #     đơn sẽ mồ côi nếu submit trong ca người khác, hoặc lỗi khi không có ca mở). Giữ Draft, ghi "Tiền về sau đóng ca",
        #     báo quản lý xử lý tay. Không đổi owner.
        # 5-. Đơn đang chờ quản lý xử lý (đã có tiền về trước đó): mọi giao dịch mới cũng chỉ ghi nhận, cộng dồn (không tự xác nhận).
        pending = payment_review_of(invoice.get("sepay_payment_log"), invoice.docstatus, invoice.name)
        if pending and pending["pending"]:
            res = _record_review_payment(invoice, payload, transaction_id, amount, expected_amount, pending["kind"])
            # Khách chuyển BÙ qua SePay (đúng mã đơn) làm tổng đã nhận ĐỦ (không dư) -> tự xác nhận (quyết định chủ dự án 2026-12-10).
            # Chỉ với lệch số tiền, người tạo đơn còn ca mở, đơn QR chưa quá hạn. Dư / trường hợp khác: vẫn chờ nhân viên.
            if pending["kind"] == REVIEW_AMOUNT and _owner_shift_open(invoice) and not _qr_expired(invoice):
                after = payment_review_of(frappe.db.get_value("POS Invoice", invoice.name, "sepay_payment_log"), 0, invoice.name)
                if after and after["pending"] and abs(flt(after["diff"])) <= 0.01:
                    with _as_system_user():
                        confirm_payment(invoice.name, "SePay", "SePay (tự động)", "Khách chuyển bù đủ qua SePay (tự động xác nhận)")
                    res = {"success": True, "message": "Đã nhận đủ tiền (chuyển bù); đơn được xác nhận.", "invoice_name": invoice.name}
            return res

        if not _owner_shift_open(invoice):
            return _record_review_payment(invoice, payload, transaction_id, amount, expected_amount, REVIEW_CLOSED_SHIFT)

        # 5a'. Đơn QR khách tự đặt đã quá hạn thanh toán (QR_PAY_WINDOW_MINUTES, khách đã thấy "Hết hạn") nhưng job chưa hủy
        #      (2026-12-10, Q6a): không tự xác nhận, gắn "Tiền về sau hết hạn" cho quản lý.
        if _qr_expired(invoice):
            return _record_review_payment(invoice, payload, transaction_id, amount, expected_amount, REVIEW_EXPIRED)

        # 5b. Số tiền lệch (thiếu / dư, 2026-12-10): chỉ tự xác nhận khi khớp đúng. Lệch -> giữ Draft, ghi số tiền thực nhận
        #     lên đơn (màn Đơn hàng hiện), báo quản lý. Trước đây chỉ ném lỗi + Error Log (SePay gửi lại, đơn không có dấu vết).
        if abs(amount - expected_amount) > 0.01:
            frappe.log_error(
                title="SePay POS Amount Mismatch",
                message=(
                    f"Invoice={invoice.name}\n"
                    f"Expected={expected_amount}\n"
                    f"Received={amount}"
                ),
            )
            return _record_review_payment(invoice, payload, transaction_id, amount, expected_amount, REVIEW_AMOUNT)

        # 6. Mode of Payment = mode chuyển khoản (Bank) của POS Profile của đơn (2026-11-28; trước đây giữ mode gán lúc
        #    tạo đơn — có thể là mode ngoài profile). Profile thiếu mode Bank -> lỗi rõ (ghi Error Log bên dưới).
        mode_of_payment = _set_bank_mode(invoice)["name"]
        invoice.payments[0].amount = expected_amount

        # 7. Cập nhật thông tin giao dịch SePay. payment_status = "Đã thanh toán" do hook before_submit ghi
        #    (pos_invoice_hooks.py, 2026-11-25) — một nơi cho mọi đường thanh toán.
        invoice.transaction_ref = transaction_id

        log_entry = {
            "content": content,
            "transaction_id": transaction_id,
            "referenceCode": payload.get("referenceCode"),
            "transferAmount": amount,
            "gateway": payload.get("gateway"),
            "transactionDate": payload.get("transactionDate"),
            "received_at": frappe.utils.now_datetime().strftime(
                "%Y-%m-%d %H:%M:%S"
            ),
        }

        existing_log = []

        if invoice.sepay_payment_log:
            try:
                existing_log = _json.loads(
                    invoice.sepay_payment_log
                )
                if not isinstance(existing_log, list):
                    existing_log = [existing_log]
            except (ValueError, TypeError):
                existing_log = []

        existing_log.append(log_entry)

        invoice.sepay_payment_log = _json.dumps(
            existing_log[-50:],
            ensure_ascii=False,
        )

        # 7b. Thiếu tồn khi submit (Q4, 2026-11-29): tiền đã về nhưng ERPNext sẽ từ chối submit vì tồn bị trừ ngoài POS
        #     sau khi đơn giữ chỗ. Không submit, giữ đơn Draft, ghi nhận để quản lý xử lý; trả success để SePay không gửi lại.
        # 7a. Giá các dòng phải khớp bảng giá hiện tại của POS Profile (2026-12-10, Q9): lệch -> không tự xác nhận.
        from ...api.pos_api import price_mismatch

        with _as_system_user():  # dựng lại đơn trong bộ nhớ cần quyền Account (webhook chạy dưới Guest)
            mismatch = price_mismatch(invoice)
        if mismatch:
            return _record_review_payment(invoice, payload, transaction_id, amount, expected_amount, REVIEW_PRICE)

        from ..pos_invoice_hooks.stock_availability import submit_shortfall

        missing = submit_shortfall(invoice)
        if missing:
            return _record_stock_blocked_payment(invoice, payload, transaction_id, amount, missing)

        # 8. Lưu và submit POS Invoice.
        # Webhook là allow_guest (user Guest). save/submit của ERPNext gọi
        # get_party_account -> account_perm_check, không bị ignore_permissions bỏ qua.
        # Vì vậy CHỈ bước này (đã qua xác thực chữ ký HMAC, khớp đơn, khớp số tiền) chạy dưới
        # user hệ thống; hook on_submit (kitchen status, buzzer, Loyalty Point Entry,
        # đổi điểm) chạy trong cùng phạm vi. Không cấp quyền Account cho Guest/role nào.
        invoice.flags.mypos_payment_log = True  # ghi sepay_payment_log qua đường hợp lệ (guard_payment_log)
        with _as_system_user():
            invoice.save(ignore_permissions=True)
            invoice.submit()
        invoice.reload()

        return {
            "success": True,
            "message": "Xác nhận thanh toán SePay thành công",
            "invoice_name": invoice.name,
            "payment_code": invoice.payment_code,
            "transaction_id": transaction_id,
            "amount": amount,
            "mode_of_payment": mode_of_payment,
            "invoice_status": invoice.status,
            "docstatus": invoice.docstatus,
            "payment_status": invoice.payment_status,
        }

    except frappe.PermissionError:
        # Sai / thiếu chữ ký, hết hạn, phát lại: trả 403 nguyên trạng, không bọc thành lỗi chung.
        raise

    except Exception as e:
        frappe.log_error(
            title="SePay POS Webhook Error",
            message=f"{str(e)[:500]}\n{frappe.get_traceback()[-4000:]}",
        )
        frappe.throw(
            _("Lỗi xử lý webhook SePay: {0}").format(str(e))
        )


def _record_late_payment(invoice, payload, transaction_id, amount):
    """Tiền về cho đơn ĐÃ HỦY (docstatus 2). Gọi SAU _verify_sepay_signature.

    Ghi trên chính đơn: custom_late_payment = 1, nối transaction_id vào custom_late_payment_ref, nối giao dịch vào
    sepay_payment_log (giữ dữ liệu giao dịch); Comment + Error Log; Notification Log cho quản lý của POS Profile
    (không có ai -> mọi POS MANAGER). Không thanh toán lại / không mở lại đơn.
    Idempotent: transaction_id đã có trong custom_late_payment_ref -> trả cùng phản hồi, không ghi thêm.
    Không có transaction_id -> không chống trùng được, mỗi lần gọi đều ghi.
    """
    from ..pos_invoice_hooks.kitchen_status import notify_profile_managers

    message = "Đơn {0} đã hủy trước khi nhận tiền; giao dịch được ghi nhận để đối soát.".format(invoice.name)
    response = {"success": True, "needs_review": True, "message": message}

    # Khóa dòng: SePay gửi lại song song không ghi trùng.
    row = frappe.db.sql(
        "SELECT `custom_late_payment_ref`, `sepay_payment_log` FROM `tabPOS Invoice` WHERE `name` = %s FOR UPDATE",
        (invoice.name,),
        as_dict=True,
    )[0]
    refs = [r for r in (row.custom_late_payment_ref or "").split(",") if r.strip()]
    if transaction_id and transaction_id in refs:
        return response

    received_at = frappe.utils.now_datetime().strftime("%Y-%m-%d %H:%M:%S")
    entry = {
        "late_payment": True,
        "content": payload.get("content") or payload.get("code"),
        "transaction_id": transaction_id,
        "referenceCode": payload.get("referenceCode"),
        "transferAmount": amount,
        "gateway": payload.get("gateway"),
        "transactionDate": payload.get("transactionDate"),
        "received_at": received_at,
    }
    try:
        log = _json.loads(row.sepay_payment_log or "[]")
        if not isinstance(log, list):
            log = [log]
    except (ValueError, TypeError):
        log = []
    log.append(entry)

    if transaction_id:
        refs.append(transaction_id)
    frappe.db.set_value(
        "POS Invoice",
        invoice.name,
        {
            "custom_late_payment": 1,
            "custom_late_payment_ref": ",".join(refs)[:140],
            "sepay_payment_log": _json.dumps(log[-50:], ensure_ascii=False),
        },
        update_modified=True,
    )
    amount_text = frappe.format_value(flt(amount), {"fieldtype": "Currency"})
    frappe.get_doc(
        {
            "doctype": "Comment",
            "comment_type": "Info",
            "reference_doctype": "POS Invoice",
            "reference_name": invoice.name,
            "content": _("Tiền về sau khi hủy: mã giao dịch {0}, số tiền {1}, giờ giao dịch {2}, nhận lúc {3}. Cần đối soát / hoàn tiền.").format(
                transaction_id or "(không có)", amount_text, payload.get("transactionDate") or "", received_at
            ),
        }
    ).insert(ignore_permissions=True)
    frappe.log_error(
        title="SePay: tiền về sau khi đơn đã hủy",
        message=f"invoice={invoice.name}\ntransaction={transaction_id}\namount={amount}\npayload={_json.dumps(payload, ensure_ascii=False, default=str)[:4000]}",
    )
    notify_profile_managers(
        invoice.pos_profile,
        _("Tiền chuyển khoản {0} đến sau khi đơn {1} đã hủy — cần đối soát.").format(amount_text, invoice.name),
        "POS Invoice",
        invoice.name,
        fallback_all=True,
    )
    return response


# --- Tiền về cần quản lý xử lý (2026-12-10, docs/rules/sepay.md §3d) ----------------------------------------------
# Ghi trong sepay_payment_log (JSON có sẵn, không cần Custom Field mới): mỗi giao dịch một mục có khóa "review".
REVIEW_CLOSED_SHIFT = "closed_shift"
REVIEW_AMOUNT = "amount_mismatch"
REVIEW_EXPIRED = "qr_expired"  # đơn QR khách tự đặt đã quá hạn thanh toán (Q6a)
REVIEW_DUPLICATE = "duplicate"  # đơn đã thanh toán (tiền mặt / CK khác) mà tiền CK lại về (Q6b)
REVIEW_PRICE = "price_mismatch"  # giá dòng lệch bảng giá hiện tại (Q9)
REVIEW_AMBIGUOUS = "ambiguous"  # nội dung chuyển khoản chứa nhiều mã đơn (M5)
# Kind chặn tiền mặt / hủy nháp cho tới khi quản lý xử lý (đơn Draft). Đơn đã thanh toán (trùng) chỉ cần ghi hoàn.
REVIEW_LABELS = {
    REVIEW_CLOSED_SHIFT: "Tiền về sau đóng ca",
    REVIEW_EXPIRED: "Tiền về sau hết hạn",
    REVIEW_DUPLICATE: "Thanh toán trùng",
    REVIEW_PRICE: "Giá đơn lệch bảng giá",
    REVIEW_AMBIGUOUS: "Nội dung chuyển khoản có nhiều mã",
}
REVIEW_LOG_TITLES = {
    # Giữ tiêu đề cũ cho thanh toán trùng (selfcheck order_qr_selftest 8g2 đếm tiêu đề này).
    REVIEW_DUPLICATE: "SePay: giao dịch cho đơn đã submit, cần đối soát",
}
RESOLVE_CONFIRM = "confirm"
RESOLVE_REFUND = "refund"
RESOLVE_COLLECT = "collect"

# Ghi nhận thu bù / hoàn tiền làm TAY ngoài hệ thống (2026-12-10, docs/rules/sepay.md §3f). Bản ghi trong sepay_payment_log, cấu trúc cố định:
# {"adj": ADJ_SCHEMA, "type": collect|refund, "method": cash|bank, "mode_of_payment", "amount" (> 0), "reason", "note", "by", "by_name",
#  "at", "pos_profile", "pos_opening_entry" (ca đang mở lúc ghi; hoàn tiền mặt trừ vào két của ca này)}.
ADJ_SCHEMA = 1
ADJ_COLLECT = "collect"
ADJ_REFUND = "refund"
METHOD_CASH = "cash"
METHOD_BANK = "bank"
ADJ_METHODS = (METHOD_CASH, METHOD_BANK)
ADJ_MARKER = '"adj": '
METHOD_LABELS = {METHOD_CASH: "Tiền mặt", METHOD_BANK: "Chuyển khoản"}
# Chuỗi có trong JSON (json.dumps mặc định) -> lọc SQL nhanh (job tự hủy bỏ qua đơn có mục này). Khai ở order_cancel (một nơi).
from ..pos_invoice_hooks.order_cancel import REVIEW_LOG_MARKER  # noqa: E402


def _owner_shift_open(invoice):
    """Người tạo đơn (owner) còn ca Open trên POS Profile của đơn -> submit được và đóng ca của họ sẽ gom đơn."""
    return bool(
        frappe.db.exists(
            "POS Opening Entry",
            {"pos_profile": invoice.pos_profile, "user": invoice.owner, "status": "Open", "docstatus": 1},
        )
    )


def review_label(kind, diff=0):
    if kind in REVIEW_LABELS:
        return _(REVIEW_LABELS[kind])
    if abs(flt(diff)) <= 0.01:
        return _("Đủ tiền (chuyển nhiều lần)")  # chuyển thiếu rồi chuyển bù: vẫn không tự xác nhận, quản lý xử lý
    return _("Chuyển thiếu") if flt(diff) < 0 else _("Chuyển dư")


def _parse_log(log_text, invoice_name=None):
    """Đọc sepay_payment_log AN TOÀN: JSON lỗi -> [] + Error Log cảnh báo (không làm hỏng màn hình / báo cáo)."""
    if not log_text:
        return []
    try:
        log = _json.loads(log_text)
    except (ValueError, TypeError):
        frappe.log_error(title="MYPOS: nhật ký thanh toán (sepay_payment_log) lỗi JSON", message=f"invoice={invoice_name}\n{str(log_text)[:500]}")
        return []
    return [e for e in (log if isinstance(log, list) else [log]) if isinstance(e, dict)]


def _valid_adj(entry, invoice_name=None):
    """Bản ghi thu bù / hoàn hợp lệ -> dict chuẩn hóa; sai cấu trúc -> None + Error Log (bỏ qua bản ghi, không lỗi)."""
    import math

    try:
        amount = float(entry.get("amount"))
        ok = (int(entry.get("adj")) == ADJ_SCHEMA and entry.get("type") in (ADJ_COLLECT, ADJ_REFUND)
            and entry.get("method") in ADJ_METHODS and math.isfinite(amount) and amount > 0 and entry.get("at"))
    except (TypeError, ValueError):
        ok = False
    if not ok:
        frappe.log_error(title="MYPOS: bỏ qua bản ghi thu bù / hoàn sai cấu trúc", message=f"invoice={invoice_name}\n{str(entry)[:500]}")
        return None
    return frappe._dict({k: entry.get(k) for k in ("type", "method", "mode_of_payment", "reason", "note", "by", "by_name", "at",
        "pos_profile", "pos_opening_entry")}, amount=amount)


def adjustments_of(log_text, invoice_name=None):
    """Các bản ghi thu bù / hoàn hợp lệ của đơn (theo thứ tự ghi)."""
    if not log_text or ADJ_MARKER not in log_text:
        return []
    return [a for a in (_valid_adj(e, invoice_name) for e in _parse_log(log_text, invoice_name) if "adj" in e) if a]


def payment_review_of(log_text, docstatus=0, invoice_name=None):
    """Tiền chuyển khoản cần xử lý / thu bù / hoàn của đơn -> dict | None (None = đơn chưa từng có tiền về cần xử lý).

    {kind, label, status, pending, expected, sepay_received, collected_cash, collected_bank, received, diff, count, transaction_id, at,
     excess, refunded, refunded_cash, refunded_bank, refund_due, adjustments, resolution}
    - "Đợt" hiện tại = các mục SAU lần xử lý (resolution) gần nhất. pending = đơn NHÁP còn tiền về chưa xử lý.
    - received = tiền SePay của đợt + thu bù (tiền mặt / chuyển khoản ngoài SePay) của đợt; diff = received - expected.
    - excess (dư phải hoàn) = Σ phần dư lúc xác nhận + Σ tiền "Thanh toán trùng" + Σ tiền của lần "Hoàn tiền + hủy";
      refund_due = excess - Σ đã hoàn (>= 0). status: pending | refund_due ("Chờ hoàn") | done."""
    if not log_text or REVIEW_LOG_MARKER not in log_text:
        return None
    log = _parse_log(log_text, invoice_name)
    if not any(e.get("review") for e in log):
        return None
    last_res_idx, resolution = -1, None
    for i, e in enumerate(log):
        if e.get("resolution"):
            last_res_idx, resolution = i, e
    current = log[last_res_idx + 1:]
    entries = [e for e in current if e.get("review")]
    shown = entries or [e for e in log if e.get("review")]
    last = shown[-1]
    sepay_received = flt(sum(flt(e.get("transferAmount")) for e in shown))
    cur_adj = [a for a in (_valid_adj(e, invoice_name) for e in current if "adj" in e) if a]
    collected_cash = flt(sum(a.amount for a in cur_adj if a.type == ADJ_COLLECT and a.method == METHOD_CASH))
    collected_bank = flt(sum(a.amount for a in cur_adj if a.type == ADJ_COLLECT and a.method == METHOD_BANK))
    received = sepay_received + collected_cash + collected_bank
    expected = flt(last.get("expected"))
    kinds = [e.get("review") for e in shown]
    kind = next((k for k in (REVIEW_CLOSED_SHIFT, REVIEW_EXPIRED, REVIEW_DUPLICATE, REVIEW_PRICE, REVIEW_AMBIGUOUS) if k in kinds),
        REVIEW_AMOUNT)
    diff = received - expected
    all_adj = adjustments_of(log_text, invoice_name)
    refunds = [a for a in all_adj if a.type == ADJ_REFUND]
    excess = flt(sum(flt(e.get("excess")) for e in log if e.get("resolution"))) + flt(
        sum(flt(e.get("transferAmount")) for e in log if e.get("review") == REVIEW_DUPLICATE))
    refunded = flt(sum(a.amount for a in refunds))
    refund_due = max(0.0, flt(excess - refunded, 2))
    pending = bool(entries) and cint(docstatus) == 0 and kind != REVIEW_DUPLICATE
    status = "pending" if pending else ("refund_due" if refund_due > 0.01 else "done")
    label = review_label(kind, diff) if pending or kind == REVIEW_DUPLICATE else (_("Chờ hoàn") if status == "refund_due" else review_label(kind, diff))
    out = {
        "kind": kind,
        "label": label,
        "status": status,
        "pending": pending,
        "expected": expected,
        "sepay_received": sepay_received,
        "collected_cash": collected_cash,
        "collected_bank": collected_bank,
        "received": received,
        "diff": diff,
        "count": len(shown),
        "transaction_id": last.get("transaction_id") or "",
        "at": last.get("received_at") or "",
        "excess": excess,
        "refunded": refunded,
        "refunded_cash": flt(sum(a.amount for a in refunds if a.method == METHOD_CASH)),
        "refunded_bank": flt(sum(a.amount for a in refunds if a.method == METHOD_BANK)),
        "refund_due": refund_due,
        "adjustments": [dict(a, method_label=_(METHOD_LABELS.get(a.method, a.method))) for a in all_adj],
        "resolution": None,
    }
    if resolution:
        out["resolution"] = {k: resolution.get(k) for k in ("resolution", "by", "by_name", "at", "reason", "received", "excess",
            "refunded", "refund_note")}
    return out


def has_pending_review(log_text, docstatus=0):
    rv = payment_review_of(log_text, docstatus)
    return bool(rv and rv["pending"])


def _append_log(invoice_name, entry):
    row = frappe.db.sql("SELECT `sepay_payment_log` FROM `tabPOS Invoice` WHERE `name` = %s FOR UPDATE", (invoice_name,), as_dict=True)[0]
    log = _parse_log(row.sepay_payment_log, invoice_name)
    log.append(entry)
    # Giữ 200 mục cuối (bản ghi thu bù / hoàn cần giữ đủ để đối soát ca).
    frappe.db.set_value("POS Invoice", invoice_name, "sepay_payment_log", _json.dumps(log[-200:], ensure_ascii=False),
        update_modified=True)


def _now_str():
    return frappe.utils.now_datetime().strftime("%Y-%m-%d %H:%M:%S")


def record_resolution(invoice_name, action, by, by_name, reason, received, excess=0, refunded=0, refund_note=""):
    """Ghi lần xử lý (xác nhận / hoàn + hủy) vào sepay_payment_log. Các mục review TRƯỚC mục này hết pending.
    excess = tiền khách đã chuyển vượt số cần thu (phải hoàn) phát sinh ở lần xử lý này -> tính vào "Chờ hoàn"."""
    _append_log(invoice_name, {
        "resolution": action, "by": by, "by_name": by_name, "at": _now_str(), "reason": reason, "received": flt(received),
        "excess": flt(excess), "refunded": flt(refunded), "refund_note": refund_note or "",
    })


def record_adjustment(invoice_name, adj_type, method, amount, reason, note, by, by_name, pos_profile, opening, mode_of_payment=None):
    """Ghi MỘT bản ghi thu bù / hoàn (làm tay ngoài hệ thống) — chỉ gọi từ pos_api.resolve_payment_review (đã kiểm quyền)."""
    _append_log(invoice_name, {
        "adj": ADJ_SCHEMA, "type": adj_type, "method": method, "mode_of_payment": mode_of_payment or "", "amount": flt(amount),
        "reason": reason, "note": note or "", "by": by, "by_name": by_name, "at": _now_str(), "pos_profile": pos_profile,
        "pos_opening_entry": opening or "",
    })


def confirm_payment(invoice_name, by, by_name, reason):
    """Xác nhận đơn NHÁP đã nhận đủ / dư: submit với dòng thanh toán THẬT theo Mode of Payment của POS Profile
    (chuyển khoản = tiền SePay + thu bù chuyển khoản; tiền mặt = thu bù tiền mặt) -> POS Closing Entry của ERPNext tự tính đúng.
    Tổng dòng thanh toán = đúng số cần thu (rounded_total or grand_total); phần dư ghi "Chờ hoàn" (không vào doanh thu / phiếu đóng ca).
    Không kiểm quyền (nơi gọi đã kiểm); kiểm: đơn nháp, còn tiền cần xử lý, đủ tiền, ca người tạo đơn còn mở, giá (trừ kind giá), tồn."""
    from ...api.pos_api import _resolve_mode_of_payment, price_mismatch

    invoice = frappe.get_doc("POS Invoice", invoice_name)
    rv = payment_review_of(invoice.get("sepay_payment_log"), invoice.docstatus, invoice.name)
    fmt = lambda v: frappe.format_value(flt(v), {"fieldtype": "Currency"})  # noqa: E731
    if invoice.docstatus != 0 or not rv or not rv["pending"]:
        frappe.throw(_("Đơn {0} không còn tiền chuyển khoản chờ xử lý.").format(invoice_name))
    expected = flt(invoice.rounded_total or invoice.grand_total)
    if flt(rv["received"]) + 0.01 < expected:
        frappe.throw(_("Mới nhận {0} / cần {1}: thiếu {2}. Thu bù (\"Đã thu bù\") hoặc hoàn tiền + hủy.").format(
            fmt(rv["received"]), fmt(expected), fmt(expected - flt(rv["received"]))))
    if not _owner_shift_open(invoice):
        frappe.throw(_("Ca của người tạo đơn ({0}) đã đóng: xác nhận lúc này đơn sẽ không vào phiếu đóng ca nào. Hoàn tiền + hủy, "
            "hoặc để người tạo đơn mở ca rồi xác nhận.").format(invoice.owner))
    if rv["kind"] != REVIEW_PRICE:
        mismatch = price_mismatch(invoice)
        if mismatch:
            frappe.throw(_(mismatch))
    from ..pos_invoice_hooks.stock_availability import submit_shortfall

    missing = submit_shortfall(invoice)
    if missing:
        frappe.throw(_("Không đủ hàng để xác nhận đơn {0} (thiếu: {1}).").format(invoice_name, ", ".join(missing)))
    profile = frappe.get_doc("POS Profile", invoice.pos_profile)
    cash_amt = min(flt(rv["collected_cash"]), expected)
    bank_amt = flt(expected - cash_amt, invoice.precision("grand_total"))
    rows = []
    if bank_amt > 0:
        m = _resolve_mode_of_payment(profile, mode_type="Bank")
        rows.append({"mode_of_payment": m["name"], "account": m["account"], "type": m["type"], "amount": bank_amt})
    if cash_amt > 0:
        m = _resolve_mode_of_payment(profile, mode_type="Cash")
        rows.append({"mode_of_payment": m["name"], "account": m["account"], "type": m["type"], "amount": cash_amt})
    invoice.set("payments", rows)
    invoice.transaction_ref = (rv.get("transaction_id") or "")[:140]
    invoice.flags.ignore_permissions = True
    invoice.save()
    invoice.submit()
    excess = max(0.0, flt(flt(rv["received"]) - expected, 2))
    record_resolution(invoice_name, RESOLVE_CONFIRM, by, by_name, reason, rv["received"], excess=excess)
    return {"excess": excess, "received": rv["received"], "expected": expected}


def _qr_expired(invoice):
    """Đơn QR khách tự đặt đã quá QR_PAY_WINDOW_MINUTES (khách không thanh toán được nữa trên /order)."""
    from frappe.utils import add_to_date, get_datetime, now_datetime

    from ..pos_invoice_hooks.order_cancel import CHANNEL_QR, QR_PAY_WINDOW_MINUTES

    if (invoice.get("order_channel") or "") != CHANNEL_QR:
        return False
    return now_datetime() >= add_to_date(get_datetime(invoice.creation), minutes=QR_PAY_WINDOW_MINUTES)


def _record_ambiguous(names, payload, transaction_id, amount):
    """Nội dung chuyển khoản khớp >= 2 đơn (M5): không tự khớp đơn nào; ghi nhận lên TỪNG đơn + báo quản lý."""
    for name in names:
        inv = frappe.get_doc("POS Invoice", name)
        _record_review_payment(inv, payload, transaction_id, amount, flt(inv.rounded_total or inv.grand_total), REVIEW_AMBIGUOUS)
    return {
        "success": True,
        "needs_review": True,
        "message": "Nội dung chuyển khoản chứa nhiều mã đơn; giao dịch được ghi nhận để quản lý xử lý.",
    }


def guard_payment_log(doc):
    """Nhật ký thanh toán (sepay_payment_log: giao dịch SePay, thu bù, hoàn tiền) chỉ ghi qua API MYPOS (2026-12-10).
    Sửa tay trên Desk / REST (save) -> chặn. Đường hợp lệ: frappe.db.set_value (không qua save) hoặc cờ doc.flags.mypos_payment_log."""
    if doc.is_new() or doc.flags.get("mypos_payment_log") or not doc.meta.has_field("sepay_payment_log"):
        return
    before = doc.get_doc_before_save()
    if before is not None and (before.get("sepay_payment_log") or "") != (doc.get("sepay_payment_log") or ""):
        frappe.throw(_("Nhật ký thanh toán chuyển khoản chỉ được ghi qua màn Đơn hàng của MYPOS (thu bù / hoàn tiền), không sửa tay."),
            frappe.PermissionError)


def _record_review_payment(invoice, payload, transaction_id, amount, expected, kind):
    """Tiền về cho đơn Draft nhưng KHÔNG tự xác nhận (ca đã đóng / số tiền lệch). Gọi SAU _verify_sepay_signature.

    Đơn giữ Draft. Ghi giao dịch vào sepay_payment_log (khóa "review", số tiền nhận / cần), Comment, Error Log, Notification Log cho
    quản lý của POS Profile (không có ai -> mọi POS MANAGER), tăng phiên bản thay đổi (màn Đơn hàng tải lại). Trả success để SePay
    không gửi lại. Idempotent theo transaction_id (không có transaction_id -> mỗi lần gọi đều ghi).
    Xác nhận thủ công / hoàn phần dư: quản lý làm tay (chưa có chức năng trong MYPOS).
    """
    from ..pos_invoice_hooks.change_feed import bump
    from ..pos_invoice_hooks.kitchen_status import notify_profile_managers

    diff = flt(amount) - flt(expected)
    label = review_label(kind, diff)
    response = {
        "success": True,
        "needs_review": True,
        "message": "Đơn {0}: {1}; giao dịch được ghi nhận để quản lý xử lý.".format(invoice.name, label),
    }
    row = frappe.db.sql(
        "SELECT `sepay_payment_log` FROM `tabPOS Invoice` WHERE `name` = %s FOR UPDATE",
        (invoice.name,),
        as_dict=True,
    )[0]
    try:
        log = _json.loads(row.sepay_payment_log or "[]")
        if not isinstance(log, list):
            log = [log]
    except (ValueError, TypeError):
        log = []
    if transaction_id and any(
        isinstance(e, dict) and e.get("review") and e.get("transaction_id") == transaction_id for e in log
    ):
        return response

    received_at = frappe.utils.now_datetime().strftime("%Y-%m-%d %H:%M:%S")
    log.append(
        {
            "review": kind,
            "expected": flt(expected),
            "diff": diff,
            "content": str(payload.get("content") or payload.get("code") or "")[:300],
            "transaction_id": transaction_id[:140],
            "referenceCode": str(payload.get("referenceCode") or "")[:140],
            "transferAmount": flt(amount),
            "gateway": payload.get("gateway"),
            "transactionDate": payload.get("transactionDate"),
            "received_at": received_at,
        }
    )
    frappe.db.set_value(
        "POS Invoice",
        invoice.name,
        {"sepay_payment_log": _json.dumps(log[-50:], ensure_ascii=False)},
        update_modified=True,
    )
    fmt = lambda v: frappe.format_value(flt(v), {"fieldtype": "Currency"})  # noqa: E731
    if kind == REVIEW_CLOSED_SHIFT:
        detail = _("ca của người tạo đơn ({0}) đã đóng").format(invoice.owner)
    elif kind == REVIEW_EXPIRED:
        detail = _("đơn QR đã quá hạn thanh toán, khách đã thấy \"Hết hạn\"")
    elif kind == REVIEW_DUPLICATE:
        detail = _("đơn đã thanh toán trước đó ({0})").format(", ".join(p.mode_of_payment for p in invoice.payments if flt(p.amount)) or "?")
    elif kind == REVIEW_PRICE:
        detail = _("giá các món trên đơn khác bảng giá hiện tại của chi nhánh")
    elif kind == REVIEW_AMBIGUOUS:
        detail = _("nội dung chuyển khoản chứa nhiều mã đơn, không tự khớp")
    else:
        detail = _("{0} {1}").format(label.lower(), fmt(abs(diff)))
    keep = _("Đơn giữ nháp, cần quản lý xử lý.") if invoice.docstatus == 0 else _("Cần quản lý đối soát / hoàn tiền.")
    text = _("{0}: nhận {1} (cần {2}) — {3}. Mã giao dịch {4}, nhận lúc {5}. {6}").format(
        label, fmt(amount), fmt(expected), detail, (transaction_id or "(không có)")[:80], received_at, keep
    )
    frappe.get_doc(
        {
            "doctype": "Comment",
            "comment_type": "Info",
            "reference_doctype": "POS Invoice",
            "reference_name": invoice.name,
            "content": text,
        }
    ).insert(ignore_permissions=True)
    frappe.log_error(
        title=REVIEW_LOG_TITLES.get(kind) or "SePay: tiền về cần xử lý ({0})".format(kind),
        message=f"invoice={invoice.name}\nowner={invoice.owner}\ntransaction={transaction_id}\namount={amount}\nexpected={expected}",
    )
    notify_profile_managers(
        invoice.pos_profile,
        _("Đơn {0}: {1}").format(invoice.name, text),
        "POS Invoice",
        invoice.name,
        fallback_all=True,
    )
    bump(invoice.pos_profile)
    return response


def _record_stock_blocked_payment(invoice, payload, transaction_id, amount, missing):
    """Tiền về cho đơn Draft nhưng không đủ tồn để submit (Q4). Gọi SAU xác thực chữ ký + khớp số tiền.

    Đơn giữ Draft (không thanh toán). Ghi giao dịch vào sepay_payment_log (đánh dấu stock_blocked), Comment, Error Log,
    Notification Log cho quản lý của POS Profile (không có ai -> mọi POS MANAGER). Idempotent theo transaction_id.
    Quản lý: nhập / điều chỉnh kho rồi submit đơn trên Desk (mode chuyển khoản), hoặc hủy đơn + hoàn tiền.
    """
    from ..pos_invoice_hooks.kitchen_status import notify_profile_managers

    message = "Đơn {0} chưa đủ hàng để xác nhận; giao dịch được ghi nhận để đối soát.".format(invoice.name)
    response = {"success": True, "needs_review": True, "message": message}

    row = frappe.db.sql(
        "SELECT `sepay_payment_log` FROM `tabPOS Invoice` WHERE `name` = %s FOR UPDATE",
        (invoice.name,),
        as_dict=True,
    )[0]
    try:
        log = _json.loads(row.sepay_payment_log or "[]")
        if not isinstance(log, list):
            log = [log]
    except (ValueError, TypeError):
        log = []
    if transaction_id and any(
        isinstance(e, dict) and e.get("stock_blocked") and e.get("transaction_id") == transaction_id for e in log
    ):
        return response

    received_at = frappe.utils.now_datetime().strftime("%Y-%m-%d %H:%M:%S")
    log.append(
        {
            "stock_blocked": True,
            "missing": missing,
            "content": payload.get("content") or payload.get("code"),
            "transaction_id": transaction_id,
            "referenceCode": payload.get("referenceCode"),
            "transferAmount": amount,
            "gateway": payload.get("gateway"),
            "transactionDate": payload.get("transactionDate"),
            "received_at": received_at,
        }
    )
    frappe.db.set_value(
        "POS Invoice",
        invoice.name,
        {"sepay_payment_log": _json.dumps(log[-50:], ensure_ascii=False)},
        update_modified=True,
    )
    amount_text = frappe.format_value(flt(amount), {"fieldtype": "Currency"})
    missing_text = ", ".join(missing)
    frappe.get_doc(
        {
            "doctype": "Comment",
            "comment_type": "Info",
            "reference_doctype": "POS Invoice",
            "reference_name": invoice.name,
            "content": _("Tiền về nhưng không đủ hàng để xác nhận đơn (thiếu: {0}): mã giao dịch {1}, số tiền {2}, nhận lúc {3}. "
                "Nhập / điều chỉnh kho rồi submit đơn, hoặc hủy + hoàn tiền.").format(
                missing_text, transaction_id or "(không có)", amount_text, received_at
            ),
        }
    ).insert(ignore_permissions=True)
    frappe.log_error(
        title="SePay: tiền về nhưng thiếu tồn để submit",
        message=f"invoice={invoice.name}\nmissing={missing_text}\ntransaction={transaction_id}\namount={amount}",
    )
    notify_profile_managers(
        invoice.pos_profile,
        _("Đơn {0}: đã nhận {1} nhưng thiếu hàng ({2}) — cần xử lý.").format(invoice.name, amount_text, missing_text),
        "POS Invoice",
        invoice.name,
        fallback_all=True,
    )
    from ..pos_invoice_hooks.change_feed import bump

    bump(invoice.pos_profile)
    return response


# Ký tự bỏ đi khi chuẩn hóa payment_code ở SQL (mã sinh ra chỉ gồm chữ, số, "-").
_CODE_STRIP_CHARS = ("-", " ", ".", "/", "_")
# Giới hạn quét của đường dự phòng (nội dung chuyển khoản bị ngân hàng bỏ dấu "-").
_FALLBACK_LOOKUP_DAYS = 30
_LOOKUP_FIELDS = ["name", "docstatus", "creation"]


# Mã thanh toán sinh ở generate_qr_for_invoice: POS-<tên đơn>-<YYYYMMDD>-<6 hex>. Tìm trong nội dung có chữ ngân hàng thêm vào (M5).
_CODE_IN_TEXT_RE = re.compile(r"POS-[A-Z0-9-]+?-\d{8}-[0-9A-F]{6}(?![0-9A-Z])", re.IGNORECASE)


def _normalize_code(value):
    return "".join(ch for ch in str(value or "").upper() if ch.isalnum())


def _branch_profiles(branch):
    return frappe.get_all("POS Profile", filters={"branch": branch}, pluck="name") if branch else []


def _authenticate_branch(signed):
    """Chữ ký HMAC phải khớp secret webhook của MỘT Branch (2026-12-10, M4) — chạy TRƯỚC khi tra đơn.

    Không khớp Branch nào -> 403 chung + đúng 1 Error Log "chữ ký sai" (không ghi nội dung body). Trả tên Branch."""
    from frappe.utils.password import get_decrypted_password

    body = frappe.request.get_data() or b""
    for branch in frappe.get_all("Branch", pluck="name"):
        secret = get_decrypted_password("Branch", branch, "sepay_webhook_secret", raise_exception=False)
        if not secret:
            continue
        expected = sepay_signature(secret, signed.timestamp, body)
        if hmac.compare_digest(expected.encode("utf-8"), signed.signature.encode("utf-8")):
            return branch
    _reject_webhook("SePay webhook: chữ ký sai", f"body_len={len(body)}")


def _match_invoices(code_field, content, branch):
    """Đơn khớp giao dịch, CHỈ trong POS Profile của `branch` (2026-12-10, M5). Trả danh sách tên (0, 1 hoặc nhiều).

    1. Field `code` của SePay (mã SePay nhận dạng) -> khớp chính xác / chuẩn hóa.
    2. Các mã dạng POS-...-YYYYMMDD-XXXXXX tìm thấy trong `content` (ngân hàng thêm chữ trước / sau).
    3. Cả `content` là mã (chữ thường, bỏ dấu "-").
    4. Mã đã chuẩn hóa nằm trong `content` đã chuẩn hóa (ngân hàng bỏ dấu "-" VÀ thêm chữ), đơn tạo trong 30 ngày.
    Nhiều mã khác nhau -> trả hết để nơi gọi gắn cờ, không tự khớp."""
    profiles = _branch_profiles(branch)
    if not profiles:
        return []
    if code_field:
        row = _find_invoice_by_code(code_field, _normalize_code(code_field), profiles)
        if row:
            return [row.name]
    names = []
    for token in dict.fromkeys(t.upper() for t in _CODE_IN_TEXT_RE.findall(content or "")):
        row = _find_invoice_by_code(token, _normalize_code(token), profiles)
        if row and row.name not in names:
            names.append(row.name)
    if names:
        return names
    row = _find_invoice_by_code(content, _normalize_code(content), profiles)
    if row:
        return [row.name]
    norm = _normalize_code(content)
    if len(norm) < 12:
        return []
    expr = "UPPER(`payment_code`)"
    for ch in _CODE_STRIP_CHARS:
        expr = f"REPLACE({expr}, '{ch}', '')"
    since = frappe.utils.add_days(frappe.utils.now_datetime(), -_FALLBACK_LOOKUP_DAYS)
    rows = frappe.db.sql(
        f"""
        SELECT `name` FROM `tabPOS Invoice`
        WHERE `docstatus` IN (0, 1, 2) AND IFNULL(`is_return`, 0) = 0 AND `creation` >= %(since)s
          AND `pos_profile` IN %(profiles)s AND IFNULL(`payment_code`, '') != ''
          AND INSTR(%(norm)s, {expr}) > 0
        ORDER BY `creation` DESC
        LIMIT 3
        """,
        {"since": since, "profiles": tuple(profiles), "norm": norm},
        pluck=True,
    )
    return list(rows)


def _find_invoice_by_code(content, normalized_content, profiles=None):
    """POS Invoice (docstatus 0, 1 hoặc 2 — đơn đã hủy vẫn tìm được để ghi tiền về sau) có payment_code khớp nội dung chuyển khoản.

    1. Khớp chính xác `payment_code = content` -> dùng index của cột payment_code.
    2. Dự phòng (ngân hàng bỏ "-", đổi hoa/thường): so mã đã chuẩn hóa bằng SQL, chỉ
       trong các đơn tạo trong _FALLBACK_LOOKUP_DAYS ngày gần nhất, LIMIT 2.
    Có >= 2 đơn khớp ở bước 2 -> log, không đoán (trả None).
    """
    if not normalized_content:
        return None

    filters = {"payment_code": content.strip(), "docstatus": ["in", [0, 1, 2]], "is_return": 0}
    if profiles is not None:
        if not profiles:
            return None
        filters["pos_profile"] = ["in", list(profiles)]
    exact = frappe.get_all(
        "POS Invoice",
        # is_return = 0: chứng từ trả hàng không bao giờ là đích của webhook (2026-12-05, docs/rules/returns.md).
        filters=filters,
        fields=_LOOKUP_FIELDS,
        order_by="creation desc",
        limit=1,
    )
    if exact:
        return exact[0]

    expr = "UPPER(`payment_code`)"
    for ch in _CODE_STRIP_CHARS:
        expr = f"REPLACE({expr}, '{ch}', '')"
    since = frappe.utils.add_days(frappe.utils.now_datetime(), -_FALLBACK_LOOKUP_DAYS)
    rows = frappe.db.sql(
        f"""
        SELECT `name`, `docstatus`, `creation`
        FROM `tabPOS Invoice`
        WHERE `docstatus` IN (0, 1, 2)
          AND IFNULL(`is_return`, 0) = 0
          AND `creation` >= %(since)s
          AND IFNULL(`payment_code`, '') != ''
          AND {expr} = %(code)s
          {"AND `pos_profile` IN %(profiles)s" if profiles else ""}
        ORDER BY `creation` DESC
        LIMIT 2
        """,
        {"since": since, "code": normalized_content, "profiles": tuple(profiles or ())},
        as_dict=True,
    )
    if len(rows) > 1:
        frappe.log_error(
            title="SePay: nhiều POS Invoice khớp cùng mã",
            message=f"normalized_content={normalized_content}\ninvoices={[r.name for r in rows]}",
        )
        return None
    return rows[0] if rows else None


@contextmanager
def _as_system_user():
    """Tạm chạy dưới Administrator trong phạm vi hẹp, luôn trả lại user cũ (Guest với webhook).

    Chỉ dùng SAU khi webhook đã được xác thực (_verify_sepay_signature) và đã khớp đơn + số tiền.
    """
    prev = frappe.session.user
    frappe.set_user("Administrator")
    try:
        yield
    finally:
        frappe.set_user(prev)


def sepay_signature(secret, timestamp, raw_body):
    """Chữ ký SePay: "sha256=" + hex HMAC-SHA256(secret, "{timestamp}." + raw_body). Dùng chung cho webhook và selfcheck."""
    if isinstance(raw_body, str):
        raw_body = raw_body.encode("utf-8")
    message = str(timestamp).encode("utf-8") + b"." + (raw_body or b"")
    return "sha256=" + hmac.new(str(secret).encode("utf-8"), message, hashlib.sha256).hexdigest()


def _replay_key(signature):
    return REPLAY_CACHE_PREFIX + hashlib.sha256(signature.encode("utf-8")).hexdigest()


def _reject_webhook(title, detail=""):
    """403 + Error Log đúng lý do. Không lộ lý do cho bên gọi (thông báo chung)."""
    frappe.log_error(
        title=title,
        message=f"{detail}\nip={getattr(frappe.local, 'request_ip', None)}".strip(),
    )
    raise frappe.PermissionError(_("Webhook SePay không hợp lệ."))


def _check_signature_headers():
    """Bước đầu của webhook, TRƯỚC khi đọc DB: đủ 2 header, timestamp là số nguyên lệch tối đa
    SIGNATURE_TOLERANCE_SECONDS so với giờ server, chữ ký chưa từng xử lý thành công (chống phát lại).
    Trả {signature, timestamp} (timestamp giữ nguyên chuỗi header để ký lại đúng từng ký tự)."""
    signature = str(frappe.get_request_header(SIGNATURE_HEADER) or "").strip().lower()
    timestamp = str(frappe.get_request_header(TIMESTAMP_HEADER) or "").strip()
    if not signature or not timestamp:
        _reject_webhook(
            "SePay webhook: thiếu chữ ký HMAC",
            f"has_signature={bool(signature)}\nhas_timestamp={bool(timestamp)}",
        )
    try:
        ts = int(timestamp)
    except ValueError:
        _reject_webhook("SePay webhook: timestamp không hợp lệ", f"timestamp={timestamp[:40]}")
    skew = int(time.time()) - ts
    if abs(skew) > SIGNATURE_TOLERANCE_SECONDS:
        _reject_webhook("SePay webhook: timestamp quá hạn", f"timestamp={ts}\nskew_seconds={skew}")
    if frappe.cache.get_value(_replay_key(signature)):
        _reject_webhook("SePay webhook: chữ ký đã dùng (phát lại)", f"timestamp={ts}")
    return frappe._dict(signature=signature, timestamp=timestamp)


def _remember_signature(signature):
    """Nhớ chữ ký SAU commit (rollback xóa hàng đợi after_commit -> SePay gửi lại được khi lần đầu lỗi)."""
    key = _replay_key(signature)

    def _set():
        frappe.cache.set_value(key, 1, expires_in_sec=REPLAY_TTL_SECONDS)

    hooks = getattr(frappe.db, "after_commit", None)
    if hooks is not None and hasattr(hooks, "add"):
        hooks.add(_set)
    else:
        _set()


def _verify_sepay_signature(invoice, signed):
    """Chặn webhook giả: chữ ký phải khớp HMAC bằng Branch.sepay_webhook_secret của chi nhánh của đơn,
    tính trên RAW body (frappe.request.get_data(), cùng bytes SePay đã ký).

    Luôn 403 khi không xác thực được; Error Log ghi ĐÚNG lý do: đơn không có POS Profile, POS Profile thiếu Branch,
    Branch chưa cấu hình secret webhook, chữ ký sai.
    """
    from frappe.utils.password import get_decrypted_password

    profile = invoice.get("pos_profile")
    branch_name = frappe.db.get_value("POS Profile", profile, "branch") if profile else None
    secret = (
        get_decrypted_password("Branch", branch_name, "sepay_webhook_secret", raise_exception=False)
        if branch_name
        else None
    )
    detail = f"invoice={invoice.name}\npos_profile={profile}\nbranch={branch_name}"
    if not profile:
        _reject_webhook("SePay webhook: đơn không có POS Profile", detail)
    if not branch_name:
        _reject_webhook("SePay webhook: POS Profile thiếu Branch", detail)
    if not secret:
        _reject_webhook("SePay webhook: Branch chưa cấu hình secret webhook", detail)
    expected = sepay_signature(secret, signed.timestamp, frappe.request.get_data())
    if not hmac.compare_digest(expected.encode("utf-8"), signed.signature.encode("utf-8")):
        _reject_webhook("SePay webhook: chữ ký sai", detail)
    _remember_signature(signed.signature)


def update_sepay_payment_log(invoice_name, log_entry):
    """Append a new log entry to the invoice's sepay_payment_log field.

    Args:
        invoice_name (str): Name of the POS Invoice.
        log_entry (str): JSON string to append.
    """
    invoice = frappe.get_doc("POS Invoice", invoice_name)

    # Get existing log
    existing_log = invoice.sepay_payment_log or "[]"

    try:
        log_list = _json.loads(existing_log)
    except _json.JSONDecodeError:
        log_list = []

    # Append new entry
    try:
        log_entry_dict = _json.loads(log_entry)
        log_list.append(log_entry_dict)
    except _json.JSONDecodeError:
        log_list.append({"log_entry": log_entry})

    # Keep only last 50 entries to avoid field size issues
    if len(log_list) > 50:
        log_list = log_list[-50:]

    # Save back
    invoice.sepay_payment_log = _json.dumps(log_list, ensure_ascii=False, indent=2)
    invoice.save(ignore_permissions=True)


