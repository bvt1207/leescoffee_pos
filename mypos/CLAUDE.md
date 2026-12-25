# CLAUDE.md — app MYPOS

Đọc trước khi sửa code trong repo này.

- Sản phẩm: POS F&B dùng chung (white-label) trên ERPNext v16. **Không hardcode** tên quán, logo, màu thương hiệu: mọi thông tin
  thương hiệu đọc từ `Branch` (chi nhánh của `POS Profile.branch`).
- Kiến trúc, cấu trúc thư mục, mục lục quy tắc: [docs/README.md](docs/README.md).
- Quy ước code (tên DocType / field, module `MYPOS`, checklist DocType JSON, hook, import path `mypos.mypos.*`): [docs/code-standards.md](docs/code-standards.md).
- Quy tắc nghiệp vụ từng phần: `docs/rules/*.md` — đọc file tương ứng trước khi sửa phần đó.
- Cài / cấu hình: [docs/install.md](docs/install.md); triển khai: [docs/deploy.md](docs/deploy.md); script tự kiểm: [docs/testing.md](docs/testing.md).

Nguyên tắc không được vi phạm:

1. Giữ nguyên DocType lõi ERPNext; giao dịch là `POS Invoice`. Chỉ mở rộng bằng DocType `MYPOS *` (module `MYPOS`) hoặc Custom Field
   trên DocType chuẩn (khai báo trong `fixtures` của `hooks.py`, file trong `mypos/fixtures/`).
2. Trạng thái pha chế ở `custom_kitchen_status`, chỉ đặt khi `POS Invoice.status == "Paid"`; không đụng field `status` gốc.
3. Quyền của 3 role MYPOS: CHỈ ở `mypos/setup/roles.py` (`PERMS`), không dùng fixture Custom DocPerm.
4. Code ghi `POS Invoice` bằng `set_value` / SQL phải gọi `change_feed.bump(pos_profile)` (`docs/rules/realtime.md`).
5. Thay đổi cần chạy trên site đang có dữ liệu → viết patch mới trong `mypos/patches/` + `patches.txt`; thiết lập cho site cài mới →
   `mypos/setup/install.py` (`install-app` không chạy patch).
6. Không commit secret (API key SePay, `site_config.json`), không commit output build (`mypos/public/pos`, `mypos/public/order`).
7. Desk dùng màn **Apps** (mặc định Frappe 16.61): ô MYPOS qua hook `add_to_apps_screen` (không khai `route`; điểm đến = mục đầu tiên của
   Sidebar "MYPOS" sau lọc quyền, Sidebar xếp Admin, Manager, Cashier, Kitchen). Rail trái: Dock `mypos/dock/mypos/mypos.json` MỘT dòng
   Sidebar "MYPOS"; lọc role chỉ ở mục Workspace của Sidebar (mục DocType / URL không lọc role → không đưa vào Sidebar). Không dùng Desktop Icon.

## Trạng thái (2026-12-05, bản 0.5.0)

- Chạy trên frappe / erpnext **16.61.0** (yêu cầu `>=16.50, <17`, không cần HRMS). Bộ selfcheck **36 test PASS** (bản 0.5.0, Van báo Pass 2026-12-05; 34 bản 0.4.0 ngày 2026-12-04; 31/31 bản 0.3.0 ngày 2026-11-29; bản 0.3.1 Van báo Pass 2026-11-30; trước 25/25, 23/23, 22/22) trên site mới
  (`mypos.selfcheck.check_everything.check_everything`), gồm 16 test ghi dữ liệu chạy trên "quán thử" `ZZTEST-*` tự dựng / tự dọn.
- Sửa cho ERPNext 16.61: giữ CTKM theo tổng qty mỗi mã khi lưu đơn bằng hook
  `validate` của POS Invoice (`docs/rules/options.md` §7).
- 2026-11-28: Mode of Payment CHỈ lấy từ bảng Payments của POS Profile (Default trước, rồi thứ tự dòng; tiền mặt = mode Cash,
  QR / webhook / `/order` = mode Bank của profile; thiếu -> lỗi rõ); `get_menu_items` mặc định theo Price List bán của profile
  (`docs/rules/pos_profile.md` §1b, `docs/rules/menu.md` §6).
