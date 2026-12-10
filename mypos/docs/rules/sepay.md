# Module Rules: SePay Integration — MYPOS

> Paths: `mypos/mypos/doctype/sepay/sepay.py`,
> helper ở `mypos/mypos/doctype/branch_config/branch_config.py`.
> Đã đối chiếu với code ngày 2026-10-27; §1 xác thực webhook đổi sang HMAC-SHA256 ngày 2026-11-28.

## 1. Quản lý cấu hình SePay

- **Chỉ ở `Branch`** (Custom Field, fixtures): `sepay_enabled` (Check), `sepay_webhook_secret` (Password),
  `sepay_va_account` (Data), `sepay_bank_code` (Data).
- **Mỗi chi nhánh/doanh nghiệp một bộ riêng**: một secret webhook, một VA, một mã ngân hàng (nhiều chi nhánh dùng chung một webhook
  SePay → điền cùng một secret ở mọi Branch đó).
  Chi nhánh lấy từ `POS Invoice.pos_profile` → `POS Profile.branch`.

### Xác thực webhook: HMAC-SHA256 (từ 0.2.0, 2026-11-28)

- `sepay_webhook` là `allow_guest=True` (SePay gọi không có phiên ERPNext) → phải tự xác thực request đến từ SePay.
- **Chỉ dùng kiểu "HMAC-SHA256" trên SePay.** Các kiểu gửi header `Authorization` (API Key, OAuth 2.0) bị Frappe trả 401 trước khi vào
  hàm (`auth.py::validate_auth` 16.61, dòng 645–657: chỉ nhận Bearer của OAuth Frappe / Basic / token của User). mypos không dùng
  `auth_hooks` / `before_request`, không đổi user khi xác thực.
- **Kiểu SePay "HMAC-SHA256"**: SePay gửi `X-SePay-Timestamp` (unix giây) + `X-SePay-Signature: sha256=<hex>`, chữ ký =
  HMAC-SHA256(secret, `"{timestamp}." + raw_body`). Không có header `Authorization` → Frappe để request đi tiếp dưới Guest.
- Code (`sepay.py`):
  1. `_check_signature_headers()` — ĐẦU webhook, TRƯỚC khi đọc DB: thiếu header / timestamp không phải số / lệch giờ server >
     `SIGNATURE_TOLERANCE_SECONDS = 300` / chữ ký đã xử lý thành công (chống phát lại) → 403.
  2. Tìm đơn theo `payment_code` (như cũ) → `_verify_sepay_signature(invoice, signed)`: secret = `Branch.sepay_webhook_secret` của
     Branch của POS Profile của đơn; tính lại trên **raw body** `frappe.request.get_data()` (werkzeug cache body, vẫn đúng bytes sau khi
     Frappe `make_form_dict` đã đọc — selfcheck H6); so `hmac.compare_digest`. Hợp lệ → `_remember_signature`.
  3. Chống phát lại: khóa Redis `mypos_sepay_sig:<sha256(chữ ký)>` TTL 600 giây, đặt **sau commit** (`frappe.db.after_commit`;
     rollback xóa hàng đợi → request lỗi gửi lại được). Gửi lại đúng request đã thành công → 403 "phát lại". Lớp 2 vẫn là
     chống trùng theo `transaction_ref` (request ký mới cùng giao dịch → `already_processed`).
     [Unverified] SePay khi retry ký lại hay dùng lại chữ ký cũ: nếu dùng lại sau một lần đã thành công (mất phản hồi) → nhận 403;
     đơn vẫn đúng (quyết định Van 2026-11-28).
- 403 (`PermissionError` không bị bọc) + Error Log đúng lý do: "SePay webhook: thiếu chữ ký HMAC" / "… timestamp không hợp lệ" /
  "… timestamp quá hạn" / "… chữ ký đã dùng (phát lại)" / "… đơn không có POS Profile" / "… POS Profile thiếu Branch" /
  "… Branch chưa cấu hình secret webhook" / "… chữ ký sai". Thông báo trả bên gọi luôn chung "Webhook SePay không hợp lệ.".
