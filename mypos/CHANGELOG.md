# Changelog

Định dạng theo [Keep a Changelog](https://keepachangelog.com/vi/1.1.0/); số phiên bản theo [SemVer](https://semver.org/lang/vi/)
(trước 1.0.0: tăng số giữa khi có thay đổi phá vỡ tương thích).

## [Unreleased]

### Added
- **Hủy đơn "Đã làm" và tạo lại đơn trong một giao dịch, ghi hao hụt nguyên liệu (2026-12-25)** — cần `bench migrate` + build + restart; điền
  `Branch.waste_expense_account`. Thu ngân chủ ca / quản lý: đơn cũ chỉ bị hủy khi đơn mới tạo xong; tiền (kể cả giao dịch SePay), điểm đã đổi, thẻ bàn chuyển
  sang đơn mới, phần chênh thu / trả bằng tiền mặt. "Hủy không tạo lại" chỉ quản lý. Món đã pha xuất kho bằng Stock Entry Material Issue; hai đơn liên kết hai
  chiều (/pos, Desk, /order); bộ lọc "Hủy sau pha chế", "Lý do hủy"; tab "Đã hủy" (`docs/rules/cancel_prepared.md`).
- Selfcheck `cancel_prepared_check` (44 test).

### Changed
- **Lý do hủy đơn (2026-12-25)** — cần `bench migrate` + build + restart: hủy nháp / đơn "Chưa làm" còn 3 lý do Nhập sai đơn, Khách đổi ý, Khác (thay Đặt nhầm,
  Nhập sai đơn đã thanh toán, Khách không lấy); mọi đường hủy tay ghi vào "Lý do hủy" nên ô lọc ra cả đơn nháp / "Chưa làm" (`docs/rules/cancel_prepared.md` §6).
- **Bộ lọc danh sách POS Invoice trên Desk (2026-12-25)** — cần `bench migrate` + clear-cache: ô "Trạng thái pha chế" chỉ còn Chưa làm / Đã làm / Đã hoàn
  thành và không ra phiếu trả hàng; bỏ ô tích "Có tiền về sau khi hủy" (field ẩn, dữ liệu + thông báo quản lý giữ nguyên). Selfcheck
  `pos_invoice_filter_check` (45 test) (`docs/rules/pos_invoice_hooks.md` §2.1b).
- **"Trả đơn" (2026-12-25)**: đơn "Đã hoàn thành" và đơn "Đã làm" còn món pha chế không trả được món nào (trước: vẫn trả riêng món quầy); nút ẩn hẳn (`docs/rules/returns.md` §1).
- `cancel_paid_order` từ chối đơn "Đã làm" với mọi người, kể cả System Manager / Administrator (trước đây quản trị hủy được và nguyên liệu tự hoàn kho).

### Fixed
- "Đã làm" → "Không thực hiện được" → "Trả đơn" không còn hoàn lại nguyên liệu đã pha.

### Security
- **Cổng role cho 9 API (M1, 2026-12-23)** — cần restart: `get_pos_config`, `get_menu_items`, `get_status_board`, `get_status_board_orders` đòi role POS bất kỳ;
  `get_buzzers`, `search_customers`, `get_customer_loyalty`, `create_customer`, `preview_pricing` đòi thu ngân / quản lý (`docs/rules/roles.md` §8).

### Added
- Ba giới hạn theo IP của `/order` đổi được qua site_config, mặc định không đổi: `mypos_login_ip_limit` (10 / 10 phút), `mypos_order_ip_limit`
  (20 / 10 phút), `mypos_new_customer_ip_limit` (3 / giờ) (`docs/rules/order-qr.md` §3).
- `/pos`, `/order` nạp JS / CSS kèm `?v=<mã build>` (băm nội dung file, `mypos/asset_version.py`): build mới không bị cache cũ.
- `docs/deploy.md` §7: demo từ máy local qua Cloudflare Tunnel; §8: phương án Frappe Cloud.

### Fixed
- **Địa chỉ trong mã QR đặt món tự động theo môi trường (2026-12-19):** trước đây dùng `frappe.utils.get_url`, ở developer_mode bị nối cổng bench
  (`https://<ngrok>:8002/order/...` → điện thoại không vào được). Nay lấy từ request của người đang mở form (X-Forwarded-Proto + Host, cổng chỉ khi
  trình duyệt dùng), ghi đè tùy chọn `mypos_public_url`; tính lại mỗi lần xem / in, form hiện địa chỉ trong QR; localhost hiện ảnh QR nhưng khóa In, IP mạng riêng cảnh
  báo (`docs/deploy.md` §3, `docs/rules/order-qr.md` §1a). Không cần migrate; cần `bench --site <site> clear-cache` (JS form). In lại mã QR cũ.

### Added
- **Đóng QR đồng bộ màn khách (2026-12-15)** — cần `bench migrate` (giá trị mới "Đã đóng" của `POS Invoice.payment_status`) + `npm run build` +
  `bench build --app mypos` + restart: nút đóng QR ở Đơn hàng gọi `pos_api.close_qr` ("Đang chờ" -> "Đã đóng", giữ mã; màn khách `/pos/customer` tắt
  QR ngay qua realtime / poll); mở lại QR dùng lại mã; hủy đơn "Đã đóng" vẫn phải xác nhận; tiền về sau khi đóng: đơn còn nháp đủ tiền -> tự xác
  nhận, đơn đã thu tiền mặt -> "Thanh toán trùng" + Notification Log và toast cho thu ngân tạo đơn (`pos_api.get_payment_alerts`). Trước đây đóng QR chỉ
  ẩn modal trên POS, màn khách vẫn hiện QR (`docs/rules/customer_display.md` §2).
- **/order: lưu ảnh QR** — `customer_order_api.download_payment_qr` (server tự ghép URL ảnh VietQR theo dữ liệu đơn, chỉ đơn của phiên, file tải
  xuống tên = mã đơn); nút "Lưu ảnh QR" (Web Share / tải xuống / hướng dẫn nhấn giữ), chép nội dung chuyển khoản, ghi chú hạn QR
  (`docs/rules/order-qr.md` §8).
- Selfcheck `customer_display_qr_check`, `order_qr_download_check` (42 test).

### Pending
- Voucher đền bù khi pha nhầm và tồn kho topping / đường / đá: chưa làm, chờ khảo sát nghiệp vụ
  (`docs/rules/roles.md` §8, `docs/rules/options.md` §9c). Topping vẫn là phụ thu, không trừ kho.

### Removed
- **Rút gọn chuyển khoản dư / thiếu (2026-12-15)** — QR thanh toán là QR động (số tiền cố định khi quét), dư / thiếu hiếm xảy ra. Gỡ: nút "Đã thu bù",
  "Xác nhận", "Hoàn tiền + hủy", "Đã hoàn" và API `pos_api.resolve_payment_review`; trạng thái "Chờ hoàn", hình thức hoàn, nhật ký thu bù / hoàn trên đơn;
  tự xác nhận khi khách chuyển bù đủ; hoàn tiền mặt / tiền mặt cần đếm ở form POS Closing Entry, cảnh báo đóng ca và POS Shift Report (3 cột
  Cash Refunds / Cash to Count / Overpaid Awaiting Refund), API `pos_api.get_shift_payment_adjustments`, `sepay/payment_adjust.py`;
  selfcheck `payment_adjust_check` (thay bằng `payment_guard_check`).
- Giữ lớp bảo vệ: khớp tiền thì tự xác nhận; lệch → giữ nháp, ghi số thực nhận, cờ "Cần xử lý" ở màn Đơn hàng (không nút, xử lý tay ngoài hệ thống);
  webhook trùng chỉ ghi một lần; /order không hiện lại QR; khóa Thu tiền mặt ở server; đơn "Cần xử lý" hủy được khi xác nhận (`force`); đóng ca cảnh báo
  (`docs/rules/sepay.md` §3d). Dữ liệu cũ trong `sepay_payment_log` giữ nguyên (mục `"adj"` cũ bị bỏ qua). Cần restart + `npm run build` +
  `bench build --app mypos`.

### Changed
- Đóng ca song song nhiều chi nhánh gặp lỗi khóa `tabSeries` (MariaDB 1020): form POS Closing Entry báo "Hệ thống đang bận, vui lòng bấm đóng ca lại.";
  luồng đóng ca không đổi, ghi là rủi ro đã biết (`docs/rules/roles.md` §8 A5a). Cần `bench build --app mypos` + clear-cache.
- **Đợt sửa sau test "phá" (2026-12-10)** — cần `bench migrate` (MYPOS Buzzer) + restart + `npm run build` + `bench build --app mypos`:
  - Thẻ bàn: tên nội bộ `<chi nhánh>-<số>`, 2 chi nhánh dùng chung số bàn được (thẻ cũ giữ tên).
  - Tiền chuyển khoản cần xử lý: thêm "Tiền về sau hết hạn" (đơn QR quá 15 phút), "Thanh toán trùng" (đơn đã thanh toán), "Giá đơn lệch bảng giá",
    "Nội dung chuyển khoản có nhiều mã"; khóa Thu tiền mặt / Hủy đơn ở server khi còn tiền CK chờ xử lý; quản lý chi nhánh "Xác nhận" / "Hoàn tiền"
    ở màn Đơn hàng (`pos_api.resolve_payment_review`, ghi vết người / giờ / lý do / số nhận / số hoàn).
  - Webhook SePay: kiểm chữ ký với secret các Branch TRƯỚC khi tra đơn (403 chung, 1 Error Log, log cắt ngắn); khớp mã theo field `code` rồi tìm
    `POS-...` trong nội dung.
  - Giá: tạo / xem trước đơn chỉ với Price List của POS Profile và món thuộc menu chi nhánh; lúc thu tiền (tiền mặt / webhook / xác nhận) so giá từng
    dòng với bảng giá hiện tại, lệch thì chặn (tiếng Việt).
  - Mở ca thứ hai ở chi nhánh khác: thông báo tiếng Việt nêu chi nhánh đang giữ ca.
  - Thử lại có giãn cách khi xung đột khóa (tạo đơn, thu tiền mặt, đổi trạng thái pha chế); hết lượt báo tiếng Việt.
  - Bỏ thẻ HTML trong lý do hủy / kết thúc đơn / trả hàng / xử lý tiền CK; `/order` và `/pos` chặn số lượng nan / inf / quá lớn ("Số lượng không hợp lệ").
  - Thu ngân / quản lý chỉ xem cấu hình, thẻ bàn của chi nhánh được gán (`get_pos_config`, `get_buzzers` với `branch_name`).
  - Chuyển khoản thiếu / dư (thu bù và hoàn tiền LÀM TAY ngoài hệ thống, ghi nhận trong MYPOS): "Đã thu bù" (tiền mặt / chuyển khoản ngoài SePay,
    thành dòng thanh toán thật -> POS Closing Entry tự đúng), khách chuyển bù qua SePay đủ thì tự xác nhận, xác nhận đơn dư -> "Chờ hoàn", "Đã hoàn"
    (tiền mặt gắn ca / chuyển khoản), thu ngân chủ ca + quản lý đều làm được; màn đóng ca + POS Shift Report: hoàn tiền mặt, tiền mặt cần đếm, dư chờ
    hoàn; cảnh báo đóng ca có danh sách đơn; /order "Đang kiểm tra thanh toán" (ẩn QR); chặn sửa tay nhật ký thanh toán (`docs/rules/sepay.md` §3e–§3f).
  - Đổi điểm: tiền điểm ghi thành dòng "Đổi điểm" âm trong Taxes and Charges (tài khoản chi phí của Loyalty Program), không còn nằm trong
    `discount_amount` → sửa lỗi "Partial Payment" khi đơn vừa đổi điểm vừa có luật giảm hóa đơn. VAT tính trước khi trừ điểm (cần kế toán xác nhận nếu
    quán dùng VAT). Đơn cũ giữ cách ghi cũ (`docs/rules/options.md` §10b).
- **Webhook SePay — tiền về nhưng không tự xác nhận** (thay đổi hành vi, `docs/rules/sepay.md` §3d): đơn Draft mà ca của người tạo đã đóng → giữ nháp,
  gắn "Tiền về sau đóng ca" (không submit, không đổi owner); số tiền lệch (thiếu / dư) → giữ nháp, ghi số tiền thực nhận. Cả hai: ghi vào
  `sepay_payment_log`, Comment, báo quản lý, trả `needs_review` (trước: ném lỗi, SePay gửi lại, đơn không có dấu vết; đơn submit trong ca người khác
  thành mồ côi khi đóng ca). Job tự hủy bỏ qua các đơn này. Màn Đơn hàng hiện số tiền nhận (`payment_review`). Đóng ca: cảnh báo (không chặn) khi còn
  đơn QR quá hạn chưa hủy / đơn có tiền về cần xử lý. Nâng cấp: restart + `npm run build` + `bench build --app mypos` (không cần migrate).
- Selfcheck "phá" hệ thống `mypos/selfcheck/chaos_*.py` (4 nhóm: nhiều chi nhánh, QR khách, SePay, quyền & dữ liệu) + `chaos_common.py`; chạy riêng,
  không nằm trong `check_everything`.
- Chỉ dùng 3 role `POS CASHIER` / `POS KITCHEN` / `POS MANAGER`, không gán role ERPNext đính kèm; user POS MANAGER tick Allow Modules Stock, Buying,
  Accounting, MYPOS (`docs/rules/roles.md` §1, `docs/install.md`).
- MYPOS Menu / MYPOS Menu Item: bỏ quyền role `Manager`, `Sales User` khỏi DocPerm (JSON); `mypos/setup/roles.py::PERMS_DROP_ROLES` xóa 2 dòng Custom
  DocPerm tương ứng trên site cũ khi migrate (idempotent).
- **Mở ca trước, rồi mới tạo đơn** (thay đổi hành vi): `create_draft_order` không tự mở POS Opening Entry nữa (bỏ `_ensure_opening_entry`, thêm
  `_require_open_shift`). Chưa có ca của chính user trên POS Profile → lỗi "Chưa mở ca …" kèm hướng dẫn mở ca trên Desk; profile đang có ca của người
  khác → lỗi nêu tên + mã ca. Thu ngân nhập tiền đầu ca theo Mode of Payment khi mở ca (`docs/rules/roles.md` §2b).

- **Vòng đời đơn theo vai trò** (thay đổi hành vi, `docs/rules/roles.md` §2f): sửa tay trạng thái pha chế trên Desk / REST bị chặn (trừ System Manager /
  Administrator, có Comment); "Xử lý đơn": "Chưa làm" chỉ sang "Không thực hiện được", "Khách không nhận" chỉ từ "Đã làm", thu ngân chỉ đơn của ca mình;
  hủy nháp: người tạo / chủ ca, nháp ca cũ chỉ quản lý; thu ngân chỉ trả đơn của ca mình; 7 API kiểm chi nhánh của đơn; lý do hủy thêm "Nhập sai đơn đã thanh
  toán"; POS Invoice Merge Log: bỏ Create / Submit của CASHIER.

### Security
- `sepay.generate_qr_for_invoice` không còn `@frappe.whitelist` (trước đây mọi user đăng nhập gọi thẳng được); `pos_api.generate_qr` kiểm role + chi nhánh.
- Nút "Cancel" chuẩn của ERPNext trên POS Invoice đã thanh toán bị chặn ở server (`before_cancel`) cho mọi user.

### Added
- `pos_api.cancel_paid_order` + nút "Hủy đơn đã thanh toán" (màn Đơn hàng + Desk): POS MANAGER khi bếp "Chưa làm" + đơn của ca đang mở; System Manager /
  Administrator bỏ qua điều kiện; lý do bắt buộc, ghi `custom_cancel_reason` + Comment.
- Lệnh chỉ đọc `mypos.selfcheck.kitchen_anomalies.list_kitchen_anomalies` (đơn có trạng thái pha chế bất thường).
- Selfcheck `invoice_lifecycle_check` (gồm đóng ca thật bằng thu ngân / quản lý) → 39 test.
- Selfcheck chỉ đọc `menu_perm_check` → 38 test.

### Upgrade
- `bench --site <site> migrate` → `bench --site <site> clear-cache` → khởi động lại bench (roles.py đổi).
- Vòng đời đơn: `bench --site <site> migrate` (áp `PERMS_REVOKE` Merge Log) → `clear-cache` (`hooks.py` thêm `before_update_after_submit`,
  `before_cancel`) → `npm run build` + `bench build --app mypos` → khởi động lại bench. Không có patch schema.
- Mở ca trước khi bán: `npm run build` (trong `pos/`) → `bench build --app mypos` → khởi động lại bench. Không cần migrate. Sau nâng cấp, mỗi
  thu ngân / quản lý phải tự mở ca (POS Opening Entry) trước khi tạo đơn ở `/pos`.

## [0.5.0] — 2026-12-05

Luồng **trả đơn** ở màn Đơn hàng (/pos). Có **thay đổi hành vi** (chặn tạo chứng từ trả ngoài MYPOS) — đọc "Nâng cấp".

### Added
- Nút **"Trả đơn"** (thu ngân POS CASHIER + quản lý POS MANAGER / System Manager / Administrator; POS KITCHEN không) ở chi tiết đơn đã thanh toán: chọn dòng + số lượng, lý do bắt
  buộc, hiện "Hoàn tiền mặt X" do server tính, sinh POS Invoice trả chuẩn ERPNext (`is_return`, `return_against`, số âm), hoàn tồn kho (cả
  Product Bundle), trả nhiều lần không vượt số đã mua. Chỉ đơn của ca đang mở, chưa gộp; hoàn **chỉ tiền mặt** (Cash của POS Profile) kể cả
  đơn gốc trả QR. Dòng không pha chế luôn trả được; dòng pha chế chỉ khi "Chưa làm" / "Không thực hiện được". Đơn có hàng tặng / đổi điểm chỉ trả
  toàn bộ; giảm hóa đơn phân bổ theo tỷ lệ (lần trả cuối = đã thu − đã hoàn). Chống bấm lặp (request_id), khóa dòng chống tranh chấp với pha chế.
- Tab **"Đã trả"** ở màn Đơn hàng (ca hiện tại + Lịch sử): danh sách CHỨNG TỪ TRẢ (thẻ gọn: "Trả cho #đơn gốc" + tiền hoàn âm; số chứng từ +
  giờ), số đếm theo ca; chi tiết chứng từ (món, tiền hoàn, đơn tham chiếu mã ngắn bấm mở được, lý do, người thực hiện, In). Trả xong tự chuyển
  sang tab "Đã trả" và mở **PHIẾU TRẢ HÀNG** bắt buộc in như hóa đơn sau thanh toán; deep link `/pos/orders?ret=<chứng từ>`. Như hóa đơn thường,
  giao diện không hiện nhãn Đã in / Chưa in (cờ in vẫn lưu ở server).
- Đơn gốc (tab "Đã thanh toán"): huy hiệu "Đã trả một phần / Đã trả toàn bộ", số tiền đã hoàn, mỗi chứng từ trả một dòng "#… −X ›" bấm được.
- API: `pos_api.get_orders(status="returned")`, `get_orders_shift.returns`, `get_orders_summary.counts.returned`,
  `return_api.mark_return_printed`; Custom Field `custom_receipt_printed` / `_at` / `_by`.
- Custom Field POS Invoice: `custom_return_state`, `custom_returned_amount`, `custom_return_reason`, `custom_return_by`, `custom_return_at`,
  `custom_return_request_id`; trạng thái pha chế mới **"Đã trả hàng"**.
- POS Shift Report: cột **Returns** + **Returns Amount**, ô tóm tắt Returns.
- Selfcheck `return_order_check` (R1–R18) → 36 test.
- **Mua hàng cho POS MANAGER** (bổ sung sau tag v0.5.0, vẫn ghi vào 0.5.0 theo quyết định Van): quyền Purchase Order (S R W C Sub + **Cancel / Amend** —
  ngoại lệ duy nhất có Cancel) / Purchase Receipt / Purchase Invoice / Payment Entry (S R W C Sub), Stock Entry Type (S R), Supplier / Supplier Group /
  Buying Settings / Bank Account / Loyalty Point Entry (R); System Manager Read các DocType này (+ Report PO). Hook đầu phiếu theo chi nhánh
  (`purchase_hooks/branch_header.py`) và lọc Loyalty Point Entry theo POS Profile (`purchase_hooks/loyalty_perm.py`) (`docs/rules/roles.md` §10).
- Workspace MYPOS Manager / Admin: card **Purchasing** (Purchase Order, Purchase Receipt, Purchase Invoice, Payment Entry, Supplier), link
  **Loyalty Point Entry** (Menu & Promotions), report **Purchase Order Analysis** (card Reports, Custom Role POS MANAGER + System Manager).
- Workspace MYPOS Manager: link **Loyalty Program** (Menu & Promotions, trước Loyalty Point Entry) — Manager chỉ xem (Select + Read có sẵn, không
  Write / Create: chương trình áp toàn công ty).
- POS Shift Report: **dòng Total** cuối bảng ở mọi Group By (cộng cột số, Average tính lại = tổng bán / tổng số hóa đơn; khớp ô tóm tắt).
- POS Shift Report — **giờ làm**: cột Duration + **Hours** (giờ thập phân) + **Check** (Open / Long > 12 giờ / Zero < 1 phút / Overlap, chữ đỏ); ô tóm tắt
  **Total Hours** + **Open Shifts**; ca đang mở không cộng vào giờ chốt; nhóm + Total cộng hợp khoảng theo thu ngân (không cộng trùng); Group By
  Cashier = tổng giờ từng thu ngân trong kỳ. Hai cơ sở tiền có nhãn: **Sales (before returns)**, **Net Amount (after returns)**, **Average Sale
  (before returns)**.
- Selfcheck `purchase_access_check` (P1–P9) → 37 test; `pos_shift_report_check` S7 (dòng Total); `report_access_check` thêm Purchase Order Analysis.

### Changed
- **Chứng từ trả POS Invoice chỉ tạo được qua MYPOS**: Desk "Create > Return" bị gỡ; REST / `make_sales_return` + insert / import bị chặn ở
  validate cho MỌI người (kể cả System Manager).
- Đơn đã trả một phần (status ERPNext "Credit Note Issued") vẫn hiện ở Đơn hàng / Pha chế / TV / hàng chờ thu ngân / chặn đóng ca như đơn Paid,
  với số lượng còn lại.
- POS Shift Report: Total Amount và Cash là số ròng sau trả; Average Invoice Value = doanh số bán / số hóa đơn bán.
- `set_kitchen_status`, `resolve_open_order` khóa dòng đơn (FOR UPDATE) trước khi đọc.
- Webhook SePay bỏ qua chứng từ trả khi tìm đơn theo mã thanh toán.
- POS Shift Report: ô Cashier thành Autocomplete ("Tên (email)", chỉ thu ngân của chi nhánh được xem); cột Cashier kiểu Data — sửa lỗi Manager
  "does not have doctype access via role permission for document User" khi lọc Cashier (không cấp Read User). Cột "Total Amount" đổi nhãn thành
  "Net Amount (after returns)", "Average Invoice Value" thành "Average Sale (before returns)".
- Selfcheck `pos_shift_report_check` dọn được phiếu đóng ca thử (trước đây mỗi lần chạy sót ~5 bản ghi ZZTEST).
- Chứng từ mua / Payment Entry / Stock Entry của user bị User Permission giới hạn: BẮT BUỘC Kho / Cost Center ở đầu phiếu (tự điền khi xác định được);
  dòng hàng mang Cost Center mặc định công ty được đổi sang Cost Center đầu phiếu.

### Upgrade
- `bench --site <site> migrate` (Custom Field mới, lựa chọn "Đã trả hàng"), `bench --site <site> clear-cache`, `cd apps/mypos/pos && npm run build`,
  `bench build --app mypos`, `bench restart`.
- POS Profile phải có Mode of Payment loại **Cash** trong bảng Payments để trả đơn.
- Quy trình trả hàng trên Desk (Create > Return) không còn dùng được: trả tại màn Đơn hàng; đơn đã đóng ca xử lý ngoài MYPOS (kế toán).
- Mua hàng (bổ sung): `migrate` (PERMS, Custom Role Purchase Order Analysis, workspace), `clear-cache`, `bench build --app mypos` (formatter POS Shift
  Report), `restart` (hooks mới). User Permission cho Manager theo `docs/rules/roles.md` §10 (seed s26 trên DEV). Tag `v0.5.0` đã phát hành trước
  phần này — không chứa phần mua hàng.

## [0.4.0] — 2026-12-04

Báo cáo cho quản lý theo chi nhánh (card Reports, POS Shift Report), siết quyền của Manager, sửa tên hàng tặng. Có **thay đổi hành vi về quyền** —
đọc "Nâng cấp" trước khi cập nhật.

### Added
- Card **Reports** ở workspace MYPOS Manager và MYPOS Admin: POS Shift Report, POS Register, Stock Ledger, Stock Projected Qty, General Ledger,
  Gross Profit. Manager thấy dữ liệu của chi nhánh mình (User Permission), Admin / System Manager thấy mọi chi nhánh; Cashier / Kitchen không có
  card và không mở được (kể cả gõ URL). Quyền mở report chuẩn bằng **Custom Role** (`mypos/setup/report_access.py`), không sửa bản ghi Report chuẩn.
- **Stock Projected Qty giới hạn theo kho** cho Manager: report bọc `Branch Stock Projected Qty` (hiển thị "Stock Projected Qty") — cùng bộ lọc /
  cột / số liệu với report chuẩn (gọi `execute` gốc), kho ép theo User Permission; report chuẩn (không lọc chi nhánh) chỉ cho Admin.
- **POS Shift Report** (module MYPOS): mỗi dòng một ca — Opening / Closing Entry (mở được), POS Profile, Branch, Cashier, giờ mở / đóng
  (ca mở: "Open"), thời lượng, số hóa đơn, số đơn hủy, Total Amount (grand_total), Cash (trừ tiền thối), Bank / QR, giá trị trung bình; biểu đồ
  số hóa đơn theo giờ (posting_time), giờ cao điểm theo số hóa đơn và doanh thu. Gắn hóa đơn vào ca đúng như ERPNext đóng ca.
  Bộ lọc **Group By** (Shift mặc định / Day / Cashier / POS Profile / Branch) cộng dồn theo nhóm; ô Cashier chỉ gợi ý thu ngân chi nhánh được xem.
- `PERMS` mới cho POS MANAGER (thay quyền của 4 role ERPNext đã bỏ): GL Entry, Stock Ledger Entry (Read, Report); Sales Invoice / Item /
  POS Opening Entry (+Report); Pricing Rule / Promotional Scheme (S R W C); Company, Currency, Warehouse, Price List, Mode of Payment, Cost Center,
  Item Group, UOM, Brand, Customer Group, Territory, Loyalty Program, Item Tax Template (S R); POS Settings, Stock Settings, Product Bundle, Bin (R);
  Stock Entry / Stock Reconciliation (S R W C Sub); User (chỉ Select, không Read — ô Cashier của POS Shift Report). System Manager: Read + Report trên POS Invoice, Sales Invoice, Stock Ledger Entry, GL Entry,
  Item, POS Opening Entry.
- Selfcheck `report_access_check`, `pos_shift_report_check`, `gift_name_check` (tự dựng dữ liệu thử, tự dọn) → 34 test.

### Changed
- **Manager chỉ còn role POS MANAGER**: bỏ `Auditor`, `Sales User`, `Sales Manager`, `Stock User` (trước đây cộng thêm ~137 report và quyền trên
  ~130 DocType). Code KHÔNG tự gỡ role khỏi user (xem Nâng cấp).
- Giới hạn chi nhánh của Manager nhờ **User Permission** (bảng `docs/rules/roles.md` §1). General Ledger của Manager là sổ theo chi nhánh (không có
  dòng tài khoản dùng chung như Debtors).

### Fixed
- **Khuyến mãi giảm trên cả hóa đơn** (Pricing Rule `apply_on = Transaction`, vd. "hóa đơn từ 150.000 giảm 5%"): trước đây xem trước / giỏ /
  màn khách / `/order` không giảm, chỉ khi lưu đơn ERPNext mới giảm và mypos hiện phần giảm thành "Đổi điểm". Nay tính ngay từ xem trước bằng
  chính hàm ERPNext (`apply_transaction_discount`, một nơi cho preview, tạo đơn và mọi lần lưu), hiện dòng "Giảm hóa đơn (5% · <luật>)" tách
  khỏi đổi điểm; đổi điểm cộng thêm (không còn bị luật ghi đè làm khách mất điểm mà không được giảm). Số tiền mã QR SePay = `rounded_total or
  grand_total` (khớp thu tiền mặt / webhook).
- Dòng **hàng tặng** của khuyến mãi (Pricing Rule tặng hàng) hiện **tên món** thay vì mã; món có size hiện "<tên món gốc> · <size>" — giỏ `/pos`,
  `/order`, chi tiết đơn, màn Pha chế, màn khách, hóa đơn in, "Đơn của tôi".

### Nâng cấp
1. `bench --site <site> migrate` (card Reports, 2 report mới, Custom Role, quyền) → `bench --site <site> clear-cache`.
2. Frontend đổi (hàng tặng): `cd apps/mypos/pos && npm run build`, rồi `bench build --app mypos`.
3. Khởi động lại bench (`bench restart` hoặc dừng / chạy lại `bench start`).
4. Với MỖI Manager thật: gỡ 4 role `Auditor`, `Sales User`, `Sales Manager`, `Stock User`; tạo User Permission theo `docs/rules/roles.md` §1
   (Branch, POS Profile; Warehouse cho Bin / Stock Ledger Entry / Stock Entry / Stock Reconciliation; Account 6 tài khoản chi nhánh cho GL Entry;
   Cost Center cho GL Entry + Sales Invoice). Site dev có seed: `tools/seed` s24 + s26 (`--stage 3 --only s24_staff_user,s26_user_permission`).
5. `bench --site <site> execute mypos.selfcheck.check_everything.check_everything` — `report_access_check` R5 liệt kê Manager thiếu User Permission.

## [0.3.1] — 2026-11-30

Điều hướng Desk theo Frappe 16.61. Không đổi DocType, quyền, API, frontend.

### Added
- Dock "mypos" (`mypos/dock/mypos/mypos.json`): nút MYPOS trên rail trái Desk Frappe 16.61, một dòng Sidebar "MYPOS"; lọc theo role
  ở 4 mục Workspace của Sidebar (Cashier chỉ thấy Cashier, Kitchen chỉ Kitchen, Manager chỉ Manager, System Manager / Administrator đủ 4).
- Selfcheck `dock_check` (record Dock khớp file, rail + Sidebar theo từng role bằng user tạm).

### Removed
- `mypos/desktop_icon/*.json` + `desktop_icon_check`: Desktop Icon chỉ nạp ở chế độ lưới icon (đang bị Frappe loại bỏ). Site từng bật lưới
  icon: `bench migrate` tự xóa Desktop Icon standard của app khi file không còn (`remove_orphan_entities`) — không cần patch.

### Upgrade
- `bench --site <site> migrate` → `bench --site <site> clear-cache` → khởi động lại bench (hooks.py đổi comment).
- Bench cũ: xóa tay thư mục `apps/mypos/mypos/desktop_icon/` (copy file không xóa file cũ).

## [0.3.0] — 2026-11-29

Tính năng mới: tồn kho trên `/pos`, chặn bán vượt tồn, cờ "Gửi pha chế". Có **thay đổi hành vi** — đọc trước khi nâng cấp.

### Thay đổi hành vi
- **Chặn bán vượt tồn khả dụng** khi tạo đơn ở `/pos` và `/order` (server, khóa Bin trong cùng giao dịch: hai thu ngân cùng bán món cuối
  chỉ một đơn thành công). Tồn khả dụng = tồn sổ − giữ chỗ (Stock Reservation) − đã bán chưa gộp − **đơn nháp đang giữ chỗ**. Chặn độc lập
  với Stock Settings → Allow Negative Stock; chỉ món có `Item.allow_negative_stock = 1` không bị chặn. Kho luôn là kho của POS Profile
  (API không còn nhận `warehouse` từ client).
- Đơn nháp giữ chỗ tồn từ lúc tạo; hủy (tay / tự hủy) trả lại.
- **Màn Pha chế lọc theo cờ "Gửi pha chế"** của dòng MYPOS Menu: chỉ món cờ 1 hiện / in tem ly / phiếu pha chế; món cờ 0 ghi "Lấy tại quầy".
  Đơn chỉ gồm món cờ 0 chuyển thẳng "Đã làm" khi thanh toán (cột Sẵn sàng ở `/pos/status`), pha chế không thấy.
- **Món cũ mặc định "Gửi pha chế" = 1** (migrate thêm cột mặc định 1) → hành vi cũ giữ nguyên cho tới khi quản lý bỏ chọn trên menu.
- Thu tiền mặt khi tồn đã bị trừ ngoài POS → lỗi tiếng Việt "Không đủ hàng để thanh toán…". Webhook SePay trong trường hợp này: không submit,
  đơn giữ Draft, ghi nhận để quản lý xử lý (`needs_review`, Notification Log).

### Thêm
- `/pos`: số tồn khả dụng (xanh; 0 đỏ + thẻ mờ) cho món quản lý tồn; món có Product Bundle hiện số ly tối đa theo định mức ở bước chọn size,
  hết thì "Hết: <nguyên liệu>". Giỏ: "+" dừng ở mức tồn, nhập tay vượt tự hạ + thông báo. Cập nhật theo phiên bản thay đổi + realtime.
- `/order`: "Hết hàng" (không hiện số).
- Tạo đơn (`/pos`, `/order`) tự chạy lại tối đa 3 lần khi MariaDB báo xung đột khóa (lỗi 1020 / deadlock) thay vì báo lỗi kỹ thuật.
- Field `MYPOS Menu Item.send_to_kitchen` ("Gửi pha chế"), Custom Field `POS Invoice Item.custom_send_to_kitchen`.
- Nhập / xuất kho (Stock Ledger Entry) tăng phiên bản thay đổi của POS Profile dùng kho đó → số tồn trên `/pos` cập nhật ngay.
- API `pos_api.get_stock_availability`. Selfcheck: `stock_paid_check`, `stock_draft_hold_check`, `stock_oversell_check`,
  `kitchen_flag_check`, `kitchen_mixed_check`, `bundle_capacity_check` (tổng 31 test). Quy tắc: `docs/rules/stock.md`.

### Nâng cấp từ 0.2.x
1. Cập nhật code trong `apps/mypos`.
2. `bench --site <site> migrate` — thêm "Gửi pha chế" (MYPOS Menu Item) + Custom Field dòng hóa đơn (mặc định 1).
3. `cd apps/mypos/pos && npm run build` (không thêm package; site mới: `npm install` trước).
4. `bench build --app mypos`.
5. Khởi động lại bench (`bench restart` hoặc dừng / chạy lại `bench start`) — đổi Python + hooks (doc_events Stock Ledger Entry).
6. Desk → MYPOS Menu: bỏ chọn "Gửi pha chế" cho món giao tại quầy (bánh, nước đóng chai...).
7. Kiểm tồn đầu kỳ của món quản lý tồn (món tồn 0 sẽ không bán được). Không bật Stock Settings → Allow Negative Stock.
8. `bench --site <site> execute mypos.selfcheck.check_everything.check_everything` → 31 test.

## [0.2.0] — 2026-11-28

Bản sửa **bảo mật** và thay đổi hành vi. Đọc mục "Nâng cấp từ 0.1.x" trước khi cập nhật.

### Bảo mật
- Webhook SePay (`mypos.mypos.doctype.sepay.sepay.sepay_webhook`) chỉ nhận request có chữ ký **HMAC-SHA256** của SePay
  (`X-SePay-Signature: sha256=<hex>` + `X-SePay-Timestamp`, ký trên `"{timestamp}." + raw body`), so bằng secret của chi nhánh của đơn
  (`Branch.sepay_webhook_secret`). Từ chối: thiếu / sai chữ ký, timestamp lệch quá 300 giây, body bị sửa, gửi lại đúng request đã xử lý
  (chống phát lại), mọi cách xác thực khác. Không nâng quyền user khi xác thực.
- Xóa field cũ của Branch dùng cho xác thực webhook trước đây, cùng giá trị đã lưu (patch `v1_remove_sepay_api_key`, chạy khi migrate).

### Thay đổi hành vi
- Mode of Payment **chỉ** lấy từ bảng Payments của POS Profile (dòng Default trước, rồi thứ tự dòng): thu tiền mặt = mode loại Cash,
  QR / webhook / `/order` = mode loại Bank của profile. Profile thiếu mode cần dùng → báo lỗi rõ (trước đây lấy mode bất kỳ của công ty).
- Màn `/pos`: `get_menu_items` mặc định chỉ trả MYPOS Menu theo Price List bán của POS Profile (trước đây gộp menu mọi Price List → món
  trùng khi có nhiều chi nhánh).
- `/order` yêu cầu Branch có secret webhook HMAC (thiếu → "chưa bật thanh toán chuyển khoản").

### Thêm
- Logo MYPOS mới (đỏ / trắng).
- Selfcheck: `payment_mode_check`, `sepay_hmac_check`, `remove_api_key_patch_check` (tổng 25 test, `docs/testing.md`).

### Nâng cấp từ 0.1.x
1. Cập nhật code (`git pull` trong `apps/mypos`), `cd apps/mypos/pos && npm install && npm run build`, `bench build --app mypos`.
2. `bench --site <site> migrate` — tạo field "Secret webhook SePay (HMAC)" trên Branch, xóa field cũ (giá trị cũ bị xóa, không khôi phục).
3. SePay (my.sepay.vn → Webhooks): sửa webhook, bước **Bảo mật** chọn **HMAC-SHA256**, tạo Secret Key, copy ngay.
4. ERPNext → từng Branch dùng SePay → dán vào "Secret webhook SePay (HMAC)" → Save.
5. POS Profile: bảng Payments có 1 mode Cash (Default) + 1 mode Bank (có tài khoản) nếu dùng QR / `/order`.
6. Khởi động lại bench; chạy `bench --site <site> execute mypos.selfcheck.check_everything.check_everything`.
7. Đồng hồ server phải đúng (NTP): lệch quá 5 phút → mọi webhook bị từ chối.

Giữa bước 2 và bước 4, webhook SePay bị từ chối (403) — làm liền mạch, ngoài giờ bán nếu có thể. Chi tiết: `docs/rules/sepay.md` §1.

## [0.1.0] — 2026-11-27

Phát hành công khai đầu tiên: POS F&B (white-label) trên Frappe / ERPNext 16.61 — `/pos` (bán, đơn hàng, pha chế), `/order` (đặt món QR),
màn khách `/pos/customer`, màn theo dõi đơn `/pos/status`, SePay VietQR, Sidebar / màn Apps theo role.