- 2026-11-28 (0.2.0): webhook SePay chỉ nhận chữ ký **HMAC-SHA256** (`X-SePay-Signature` / `X-SePay-Timestamp`, secret ở
  `Branch.sepay_webhook_secret`), chống phát lại; field SePay cũ đã xóa (patch `v1_remove_sepay_api_key`); thêm `sepay_hmac_check`,
  `remove_api_key_patch_check` → 25 test (`docs/rules/sepay.md` §1, `CHANGELOG.md`). Nâng cấp: migrate + điền secret + đổi webhook SePay.
- 2026-11-29 (0.3.0): tồn khả dụng trên `/pos` (kho của POS Profile; món bundle = số ly tối đa theo định mức), chặn bán vượt tồn ở server
  (khóa Bin, độc lập Allow Negative Stock), đơn nháp giữ chỗ; cờ "Gửi pha chế" trên dòng MYPOS Menu (đơn không có món pha chế → "Đã làm"
  ngay); 6 selfcheck mới → 31 test (`docs/rules/stock.md`, `CHANGELOG.md`). Nâng cấp: migrate + npm run build + bench build + restart.
- 2026-11-30 (0.3.1): Dock "mypos" (rail trái Desk Frappe 16.61, một dòng Sidebar MYPOS); bỏ 4 Desktop Icon + `desktop_icon_check`,
  thêm `dock_check` (vẫn 31 test; `docs/rules/workspace.md` §2). Đã test Pass trên bench DEV (2026-11-30). Nâng cấp: migrate + clear-cache; bench cũ xóa tay `apps/mypos/mypos/desktop_icon/`.
- 2026-12-04 (sửa lỗi, không đổi phiên bản): dòng hàng tặng hiện tên món (biến thể "<món gốc> · <size>") thay vì mã, ở mọi màn (`pos_api._gift_names`,
  `docs/rules/options.md` §7); thêm `gift_name_check` → 32 test. Van báo Pass. Nâng cấp: `npm run build` + `bench build --app mypos` + restart.
- 2026-12-04 (0.4.0, Van báo Pass trên bench DEV, gồm 34 selfcheck): POS Shift Report + card Reports (6 report) cho Manager / Admin, Custom Role + PERMS, report bọc Branch Stock Projected Qty (hiển thị "Stock Projected Qty"), Manager chỉ
  POS MANAGER + User Permission theo chi nhánh (`docs/rules/reports.md`, `roles.md` §1); `report_access_check`, `pos_shift_report_check` → 34 test.
- 2026-12-05 (vẫn 0.4.0, sau tag): POS Shift Report Group By + ô Cashier theo chi nhánh; POS MANAGER chỉ Select trên User; setup quyền không còn tự
  bật Read cho dòng mới (`PERMS_REVOKE` tắt Read POS MANAGER / User). Van báo Pass. Cùng ngày: khuyến mãi giảm trên cả hóa đơn tính từ xem trước
  (`docs/rules/options.md` §10). Ranh giới 0.4.0 = commit `cd20895`.
- 2026-12-05 (0.5.0, Van báo Pass): **trả đơn** ở màn Đơn hàng — POS CASHIER + quản lý (POS KITCHEN không), chỉ ca đang mở, hoàn CHỈ tiền mặt, theo dòng
  (món pha chế chỉ khi Chưa làm / Không thực hiện được), hàng tặng / đổi điểm chỉ trả toàn bộ, chặn chứng từ trả ngoài MYPOS; tab **"Đã trả"** (chứng từ trả),
  phiếu trả bắt buộc in như hóa đơn; POS Shift Report cột Returns; `return_order_check` → 36 test (`docs/rules/returns.md`, `CHANGELOG.md`).
  Nâng cấp: migrate + clear-cache + npm run build + bench build + restart; POS Profile phải có mode Cash.