- Đồng hồ server phải đúng (NTP): lệch > 5 phút → mọi webhook bị từ chối. SePay phải gửi **JSON** (mypos chỉ đọc JSON).
- Kiểm: `selfcheck/sepay_hmac_check.py` (H1–H8); request giả ký sẵn: `selfcheck/sepay_sign.py`; lệnh curl: `docs/checklist.md` §C.

### Cấu hình bên SePay

1. my.sepay.vn → Webhooks → thêm / sửa webhook: URL `https://<domain>/api/method/mypos.mypos.doctype.sepay.sepay.sepay_webhook`,
   kiểu gửi JSON, tài khoản nhận tiền = VA của chi nhánh.
2. Bước **Bảo mật** → chọn **HMAC-SHA256** → nhập hoặc bấm tạo Secret Key → **copy ngay** (mở lại chỉ thấy 4 ký tự cuối).
3. ERPNext → Branch của chi nhánh → "Secret webhook SePay (HMAC)" → dán secret → Save. Nhiều chi nhánh dùng chung webhook → dán cùng
   secret vào từng Branch.
4. Thử bằng `curl` ký sẵn (`docs/checklist.md` §C) hoặc nút gửi thử của SePay; xem Error Log nếu 403.
- **Chỉ đọc Branch** cho SePay config (branding cũng chỉ đọc Branch — xem `branch.md`).
- **Không dùng** `merchant_code`, `secret_key`, `env`, `callback_url` (đã loại bỏ).

Helper trong `branch_config.py`:

- `get_sepay_config(branch_name=None)` → `{enabled, va_account, bank_code}` (không trả secret webhook).
- `get_va_bank_config(invoice_name)` → `{va_account, bank_code, branch}`; ném lỗi nếu Branch
  tắt SePay hoặc thiếu VA/bank code.
- `get_sepay_qr_url(va_account, bank_code, amount, payment_code)` → URL ảnh VietQR.

## 2. `generate_qr_for_invoice(invoice_name)` (whitelisted)

POS frontend gọi qua `api/pos_api.py::generate_qr`.

1. Nếu invoice **đã có `payment_code`** → trả lại mã cũ + QR URL dựng lại, `idempotent: True`.
2. Lấy VA + bank code của chi nhánh qua `get_va_bank_config(invoice_name)`.
3. Sinh `payment_code = POS-{invoice_name}-{YYYYMMDD}-{6 hex}`.
4. Dựng VietQR URL theo `invoice.grand_total`.
5. Lưu vào invoice: `payment_code`, `payment_status = "Đang chờ"` (2026-11-25; trước `"Chưa thanh toán"`), xóa `transaction_ref`
   và `sepay_payment_log`; chỉ `save()` — invoice **vẫn Draft**.
6. Trả `{invoice_name, payment_code, qr_url, amount, payment_status, idempotent}`.

- 2026-11-28: trước khi lưu, dòng thanh toán của đơn = mode **Bank** của POS Profile của đơn (`_set_bank_mode`, `pos_profile.md` §1b);
  profile thiếu mode Bank -> lỗi rõ. Nhánh idempotent (đã có `payment_code`) không đổi.

## 3. Webhook `sepay_webhook()` (`allow_guest=True`)

Payload theo format SePay: `content`/`code`, `transferAmount`, `id`/`referenceCode`,
`transferType`, `gateway`, `transactionDate`.

1. Thiếu JSON / thiếu `content` / `transferAmount <= 0` → ném lỗi.
2. `transferType` có giá trị khác `"in"` → trả `{success: False}` (bỏ qua giao dịch tiền ra).
3. Tìm đơn `docstatus` 0, 1 **hoặc 2** (`_find_invoice_by_code`, thêm 2 từ 2026-11-23): (a) `payment_code = content` khớp chính xác
   (cột có `search_index`, fixture 2026-11-14); (b) dự phòng: so mã chuẩn hóa bằng SQL (bỏ `- . / _` và
   khoảng trắng, viết hoa) chỉ trong đơn tạo 30 ngày gần nhất, `LIMIT 2`; khớp ≥ 2 đơn → log, coi như không thấy.