- 2026-12-05 (vẫn 0.5.0, sau tag v0.5.0, Van báo Pass; 37 test PASS): POS MANAGER mua hàng (PO có Cancel / Amend — ngoại lệ duy nhất; PR / PI / Payment Entry), hook đầu phiếu
  Kho / Cost Center theo chi nhánh, Loyalty Point Entry lọc theo POS Profile, card Purchasing + Purchase Order Analysis, dòng Total POS Shift Report;
  `purchase_access_check` → 37 test (`docs/rules/roles.md` §10, `reports.md` §7). User Permission Manager mở rộng (seed s26).
  Cùng ngày: POS Shift Report ô Cashier Autocomplete (sửa lỗi quyền User của Manager), hai cơ sở tiền có nhãn, giờ làm Duration / Hours / Check
  (ca mở không cộng, Long > 12h, Zero < 1 phút, Overlap, hợp khoảng theo thu ngân) (`reports.md` §5, §8 giờ pha chế — chưa làm).
  Cùng ngày (Van báo Pass): workspace MYPOS Manager có Loyalty Program — Manager chỉ xem (S R sẵn có, không W / C), `purchase_access_check` P10.
- 2026-12-06 (vẫn 0.5.0): chỉ dùng 3 role POS, không role đính kèm; POS MANAGER tick Allow Modules Stock, Buying, Accounting, MYPOS (`docs/rules/roles.md` §1).
  MYPOS Menu / Menu Item bỏ quyền role `Manager`, `Sales User` (JSON + `PERMS_DROP_ROLES` xóa dòng Custom DocPerm khi migrate); `menu_perm_check` → 38 test.
  Nâng cấp: migrate + clear-cache. Van báo Pass 38/38 (2026-12-06).
- 2026-12-07 (vẫn 0.5.0, Van báo Pass): **mở ca trước, rồi mới tạo đơn** — `create_draft_order` không tự mở ca nữa (`pos_api._require_open_shift`,
  chỉ đọc); thu ngân mở ca trên Desk, nhập tiền đầu ca theo Mode of Payment; ca theo user (quản lý không bán trong ca thu ngân). Ca mở từ ngày
  trước: app không ràng buộc thêm, ERPNext 16.61 tự chặn ("Outdated"). Form mở / đóng ca trong `/pos`: tồn đọng (`docs/rules/roles.md` §2b).
  Selfcheck vẫn 38 test (thêm mục trong `shift_owner_check`, `payment_mode_check`). Nâng cấp: `npm run build` + `bench build --app mypos` + restart.
- 2026-12-07 (vẫn 0.5.0, Van báo Pass / duyệt; selfcheck 39/39 PASS trên bench DEV, `33a22e9`): **vòng đời đơn theo vai trò** (`docs/rules/roles.md` §2f, quy tắc ở
  `pos_invoice_hooks/order_rules.py`): trạng thái pha chế chỉ đổi qua API (sửa tay Desk / REST bị chặn, System Manager / Administrator sửa được + Comment);
  kết thúc đơn dở theo trạng thái (Chưa làm → chỉ Không thực hiện được), thu ngân chỉ đơn ca mình; hủy nháp: người tạo / chủ ca, ca cũ chỉ quản lý;
  hủy đơn đã thanh toán chỉ qua `cancel_paid_order` (POS MANAGER khi Chưa làm + ca đang mở; quản trị bỏ qua điều kiện; lý do bắt buộc; Cancel chuẩn bị
  chặn); trả hàng chỉ chủ ca + quản lý; phạm vi chi nhánh cho 7 API; `sepay.generate_qr_for_invoice` bỏ whitelist; bỏ Create / Submit POS Invoice Merge
  Log của CASHIER (đã kiểm bằng đóng ca thật). `invoice_lifecycle_check` → 39 test. Nâng cấp: migrate + clear-cache + `npm run build` + `bench build --app mypos` + restart.
- 2026-12-10 (vẫn 0.5.0): **đợt sửa sau test "phá"** (`mypos/selfcheck/chaos_*.py`, chạy riêng; `docs/testing.md` §1b): webhook SePay kiểm chữ ký với secret
  các Branch TRƯỚC khi tra đơn, khớp mã theo `code` rồi tìm `POS-...` trong nội dung; tiền về không tự xác nhận (sau đóng ca / sau hết hạn QR / lệch số tiền /
  giá lệch / thanh toán trùng / nhiều mã) → giữ nháp, ghi lên đơn, báo quản lý, khóa Thu tiền mặt / Hủy ở server; quản lý chi nhánh "Xác nhận" / "Hoàn tiền"
  ở màn Đơn hàng (`pos_api.resolve_payment_review` — đã gỡ 2026-12-15, `docs/rules/sepay.md` §3d); giá phía server (Price List của profile, món thuộc menu, so giá lúc thu
  tiền); thẻ bàn tên nội bộ `<chi nhánh>-<số>` (cần migrate); mở ca thứ hai báo tiếng Việt; thử lại có giãn cách khi xung đột khóa; bỏ thẻ HTML trong lý do;
  chặn số lượng nan / inf; thu ngân / quản lý chỉ xem cấu hình, thẻ bàn chi nhánh mình. Không làm đợt này (rủi ro đã biết, `docs/rules/roles.md` §8): M1 cổng
  role API, M2 đơn trùng /order, H2 tạo POS Invoice qua REST. Đóng ca song song nhiều chi nhánh lỗi khóa `tabSeries`: rủi ro đã biết, chấp nhận (form đóng ca báo tiếng Việt "Hệ thống đang bận, vui lòng bấm đóng ca lại."; `docs/rules/roles.md` §8 A5a).
  Cùng ngày: đổi điểm = dòng "Đổi điểm" âm (TK chi phí Loyalty Program, VAT trước khi trừ điểm; `docs/rules/options.md` §10b); chuyển khoản thiếu / dư:
  thu bù / hoàn tiền LÀM TAY rồi ghi nhận (thu ngân chủ ca + quản lý), thu bù thành dòng thanh toán thật, "Chờ hoàn", màn đóng ca + POS Shift Report
  hiện hoàn tiền mặt / tiền mặt cần đếm / dư chờ hoàn; `payment_adjust_check` → 40 test. **Đã gỡ 2026-12-15** (dòng dưới).
- 2026-12-15 (vẫn 0.5.0): **rút gọn chuyển khoản dư / thiếu** — QR thanh toán là QR động (số tiền cố định khi quét) nên dư / thiếu hiếm xảy ra. Đã gỡ:
  "Đã thu bù", "Xác nhận", "Hoàn tiền + hủy", "Đã hoàn" (`pos_api.resolve_payment_review`), "Chờ hoàn", nhật ký thu bù / hoàn, tự xác nhận khi chuyển bù đủ,
  phần hoàn tiền mặt / tiền cần đếm ở màn đóng ca + POS Shift Report (`get_shift_payment_adjustments`, `sepay/payment_adjust.py`). Giữ: khớp tiền thì tự
  xác nhận; lệch / bất thường → giữ nháp, ghi số thực nhận, cờ "Cần xử lý" (không nút, xử lý tay ngoài hệ thống); chống ghi trùng theo `transaction_id`;
  /order không hiện lại QR; khóa Thu tiền mặt ở server; Hủy cần xác nhận; đóng ca cảnh báo (`docs/rules/sepay.md` §3d). `payment_adjust_check` →
  `payment_guard_check` (vẫn 40 test). Nâng cấp: restart + `npm run build` + `bench build --app mypos`; bench cũ xóa tay `mypos/mypos/doctype/sepay/payment_adjust.py`,
  `mypos/selfcheck/payment_adjust_check.py`.
- 2026-12-15 (vẫn 0.5.0): **đóng QR đồng bộ màn khách** (`pos_api.close_qr`, `payment_status` "Đã đóng" — cần migrate; màn khách tắt QR ngay; thu tiền mặt →
  "Thanh toán thành công" → màn chờ; hủy → màn chờ; tiền về sau đóng: nháp đủ tiền tự xác nhận, đã thu tiền mặt → "Thanh toán trùng" + Notification Log +
  toast thu ngân `get_payment_alerts`; `docs/rules/customer_display.md` §2, `sepay.md` §3d) và **/order lưu ảnh QR** qua server (`download_payment_qr`,
  chép nội dung chuyển khoản; `docs/rules/order-qr.md` §8). Selfcheck `customer_display_qr_check`, `order_qr_download_check` → 42 test.
  Pending: tồn kho topping (topping giữ là phụ thu; pha nhầm / khách không nhận: đã làm 2026-12-25; `docs/rules/roles.md` §8, `options.md` §9c).