0. (2026-11-28) Kiểm 2 header HMAC + hạn timestamp + chống phát lại (`_check_signature_headers`) TRƯỚC mọi bước dưới (§1).
4. Không khớp → `log_error` + ném lỗi. Khớp → **xác thực chữ ký HMAC** (`_verify_sepay_signature`) TRƯỚC mọi nhánh sau.
4b. Đơn đã submit (docstatus 1): **không bao giờ xác nhận lại.** `already_processed` CHỈ khi
   `payment_status = "Đã thanh toán"` VÀ `transaction_ref == id` (id khác rỗng) → `{success, already_processed, invoice_name}`.
   Còn lại (giao dịch thứ hai cùng mã, đơn đã thu tiền mặt) → Error Log "SePay: giao dịch cho đơn đã submit, cần đối soát",
   trả `{success: True, needs_review: True, message}` (không `already_processed`, không invoice_name/dữ liệu khách).
4c. Đơn đã hủy (docstatus 2, 2026-11-23 — ĐÃ TEST PASS `0553fd2`): `_record_late_payment` — khóa dòng; `transaction_id` đã có trong
   `custom_late_payment_ref` → trả cùng phản hồi, không ghi thêm (idempotent). Ngược lại: `custom_late_payment = 1`, nối mã vào `custom_late_payment_ref`
   (≤ 140 ký tự), nối giao dịch vào `sepay_payment_log` (50 mục cuối), Comment "Tiền về sau khi hủy…", Error Log, `notify_profile_managers(...,
   fallback_all=True)`. Trả `{success: True, needs_review: True, message}`. Không thanh toán lại / không mở lại đơn. Không có `transaction_id` → không chống trùng được.
5. Đơn Draft: **luôn đi tiếp** (khớp số tiền → ghi payments → submit). Không có nhánh trả sớm nào cho Draft.
   `id` đã nằm ở `transaction_ref` của đơn khác chỉ ghi Error Log "SePay: transaction_id đã có trên đơn khác".
   (Lỗi 2026-11-14, LCNH-00279: nhánh cũ "id đã dùng ở đơn khác → already_processed" làm đơn Draft không được
   thanh toán; nhánh "payment_status = Đã thanh toán → already_processed" cũng đã bỏ cho Draft.)
   `payment_status == "Hủy"` → ném lỗi.
6. **Ca của người tạo đơn đã đóng** (2026-12-10, §3d): không còn POS Opening Entry Open của `owner` trên POS Profile của đơn → KHÔNG submit,
   ghi "Tiền về sau đóng ca" (§3d). Kiểm tra số tiền: `|transferAmount − (rounded_total or grand_total)| ≤ 0.01`; lệch (thiếu / dư) → KHÔNG
   submit, ghi "Chuyển thiếu" / "Chuyển dư" (§3d) + Error Log "SePay POS Amount Mismatch". (Trước 2026-12-10: lệch → ném lỗi, đơn không có dấu vết.)
7. Mode of Payment = mode **Bank** của POS Profile của đơn (`_set_bank_mode`, 2026-11-28; trước đây lấy từ `invoice.payments`).
   Đặt 1 dòng thanh toán với đúng số tiền. Profile thiếu mode Bank -> lỗi + Error Log (tiền đã về: đối soát tay).
8. Set `transaction_ref = id/referenceCode` (`payment_status = "Đã thanh toán"` do hook `before_submit` ghi khi submit,
   2026-11-25 — `pos_invoice_hooks.md` §2.0),
   append log vào `sepay_payment_log` (JSON, giữ 50 entry cuối).
9. `save()` → `submit()` **trong `_as_system_user()`** (Administrator, try/finally trả lại user cũ = Guest).
   Lý do: webhook chạy bằng Guest, `set_missing_values` → `get_party_account` → `account_perm_check`
   không bị `ignore_permissions` bỏ qua (lỗi thật 2026-11-14). Chỉ bước này chạy quyền cao, SAU xác thực
   key + khớp đơn + khớp số tiền; hook `on_submit` (kitchen status, buzzer, Loyalty Point Entry, đổi điểm)
   nằm trong cùng phạm vi. Không cấp quyền Account cho Guest/role nào.
   → ERPNext tự set `status = "Paid"`, `docstatus = 1`
   (kéo theo `on_submit` hook: kitchen status `Chưa làm`, buzzer `Đang dùng`).
10. Trả `{success, message, invoice_name, payment_code, transaction_id, amount,
    mode_of_payment, invoice_status, docstatus, payment_status}`.

### 3c'. Xác thực TRƯỚC khi tra đơn, khớp mã trong nội dung (2026-12-10, M4 + M5)

- `_authenticate_branch(signed)`: chữ ký HMAC phải khớp secret webhook của MỘT Branch, chạy TRƯỚC khi đọc / tra đơn. Không khớp → 403 chung
  ("Webhook SePay không hợp lệ.") + đúng 1 Error Log "SePay webhook: chữ ký sai" (chỉ ghi độ dài body, không ghi nội dung) — mã đơn có thật hay
  không đều cùng phản hồi (không dò được mã). Sau đó `_verify_sepay_signature(invoice)` vẫn kiểm đơn thuộc đúng Branch đó.
- `_match_invoices(code, content, branch)` — chỉ trong POS Profile của Branch đã xác thực:
  1. field `code` của SePay; 2. các mã dạng `POS-...-YYYYMMDD-XXXXXX` tìm thấy trong `content` (ngân hàng thêm chữ); 3. cả `content` là mã
  (chữ thường / bỏ "-"); 4. mã đã chuẩn hóa nằm trong `content` đã chuẩn hóa (bỏ "-" VÀ thêm chữ), đơn 30 ngày gần nhất.
  ≥ 2 đơn khác nhau → không tự khớp, ghi "Nội dung chuyển khoản có nhiều mã" lên TỪNG đơn + báo quản lý (`_record_ambiguous`).
- Error Log "Not Found" / lỗi chung cắt ngắn (nội dung ≤ 300 ký tự, thông báo ≤ 500, traceback ≤ 4000).

### 3d. Tiền về nhưng KHÔNG tự xác nhận (2026-12-10, quyết định chủ dự án)

Một hàm `sepay._record_review_payment` (gọi SAU xác thực chữ ký):

| Trường hợp (kind) | Điều kiện | Nhãn |
|---|---|---|
| `closed_shift` | đơn nháp, `owner` không còn ca Open trên POS Profile của đơn (`_owner_shift_open`) — kể cả khi người KHÁC đang mở ca | "Tiền về sau đóng ca" |
| `qr_expired` (Q6a) | đơn QR khách tự đặt đã quá `QR_PAY_WINDOW_MINUTES` (khách đã thấy "Hết hạn"), job chưa hủy | "Tiền về sau hết hạn" |
| `amount_mismatch` | ca còn mở, `|nhận − cần| > 0.01` (QR động theo đơn: chỉ tự xác nhận khi khớp đúng) | "Chuyển thiếu" / "Chuyển dư" / "Đủ tiền (chuyển nhiều lần)" |
| `price_mismatch` (Q9) | giá dòng lệch bảng giá HIỆN TẠI (`pos_api.price_mismatch`, vd. Item Price đổi sau khi sinh QR) | "Giá đơn lệch bảng giá" |
| `duplicate` (Q6b) | đơn ĐÃ thanh toán (tiền mặt / CK khác) mà tiền CK lại về | "Thanh toán trùng" |
| `ambiguous` (M5) | nội dung chứa ≥ 2 mã đơn | "Nội dung chuyển khoản có nhiều mã" |