- 2026-12-19 (vẫn 0.5.0): **địa chỉ mã QR đặt món tự động** — không dùng `frappe.utils.get_url` (developer_mode nối `:8002`); lấy từ request của người đã
  đăng nhập đang mở form (X-Forwarded-Proto + Host, cổng chỉ khi trình duyệt dùng); `mypos_public_url` trong site_config chỉ là ghi đè tùy chọn (không bắt
  buộc); tính lại mỗi lần xem / in; localhost vẫn hiện ảnh QR nhưng khóa In, IP mạng riêng cảnh báo; ô `order_url` cũ ẩn trên form. Mở Desk bằng địa chỉ khách vào được (ngrok / tên miền) rồi in; **đẩy lên
  cloud / đổi tên miền → in lại mã QR bằng tên miền thật** (`docs/deploy.md` §3, `docs/rules/order-qr.md` §1a). Selfcheck `order_qr_url_check` → 43 test.
- 2026-12-25 (vẫn 0.5.0, Van báo Pass 44/44): **hủy đơn "Đã làm" + tạo lại đơn trong một giao dịch** (`pos_invoice_hooks/order_waste.py`, `pos_api.recreate_prepared_order`):
  tiền đơn cũ chuyển sang đơn mới, chênh lệch chỉ tiền mặt (trả lại = `change_amount`), SePay / điểm / thẻ bàn / đơn /order đi theo; món pha chế ghi hao hụt (Stock
  Entry Material Issue theo `packed_items`, TK `Branch.waste_expense_account`), món quầy hoàn hoặc "Không hoàn"; "Hủy không tạo lại" (`cancel_prepared_order`) chỉ
  quản lý; "Trả đơn" chặn + ẩn với "Đã hoàn thành" và "Đã làm" có món pha chế (`docs/rules/cancel_prepared.md`, `returns.md` §1). Selfcheck
  `cancel_prepared_check` → 44 test. Nâng cấp: migrate + điền TK ở Branch + build + restart. Tồn đọng: hàng tặng không trừ kho khi đóng ca (`stock.md` §7).
- 2026-12-25 (vẫn 0.5.0): ô lọc "Trạng thái pha chế" ở danh sách POS Invoice còn 3 lựa chọn, không ra phiếu trả; ẩn "Có tiền về sau khi hủy"
  (`docs/rules/pos_invoice_hooks.md` §2.1b). Selfcheck `pos_invoice_filter_check` → 45 test. Nâng cấp: migrate + clear-cache.
- 2026-12-25 (vẫn 0.5.0): lý do hủy nháp / "Chưa làm" còn Nhập sai đơn, Khách đổi ý, Khác; mọi đường hủy tay ghi vào ô lọc "Lý do hủy"
  (`docs/rules/cancel_prepared.md` §6). Nâng cấp: migrate + build + restart.
- Tồn đọng đã biết: Sales Invoice trả thẳng (CASHIER / MANAGER có create + submit Sales Invoice) chưa chặn (`docs/rules/returns.md` §5) — rủi ro đã biết:
  CASHIER phải giữ Create / Submit Sales Invoice và POS Invoice vì ERPNext gộp đơn khi đóng ca + dựng chứng từ trả dưới chính user thu ngân (đã kiểm
  2026-12-07, `docs/rules/roles.md` §2f); muốn thu hẹp cần API đóng ca / trả hàng chạy quyền cao; hoàn chuyển khoản làm tay (Mode of Payment Bank âm) chưa làm; MYPOS Menu tra giá cố định VND (`docs/rules/menu.md` §2); role POS DISPLAY cho TV `/pos/status` (`docs/rules/order_status.md` §6);
  sửa dòng rồi Submit thẳng trên Desk (không Save) có thể bị ERPNext tính CTKM theo dòng (`docs/rules/options.md` §7).

## Sau mỗi thay đổi

1. `python -m py_compile` các file sửa; JSON hợp lệ; frontend: `cd pos && npx tsc --noEmit -p . && npm run build`.
2. Trên bench: `bench --site <site> migrate` nếu đổi DocType / fixtures / workspace / sidebar; khởi động lại bench nếu đổi Python / hooks.
3. `bench --site <site> execute mypos.selfcheck.check_everything.check_everything` → bảng PASS / FAIL / SKIP; dọn dữ liệu thử còn sót:
   `zz_test_shop` (`docs/testing.md` §7). Kiểm tay: `docs/checklist.md`.
4. Thêm quy tắc nghiệp vụ mới → cập nhật `docs/rules/*.md` và selfcheck tương ứng (test cũ lệch quy tắc mới phải sửa cùng lúc).