- Đơn nháp giữ **Draft**, không submit, **không đổi owner** (ERPNext gom đơn khi đóng ca theo `owner == closing.user`).
- Đơn nháp đã có mục chờ xử lý: mọi giao dịch MỚI cũng chỉ ghi nhận, cộng dồn (không tự xác nhận).
- Ghi vào `sepay_payment_log` (JSON có sẵn, không Custom Field mới) một mục / giao dịch: `{"review": <kind>, "expected", "diff", "transferAmount",
  "transaction_id", ...}`. Idempotent theo `transaction_id`. Comment trên đơn, Error Log (thanh toán trùng giữ tiêu đề cũ "SePay: giao dịch cho đơn
  đã submit, cần đối soát"), Notification Log cho quản lý của POS Profile (không có ai → mọi POS MANAGER), `change_feed.bump`.
- Trả `{success: True, needs_review: True, message}` → SePay không gửi lại.
- `sepay.payment_review_of(log)` → `{kind, label, received (TỔNG giao dịch chưa xử lý), expected, diff, count, transaction_id, at, pending,
  resolution}`; `pos_api.get_orders` (mỗi dòng) và `get_order_detail` (mọi trạng thái, thêm `can_resolve`, `can_confirm`) trả khóa
  `payment_review` (không trả `sepay_payment_log`). Màn Đơn hàng: nhãn cam trên thẻ đơn (khi `pending`), khung "đã nhận X / cần Y" ở chi tiết.
- **Khóa ở server (Q3c):** đơn nháp còn mục chờ xử lý → `pay_cash`, `cancel_draft_order` bị chặn với MỌI role ("đang chờ quản lý xử lý").
  Giao diện cũng khóa nút "Thu tiền mặt" / "Hủy đơn".
- Job tự hủy (`order_cancel._stale_drafts`) **bỏ qua** đơn có mục `review` (chuỗi `REVIEW_LOG_MARKER`).
- Đóng ca: KHÔNG chặn thêm; khi lưu phiếu đóng ca, cảnh báo (`order_cancel.closing_warnings`) liệt kê đơn QR đã quá hạn chưa hủy và đơn có tiền về
  cần xử lý. Đơn QR còn trong 15 phút vẫn chặn như cũ.

### 3e. Xử lý: Đã thu bù / Xác nhận / Hoàn tiền (2026-12-10) — `pos_api.resolve_payment_review`

**Nguyên tắc (chủ dự án chốt 2026-12-10):** hệ thống KHÔNG tự thu thêm, KHÔNG tự hoàn tiền, KHÔNG sinh QR mới cho phần thiếu. Nhân viên thu bù /
hoàn tiền LÀM TAY ngoài hệ thống (tiền mặt tại quầy, hoặc chuyển khoản), rồi ghi nhận ở màn Đơn hàng. Mỗi lần ghi nhận bắt buộc lý do.

- **Ai:** POS CASHIER khi là CHỦ CA đang mở của POS Profile của đơn; POS MANAGER của chi nhánh; System Manager / Administrator
  (`_payment_actor_block`). Thu ngân khác ca / POS KITCHEN / ngoài chi nhánh → PermissionError.
- **Chuyển thiếu** (đơn nháp, "Đã nhận X / cần Y, thiếu Z"):
  - Khách chuyển bù qua SePay (đúng mã đơn) → webhook tự cộng; tổng **đủ (không dư)** → **tự xác nhận** (`sepay.py`, nhánh đơn đang chờ).
  - `action="collect"` ("Đã thu bù"): `method` = `cash` (tiền mặt tại quầy) | `bank` (chuyển khoản KHÔNG qua SePay: tài khoản khác / không mã
    — có mã thì SePay đã tự cộng, bấm nữa là đếm 2 lần); `amount` ≤ phần còn thiếu. Đủ tiền → tự xác nhận.
  - Không có nút sinh QR mới. "Thu tiền mặt" / "Hủy đơn" thường vẫn bị khóa ở server khi đơn đang chờ xử lý.
- **Xác nhận** (`action="confirm"`, đơn nháp đã đủ / dư): `sepay.confirm_payment` submit đơn với **dòng thanh toán THẬT** theo Mode of Payment
  của POS Profile: chuyển khoản = tiền SePay + thu bù chuyển khoản, tiền mặt = thu bù tiền mặt; tổng đúng bằng số cần thu (`rounded_total or
  grand_total`, qua `validate_full_payment`). Người tạo đơn phải còn ca mở. Phần dư → **"Chờ hoàn"** (không vào doanh thu / phiếu đóng ca).
- **Hoàn tiền** (`action="refund"`, `method` cash | bank, lý do, ghi chú):
  - Đơn nháp đang chờ → "Hoàn tiền + hủy": đơn chuyển Hủy (lý do "Hoàn tiền chuyển khoản"), số hoàn mặc định = đã nhận.
  - Đơn đã thanh toán / đã hủy còn "Chờ hoàn" (chuyển dư đã xác nhận, "Thanh toán trùng") → "Đã hoàn": số ≤ còn chờ hoàn.
  - Hoàn **tiền mặt** bắt buộc có ca đang mở của POS Profile; bản ghi gắn ca đó (két của ca đó bị trừ).
- **Ghi vết** (bản ghi trong `sepay_payment_log`, cấu trúc cố định có số phiên bản `"adj": 1`): loại (collect / refund), hình thức (cash / bank),
  Mode of Payment, số tiền, lý do, ghi chú, người, tên, giờ, POS Profile, ca (`pos_opening_entry`). Xác nhận / hoàn + hủy: mục `resolution`
  (người, giờ, lý do, số đã nhận, phần dư `excess`). Đọc an toàn: JSON lỗi / bản ghi sai cấu trúc → bỏ qua + Error Log (không hỏng màn hình,
  báo cáo). Chỉ ghi qua API: sửa tay `sepay_payment_log` trên Desk / REST bị chặn (`sepay.guard_payment_log`, hook `validate` +
  `before_update_after_submit`).
- **Trạng thái** (`payment_review_of(log, docstatus)`): `pending` (đơn nháp chờ xử lý) | `refund_due` ("Chờ hoàn" = Σ dư lúc xác nhận + Σ tiền
  thanh toán trùng + Σ tiền "hoàn + hủy" − Σ đã hoàn) | `done`.
- **/order** (web khách): đơn QR đang chờ xử lý → stage `checking` "Đang kiểm tra thanh toán", ẩn mã QR, chặn sinh QR lại, thông báo không chuyển
  thêm + gọi nhân viên (có số điện thoại quán nếu Branch có). Vẫn hiện trong "Đơn của tôi" kể cả quá 15 phút.

### 3f. Đóng ca và báo cáo ca với thu bù / hoàn tiền (2026-12-10) — `sepay/payment_adjust.py`

- Tiền mặt / chuyển khoản **dự kiến** của POS Closing Entry: ERPNext tính từ dòng thanh toán (`Sales Invoice Payment`) của hóa đơn đã submit trong
  ca, theo Mode of Payment, trừ tiền thối (`erpnext/.../pos_closing_entry.py` `get_payments`, `make_closing_entry_from_opening`). Thu bù đã là dòng
  thanh toán thật → tự đúng. Không bút toán mới, không đụng lõi ERPNext.
- **Hoàn tiền mặt** tại quầy (gắn ca): két ít hơn dự kiến đúng bằng số hoàn → **tiền mặt cần đếm = tiền mặt dự kiến − tổng hoàn tiền mặt của ca**;
  chênh lệch ERPNext hiện khi đóng ca phải bằng −(tổng hoàn tiền mặt) → "chưa giải thích" = 0. Hoàn chuyển khoản: không ảnh hưởng tiền mặt.
- **Dư chưa hoàn** ("Chờ hoàn"): liệt kê riêng, không tính doanh thu; đối soát sao kê ngân hàng: tiền về = chuyển khoản dự kiến + dư (chờ hoàn
  / đã hoàn chuyển khoản) + tiền đơn đang chờ xử lý.
- `payment_adjust.shift_adjustments(opening)` → hoàn / thu bù theo hình thức của ca + danh sách dư chờ hoàn phát sinh trong ca; chỉ quét đơn của
  POS Profile có dấu vết tiền cần xử lý và được sửa trong khung giờ ca. API `pos_api.get_shift_payment_adjustments` (thu ngân của ca, quản lý chi nhánh).
- **Màn đóng ca** (form POS Closing Entry, `public/js/pos_closing_entry.js`): dòng "Hoàn tiền mặt đã ghi nhận", "Tiền mặt cần đếm", "Chênh lệch
  chưa giải thích", hoàn chuyển khoản, thu bù, danh sách dư chưa hoàn.
- **Cảnh báo đóng ca** (không chặn; `order_cancel.closing_warnings` + `pos_shift_hooks._warn_closing`): danh sách đơn ngay trong hộp — đơn QR đang
  chờ (đã quá hạn, chưa hủy), đơn nháp chờ xử lý (đã nhận / cần), đơn "Chờ hoàn" / "Thanh toán trùng" (còn hoàn), và phần tiền mặt (cần đếm,
  chênh lệch chưa giải thích).
- **POS Shift Report**: cột Cash Refunds (manual), Cash to Count, Overpaid Awaiting Refund (cộng vào dòng Total / Group By).
- Kiểm: `mypos/selfcheck/payment_adjust_check.py` (một ca đầy đủ + đóng ca thật), `chaos_sepay.py` C14a–C14b, C16c, C18.

**Webhook KHÔNG tạo Payment Entry**: đặt lại `payments` của invoice (1 dòng, đúng số tiền)
rồi `save()` và `submit()` — dùng luồng `POS Invoice.payments` gốc của ERPNext.
Lỗi bất kỳ được bọc lại thành `"Lỗi xử lý webhook SePay: ..."` + `log_error`.

## 4. Kết quả test (Postman + ngrok, đã Pass)

- Invoice chuyển `status="Paid"`, `docstatus=1`, `payment_status="Đã thanh toán"`.
- `mode_of_payment` lấy đúng từ POS Invoice (không hardcode).
- Gọi lại webhook cùng `payment_code` → `{success: true, already_processed: true}`
  (không lỗi 417, không submit lại).

## 5. Điểm code chưa khớp tài liệu / chờ quyết định (chưa sửa code)

- ~~Webhook chưa xác thực API key~~ — đã sửa 2026-11-14 (§1), đã test Pass.
- ~~`payment_status` lệch giá trị (`generate_qr` ghi "Chưa thanh toán", Orders / Desk kiểm "Đang chờ")~~ — đã sửa 2026-11-25:
  `generate_qr` ghi "Đang chờ" → thẻ "Chờ QR" ở Orders + bước xác nhận khi hủy đơn đang chờ chuyển khoản (/pos, Desk) bắt đầu chạy.
- `update_sepay_payment_log()` còn trong file nhưng webhook không gọi (webhook tự ghi log).

## 6. Fixtures

- Custom Field `POS Invoice.payment_code`, `payment_status`, `transaction_ref`,
  `sepay_payment_log` nằm trong `fixtures/custom_field.json` (filter `dt = POS Invoice` trong `hooks.py`).

## 7. Chứng từ trả (0.5.0)

`_find_invoice_by_code` lọc `is_return = 0` (cả khớp chính xác lẫn dự phòng): chứng từ trả không bao giờ là đích webhook. Chứng từ trả không mang
`payment_code` / `transaction_ref` của đơn gốc (`order_return.build_return` xóa). Số tiền QR không đổi (`rounded_total or grand_total`).
