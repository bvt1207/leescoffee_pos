# Module Rules: Role & quyền POS

> Paths: `mypos/setup/roles.py` (bảng `ROLES`, `PERMS`),
> `mypos/fixtures/role.json`, `hooks.py` (`fixtures` Role, `after_install`).

## 1. Ba role của app

| Role | desk_access | Dùng cho |
|------|-------------|----------|
| `POS CASHIER` | 1 | Thu ngân: mở/đóng ca, /pos, Orders |
| `POS KITCHEN` | 1 | Pha chế: vào `/desk`, thấy icon "MYPOS Kitchen" → `/pos/kitchen` |
| `POS MANAGER` | 1 | Quản lý cửa hàng |

**KITCHEN `desk_access = 1` (quyết định chủ dự án, 2026-11-17):** để pha chế đăng nhập và vào màn Pha chế từ Desk
như các role khác. Quyền vẫn tối thiểu: chỉ Read `MYPOS Menu`, `MYPOS Buzzer`, `MYPOS Option Group` (§2); API bán
hàng bị chặn ở backend (§8). `role.json` + `ROLES` đặt sẵn 1.

**Không gán role đính kèm cho bất kỳ role nào (chốt 2026-12-06).** Mỗi user chỉ có MỘT trong 3 role `POS CASHIER` / `POS KITCHEN` /
`POS MANAGER`; không gán thêm role ERPNext nào (`Auditor`, `Sales User`, `Sales Manager`, `Stock User`...). Mọi DocType cần dùng đã cấp trong
`PERMS` (§2: danh mục tra cứu, Pricing Rule / Promotional Scheme, kho, report, mua hàng).
Lịch sử: trước 0.4.0 Manager được gán kèm 4 role trên — cộng thêm quyền trên ~130 DocType và ~137 report (đã đo thật). Code app KHÔNG tự gỡ
role khỏi user: site còn user mang các role đó thì quản trị gỡ tay (User → Roles → bỏ chọn → Save).

**Tạo user — Allow Modules** (User → Settings → Allow Modules / Modules):

| Role | Module cần tick |
|---|---|
| POS MANAGER | Stock, Buying, Accounting, MYPOS |
| POS CASHIER, POS KITCHEN | (không ghi quy định riêng) |

**User Permission bắt buộc cho mỗi Manager** (thiếu dòng nào → report / danh sách tương ứng hiện dữ liệu MỌI chi nhánh; selfcheck
`report_access_check` R5 in WARN). Seed s26 tạo cho user thử; Manager thật: tạo tay trên Desk → User Permission:

| Allow | Giá trị | Apply To All Document Types | Applicable For |
|---|---|---|---|
| Branch | chi nhánh | có | — |
| POS Profile | POS Profile chi nhánh | có | — |
| Warehouse | kho chi nhánh | không | Bin, Stock Ledger Entry, Stock Entry, Stock Reconciliation (mỗi loại một dòng) |
| Account | từng tài khoản riêng của chi nhánh (Cash, Bank, Stock, Sales, COGS, Write Off) | không | GL Entry |
| Cost Center | Cost Center chi nhánh | không | GL Entry; Sales Invoice (2 dòng) |

Không đặt User Permission cho System Manager / Admin (thấy mọi chi nhánh). Chi tiết report: `reports.md`.

## 2. Bảng quyền (permlevel 0; S=Select R=Read W=Write C=Create Sub=Submit)

Không cấp Delete. Không cấp Cancel / Amend — **ngoại lệ duy nhất: POS MANAGER trên Purchase Order** (Van yêu cầu 2026-12-05, §10).

| DocType | CASHIER | KITCHEN | MANAGER |
|---------|---------|---------|---------|
| POS Opening Entry | S R W C Sub + Only If Creator | — | S R W C Sub |
| POS Closing Entry | S R W C Sub + Only If Creator | — | S R W C Sub |
| POS Profile | S R | — | S R W C |
| MYPOS Menu | R | R | S R W C |
| MYPOS Buzzer | R | R | S R W C |
| Account | R | — | S R W C |
| Customer | R | — | S R W C |
| Item | R | — | S R W C |
| POS Invoice | S R W C Sub (giữ có lý do, §2f) | — | S R W C Sub + Report (giữ có lý do, §2f) |
| POS Invoice Merge Log | S R W (bỏ C Sub 2026-12-07, §2f) | — | S R W C Sub |
| Sales Invoice | S R W C Sub (đóng ca cần, §2f — rủi ro đã biết) | — | S R W C Sub |
| Address | R | — | R W C |
| Contact | R | — | R W C |
| Branch | — | — | S R W C |
| MYPOS Option Group | R | R | R W C |
| MYPOS Order QR | R | — | S R W C |
| MYPOS Banner | R | — | S R W C |
| Pricing Rule (0.4.0) | — | — | S R W C |
| GL Entry (0.4.0, report) | — | — | R Report |
| POS Opening Entry: thêm Report (0.4.0, POS Shift Report) | — | — | + Report |
| Sales Invoice: thêm Report (0.4.0, report Gross Profit) | — | — | + Report |
| Company, Currency, Warehouse, Price List, Mode of Payment, Cost Center, Item Group, UOM, Brand, Customer Group, Territory, Loyalty Program, Item Tax Template (0.4.0) | — | — | S R |
| POS Settings, Stock Settings (0.4.0) | — | — | R |
| Product Bundle (0.4.0, chỉ xem định mức) | — | — | R |
| Stock Entry, Stock Reconciliation (0.4.0) | — | — | S R W C Sub |
| Bin (0.4.0) | — | — | R |
| User (0.4.0, chỉ Select — ô Cashier của POS Shift Report; Frappe đã cho role Desk User Select sẵn; KHÔNG Read: Read mở chi tiết mọi user, email / SĐT / IP) | — | — | S |
| Promotional Scheme (0.4.0) | — | — | S R W C |
| Stock Ledger Entry (0.4.0, report) | — | — | R Report |
| Item: thêm Report (0.4.0, report Stock Projected Qty) | — | — | + Report |
| Purchase Order (0.5.0) | — | — | S R W C Sub **Cancel Amend** Report |
| Purchase Receipt, Purchase Invoice, Payment Entry (0.5.0) | — | — | S R W C Sub |
| Stock Entry Type (0.5.0) | — | — | S R |
| Supplier, Supplier Group, Buying Settings, Bank Account (0.5.0) | — | — | R |
| Loyalty Point Entry (0.5.0, lọc chi nhánh bằng hook, §10) | — | — | R |
| Loyalty Program (S R có từ 0.4.0; link workspace Manager 2026-12-05) | — | — | S R — KHÔNG W / C / D: áp toàn công ty, không giới hạn chi nhánh được; Admin cấu hình |

System Manager (0.4.0, khóa `ADMIN` trong `PERMS`): Read + Report trên POS Invoice, Sales Invoice, Stock Ledger Entry, GL Entry, Item, POS Opening Entry —
để Admin mở đủ 5 report của card Reports (`reports.md`). 0.5.0: thêm Read trên Purchase Order (+ Report, Purchase Order Analysis), Purchase Receipt,
Purchase Invoice, Payment Entry, Supplier, Loyalty Point Entry (DocPerm chuẩn ERPNext 16.61 không cho System Manager; đã kiểm 2026-12-05). Quyền mở report (Custom Role): `mypos/setup/report_access.py`.

Nguồn sự thật là `PERMS` trong patch; sửa bảng này thì sửa cả patch.

### 2b. Mở / đóng ca (2026-11-20) — ĐÃ TEST PASS trên bench DEV (`a97d530`, script `check_shift_owner` PASS sau `e8da9f1`)

- Quy tắc ở `doctype/pos_shift_hooks/pos_shift_hooks.py` (doc_events `before_validate`, `before_submit`, `on_submit` của
  `POS Opening Entry` và `POS Closing Entry`; `before_validate` chạy trước validate của ERPNext nên thông báo tiếng Việt hiện trước):
  - Mở ca: Cashier (`user`) = người thao tác **và** thuộc Applicable for Users của POS Profile (danh sách rỗng cũng chặn).
    Đã có ca Open của profile → "Ca của {tên} tại {profile} chưa đóng".
  - Đóng ca: Cashier của phiếu = Cashier của ca (ERPNext gom đơn theo `owner == closing.user`); chỉ đóng ca của chính mình.
  - Manager (`_pos_roles` → POS MANAGER / System Manager / Administrator) mở/đóng thay; Cashier vẫn phải thuộc Applicable for Users;
    `on_submit` ghi comment "Mở ca thay / Đóng ca thay … bởi …" (đóng thay: comment cả trên ca).
  - KITCHEN / role khác: chặn.
- **Mở ca trước, rồi mới tạo đơn (2026-12-07, ĐÃ TEST PASS trên bench DEV — Van báo Pass `check_everything`)** — thay `_ensure_opening_entry` (tự mở ca khi tạo đơn, tự điền `balance_details` tiền
  đầu ca 0) bằng `pos_api._require_open_shift(profile)`, gọi đầu `_create_draft_order_once` ngay sau khi xác định POS Profile. Chỉ đọc, không tạo ca:
  - Ca theo **user**: cần POS Opening Entry `Open`, docstatus 1, cùng POS Profile, `user` = người tạo đơn (ERPNext gom đơn khi đóng ca theo
    `owner == closing.user`). Quản lý / System Manager / Administrator cũng phải có ca của chính mình; không bán trong ca của thu ngân.
  - Không có ca → `SHIFT_NOT_OPEN_MSG` ("Chưa mở ca cho POS Profile … mở ca trên Desk (POS Opening Entry → New …)"). Profile đang có ca của
    người khác → `SHIFT_OTHER_USER_MSG` (nêu tên + mã ca, nhờ người đó đóng ca). KITCHEN vẫn bị chặn trước đó bởi `_require_sale_role`.
  - Mở ca trên Desk: thu ngân nhập tiền đầu ca theo từng Mode of Payment (`balance_details`, ERPNext 16.61 bắt buộc). Code không tự điền nữa.
  - `preview_pricing` không kiểm ca. QR không tạo ca (`customer_order_api._open_shift` + `_as_user(shift.user)` → dùng ca sẵn có), không đổi.
  - Không có patch / migration (không đổi DocType / field). Ca đang Open do code cũ tự mở vẫn dùng được.
  - Đóng ca (đã đọc mã ERPNext 16.61.0 trên bench): form Desk POS Closing Entry (`pos_closing_entry.js::set_opening_amounts`, khi chọn
    POS Opening Entry) lấy `balance_details` của ca làm `opening_amount` và `expected_amount` ban đầu, rồi cộng tiền thu theo mode
    (`refresh_payments`) → **tiền dự kiến = tiền đầu ca + tiền thu**. Hàm server `make_closing_entry_from_opening` (dùng ở selfcheck) đặt
    `opening_amount = 0`, không lấy tiền đầu ca. Gom đơn khi đóng ca không đổi.
  - **Chưa chốt — ca mở từ ngày trước:** app không thêm ràng buộc. Nhưng ERPNext 16.61 tự chặn mọi lần lưu POS Invoice khi ca Open có
    `period_start_date` khác ngày hôm nay (`sales_invoice.validate_pos_opening_entry`, lỗi tiếng Anh "Outdated POS Opening Entry"), nên thực tế
    phải đóng ca cũ và mở ca mới. Chưa có thông báo tiếng Việt cho trường hợp này.
  - Tồn đọng / mở rộng: **form mở / đóng ca ngay trong máy POS** (`/pos`) — việc riêng, chưa làm (hiện mở / đóng ca trên Desk).
  - Kiểm tra: `shift_owner_check` 2g–2j (chưa mở ca), 3d / 3f (ca của người khác, cả quản lý), 3g (tiền đầu ca giữ nguyên),
    3h–3i (đổi Mode of Payment sau khi mở ca), 4e–4f (ca đã đóng), 5d–5e (ca mở thay); `payment_mode_check` M0 + M7 (nhiều chi nhánh);
    `walk_in_customer_check` (mỗi user tạm tự mở ca trước khi bán).
- Form Desk: `public/js/pos_opening_entry.js` (`doctype_js`): Cashier tự điền = người đăng nhập, khóa với người không phải quản lý.
- **Only If Creator** (`if_owner`) cho CASHIER trên 2 DocType (`mypos/setup/roles.py`):
  Cashier chỉ thấy ca / phiếu đóng ca do mình tạo. Ca MANAGER mở thay → Cashier không thấy trên Desk → MANAGER đóng thay.
  /pos, QR, `validate_pos_opening_entry` của ERPNext dùng `get_all` → không ảnh hưởng; gộp hóa đơn khi đóng ca không đổi.
- Rủi ro: POS Profile chưa khai Applicable for Users → không ai mở được ca; MANAGER bán ở /pos phải có trong danh sách và tự mở ca của
  mình trên Desk; thu ngân quên mở ca đầu ngày → /pos chặn tạo đơn (thông báo hướng dẫn mở ca).
- **Một thu ngân chỉ có MỘT ca Open** (ERPNext chặn: "Cashier is currently assigned to another POS"), cùng quy tắc MYPOS mỗi POS Profile
  (chi nhánh) một ca Open. Muốn chạy **3 chi nhánh cùng lúc cần 3 tài khoản thu ngân khác nhau** (mỗi tài khoản thuộc Applicable for Users của
  chi nhánh mình). 2026-12-10 (Q10): `_check_opening` báo TRƯỚC bằng tiếng Việt, nêu chi nhánh / profile / mã ca đang giữ (quy tắc chặn không đổi).
  Kiểm: `mypos/selfcheck/chaos_branches.py` A3b1, A3b2.
- Kiểm tra: `mypos/selfcheck/shift_owner_check.py` (`check_shift_owner(...)`, profile + user tạm, rollback).

### 2c. Đóng ca khi còn Draft, hủy đơn có lý do — ĐÃ TEST PASS trên bench DEV (`c892469`; đổi cách hủy 2026-11-23, `0553fd2`)

- `pos_shift_hooks._check_closing` chặn đóng ca khi còn Draft của POS Profile (`order_cancel.closing_blockers`: kênh khác QR — mọi đơn;
  QR — chỉ đơn còn trong 15 phút), liệt kê tối đa 10 mã. **Không còn "Đóng ca bắt buộc"** (2026-11-23): quản lý xử lý TỪNG đơn rồi mới đóng ca.
- **Hủy Draft = đơn chuyển `Cancelled` (docstatus 2), KHÔNG xóa** (2026-11-23). Một hàm cho mọi đường hủy:
  `doctype/pos_invoice_hooks/order_cancel.py::cancel_draft(invoice_name, reason, source, note)` — khóa dòng (`FOR UPDATE`), kiểm docstatus 0 +
  không phải trả hàng, `frappe.db.set_value` docstatus 2 / status "Cancelled" (save() không đổi được 0 → 2) + bảng con docstatus 2, Comment
  "Hủy đơn: … Bởi …". Lý do lưu ở Custom Field `custom_cancel_reason` (read only, hiện khi docstatus 2) theo tiền tố:
  `Thủ công: <lý do>[ — <ghi chú>]`, `Tự động (QR hết hạn): QR hết hạn không thanh toán`, `Tự động (quá 2 giờ): Tự hủy quá 2 giờ`.
  - [Inference, đọc mã ERPNext] Hook `on_cancel` không chạy nhưng không cần: Draft chưa có GL / tồn kho / điểm; tồn giữ chỗ POS và đóng ca chỉ lấy docstatus 1.
- `pos_api.cancel_draft_order(invoice_name, force, reason, note)` (Orders luôn gửi lý do: Nhập sai đơn / Khách đổi ý / Khác + ghi chú, ghi cả vào "Lý do hủy";
  `reason=None` → "Không ghi lý do (giao diện cũ)"). Job `order_cancel.auto_cancel_stale_drafts` (cron `*/5`) dùng cùng hàm.
- Đã bỏ (2026-11-23, không có trong app này): DocType `MYPOS Order Cancel Log`, Report `MYPOS Review Queue`, Custom Field `needs_review`,
  trạng thái "Đã đóng ca chưa xử lý".
- Kiểm tra: `mypos/selfcheck/draft_cancel_check.py` (`check_draft_cancel(...)`).

### 2d. Đóng ca chặn đơn đã thanh toán chưa giao (2026-11-20) — ĐÃ TEST PASS trên bench DEV (`2325990`; bỏ phần đóng ca bắt buộc 2026-11-23)

- Chặn đóng ca thêm đơn Paid của ca còn "Chưa làm" (chưa pha chế) / "Đã làm" (chưa giao) — `kitchen_status.shift_open_orders`,
  thông báo theo nhóm (tối đa 10 mã + "và N đơn khác"). Quy tắc không đổi sau 2026-11-23.
- `resolve_open_order(invoice_name, outcome, reason, note)`: CASHIER / MANAGER / System Manager / Administrator (`_require_sale_role`); KITCHEN bị chặn.
  Mỗi đơn một lý do — **không còn** `resolve_open_orders` (hàng loạt), `force_close_shift`.
- Kiểm tra: `mypos/selfcheck/open_orders_check.py` (`check_open_orders(...)`).

### 2e. Quản lý xử lý đơn dở trên Desk (đơn giản hóa 2026-11-23) — ĐÃ TEST PASS trên bench DEV (`0553fd2`) — máy POS không đổi

- Không còn Report "MYPOS Review Queue", cờ `needs_review`, job nhắc mỗi giờ. Quản lý dùng **list view chuẩn của POS Invoice**:
  - Bộ lọc chuẩn: POS Profile (Property Setter fixture `POS Invoice-pos_profile-in_standard_filter`), Trạng thái pha chế
    (`custom_kitchen_status`, 3 lựa chọn, không ra phiếu trả). Ô "Có tiền về sau khi hủy" đã bỏ 2026-12-25 (`pos_invoice_hooks.md` §2.1b).
  - 3 nút "Lọc nhanh" (`pos_invoice_list.js`, `doctype_list_js`) **đã bỏ 2026-11-26** (chủ dự án quyết định): dùng bộ lọc chuẩn ở trên.
- Form POS Invoice (`public/js/pos_invoice.js`, chỉ manager): Draft → nút **"Hủy đơn"** (lý do; "Khác" bắt buộc ghi chú; đơn "Đang chờ" QR phải tích
  xác nhận → `force=1`) → `pos_api.cancel_draft_order`. Đơn đã thu tiền đang rỗng / Chưa làm / Đã làm → nút **"Xử lý đơn"** (kết quả theo trạng thái
  hiện tại, §2f; lý do bắt buộc) → `pos_api.resolve_open_order`. Từ 2026-12-07: nút **"Hủy đơn đã thanh toán"** → `pos_api.cancel_paid_order` (§2f);
  nút "Cancel" chuẩn của ERPNext bị chặn ở server.
  - Đơn Paid → `kitchen_status.set_terminal` (save → hook nhả thẻ bàn). Đơn đã gộp (Consolidated) → `pos_api._resolve_consolidated`
    (chỉ manager, `db_set`, comment, `PosInvoiceHooks.release_buzzer`).
- Thông báo (Notification Log) còn MỘT loại: tiền về sau khi đơn đã hủy (`sepay.md` §3) → quản lý của chi nhánh (`profile_managers`: user bật +
  role POS MANAGER + thuộc Applicable for Users), không có ai → mọi POS MANAGER.
- Phân chi nhánh trên Desk: User Permission `Allow = POS Profile` cho từng manager (cấu hình, không code). [Inference, đọc mã] /pos dùng
  `get_all` / `qb` nên không bị User Permission ảnh hưởng.

### 2f. Vòng đời đơn theo vai trò (2026-12-07) — ĐÃ TEST PASS trên bench DEV (selfcheck 39/39 + Van duyệt 2026-12-07, `33a22e9`)

Quyết định chủ dự án (2026-12-07). Quy tắc theo vai trò ở MỘT nơi: `doctype/pos_invoice_hooks/order_rules.py` (hàm `*_block` trả lý do tiếng Việt;
server throw, `get_order_detail` trả cờ cho giao diện). Kiểm tra: `selfcheck/invoice_lifecycle_check.py` (L1–L13, mỗi mục một case chặn + một case hợp lệ).

| Thao tác | KITCHEN | CASHIER | MANAGER | System Manager / Administrator |
|---|---|---|---|---|
| Pha chế Chưa làm → Đã làm (`set_kitchen_status`) | được | — | được | được |
| Pha chế Đã làm → Đã hoàn thành | — | được | được | được |
| Đổi ngược / nhảy bước | — | — | — | — (chỉ sửa tay, xem dưới) |
| Sửa tay `custom_kitchen_status` (+ người / giờ / lý do) trên Desk / REST | chặn | chặn | chặn | được, mỗi lần ghi Comment (ai, lúc nào, từ → sang) |
| Kết thúc đơn dở (`resolve_open_order`) | — | chỉ đơn của ca đang mở của chính mình | toàn chi nhánh, kể cả ca cũ | như MANAGER |
| Hủy nháp (`cancel_draft_order`) | — | người tạo đơn / chủ ca đang mở; nháp ca cũ: chặn | được | được |
| Hủy đơn đã thanh toán (`cancel_paid_order`) | — | chặn (dùng Trả đơn) | bếp "Chưa làm" + đơn của ca đang mở | bỏ qua điều kiện bếp + ca |
| Đơn "Đã làm": hủy + tạo lại (`recreate_prepared_order`) | — | đơn trong ca đang mở của mình | ca đang mở của chi nhánh | ca đang mở |
| Đơn "Đã làm": hủy không tạo lại (`cancel_prepared_order`) | — | chặn | ca đang mở, xác nhận đã hoàn tiền | bỏ qua điều kiện ca |
| Trả hàng (`return_api`) | — | chỉ chủ ca của đơn | được | được |
| Đơn khác chi nhánh (mọi API trên + `pay_cash`, `generate_qr`, `get_order_detail`) | chặn | chặn | chặn | được |

- **Kết thúc đơn dở** (`order_rules.RESOLVE_TRANSITIONS`): "Đã làm" → Đã hoàn thành / Khách không nhận / Không thực hiện được; "Chưa làm" → CHỈ
  Không thực hiện được. Không có "Chưa làm" → "Đã hoàn thành" (bỏ qua bếp: dùng "Không thực hiện được" có lý do, hoặc hủy). Lý do bắt buộc trừ
  Đã làm → Đã hoàn thành.
- **Khóa sửa tay**: hook `before_update_after_submit` (`kitchen_status.guard_manual_edit`) — đổi `custom_kitchen_status`, `kitchen_done_*`,
  `kitchen_completed_*`, `kitchen_outcome_reason` ngoài ngữ cảnh API (`kitchen_context`) → PermissionError, trừ System Manager / Administrator (Comment).
  Đường ghi bằng `db_set` (thanh toán, trả đơn, đơn đã gộp) không chạy hook.
- **Hủy đơn đã thanh toán**: `pos_api.cancel_paid_order(invoice, reason, note)` — chỉ POS MANAGER (+ SM / Administrator); Accounts Manager không kèm
  2 role này bị chặn. Luôn chặn: đơn đã gộp khi đóng ca, đơn đã có chứng từ trả. Lý do: `order_cancel.MANUAL_REASONS` (dùng chung với hủy nháp,
  Nhập sai đơn / Khách đổi ý / Khác; "Khác" bắt buộc ghi chú) → `custom_cancel_reason` = "Thủ công (đã thanh toán): …" + Comment (lý do, trạng thái
  pha chế, người, giờ). Hook `before_cancel` (`order_cancel.guard_paid_cancel`) chặn mọi đường hủy khác (nút Cancel Desk, REST) cho MỌI user — chỉ
  code server đặt được `doc.flags.mypos_cancel_reason`. Đơn chuyển khoản: hủy được, hoàn tiền làm tay (giữ "chỉ hoàn tiền mặt" cho trả hàng).
- **Đơn "Đã làm" (2026-12-25)**: không hủy bằng `cancel_paid_order` nữa, kể cả System Manager / Administrator; thu ngân chỉ hủy kèm tạo lại đơn
  (`recreate_prepared_order`), quản lý có thêm "Hủy không tạo lại" (`cancel_prepared_order`); nguyên liệu đã pha ghi hao hụt (`cancel_prepared.md`).
- **Kho / thanh toán khi hủy** (đã kiểm L6, chạy thật): POS Invoice chưa gộp không ghi sổ kho / sổ cái; tồn khả dụng MYPOS chỉ tính đơn docstatus 0/1
  → hủy là tồn trở lại; đóng ca (`pos_closing_entry.get_invoices`) không gom đơn đã hủy → tiền dự kiến không tính đơn hủy.
- **Phạm vi chi nhánh**: `order_rules.require_scope` (POS Profile của người gọi, như `return_api._load`) trong `cancel_draft_order`, `cancel_paid_order`,
  `set_kitchen_status`, `resolve_open_order`, `pay_cash`, `generate_qr`, `get_order_detail` (thêm `_require_pos_role`). Pha chế phải thuộc Applicable
  for Users của profile (như màn Pha chế, quy tắc D1). `generate_qr` thêm `_require_sale_role`. `sepay.generate_qr_for_invoice` bỏ `@frappe.whitelist`
  (trước đây mọi user đăng nhập gọi thẳng được; chỉ gọi nội bộ).
- **Quyền DocType** (đã thử trên bench DEV bằng lần đóng ca thật, `invoice_lifecycle_check` L13; bản ghi quyền trước khi thử:
  `~/mypos_backups/perm_before_20261207-102658.json`):
  - POS Invoice Merge Log: **bỏ Create / Submit của CASHIER** (`roles.py` `PERMS_REVOKE`). ERPNext tạo log bằng `save(ignore_permissions=True)`
    rồi `submit()` → thu ngân tự đóng ca và quản lý đóng thay đều chạy (phiếu đóng ca, Merge Log, Sales Invoice gộp submit; đơn tiền mặt + chuyển
    khoản chuyển Consolidated).
  - POS Invoice: **giữ S R W C Sub** cho CASHIER / MANAGER. Đã thử bỏ Create + Submit, lỗi thật: (1) đóng ca — `pos_invoice_merge_log.py:421`
    `update_pos_invoices` gọi `doc.save()` trên từng đơn dưới chính user đóng ca, Frappe kiểm quyền `submit` (`document.py:1414`
    `_check_transition_permission("submit")`) → PermissionError cho cả thu ngân và quản lý; (2) trả hàng — `make_sales_return` →
    `get_mapped_doc` kiểm `check_permission("create")` dưới user thu ngân của ca → PermissionError. Đã khôi phục đúng bản ghi. Desk vẫn tạo / submit
    được POS Invoice: các chốt chặn nghiệp vụ nằm ở hook (sửa tay pha chế, hủy, chứng từ trả).
  - Sales Invoice: **giữ Create / Submit của CASHIER**. **Rủi ro đã biết**: thu ngân tạo được Sales Invoice trên Desk vì ERPNext tạo + submit Sales
    Invoice gộp dưới chính user đóng ca (`pos_invoice_merge_log.py:184–185`, không bỏ qua quyền).
  - [Unverified] Đóng ca ≥ 10 đơn: ERPNext đẩy việc gộp sang job nền (`enqueue_job`); trên site không bật developer_mode job chạy ở worker — chưa
    kiểm user chạy job và quyền trong trường hợp này (bench DEV chạy ngay trong request).
- **Tồn đọng**: API đóng ca / trả hàng chạy quyền cao (để bỏ Create / Submit POS Invoice, Create / Submit Sales Invoice của CASHIER); "hoàn chuyển
  khoản làm tay" (Mode of Payment Bank âm) khi trả hàng; form mở / đóng ca trong `/pos`.
- **Lệnh chỉ đọc** liệt kê đơn cũ có trạng thái pha chế bất thường (không sửa dữ liệu):
  `bench --site <site> execute mypos.selfcheck.kitchen_anomalies.list_kitchen_anomalies` (mã K1–K9; K6 có thể báo nhầm đơn trước 2026-11-20 chưa có
  `kitchen_done_at`).
- Không có patch / migration schema. Cần `bench migrate` (hoặc `after_migrate`) để áp `PERMS_REVOKE` của Merge Log; `clear-cache` vì `hooks.py` đổi.

## 3. Cơ chế cài đặt

- **`mypos/setup/roles.py` (`ROLES`, `PERMS`) là NGUỒN CHUẨN** quyền của 3 role MYPOS. Sửa quyền = sửa `PERMS` rồi `bench migrate`.
- **Role**: fixture `fixtures/role.json` (filter `name in [3 role]`) **và** `setup_roles_and_permissions` tự tạo nếu thiếu.
  Hàm không đổi `desk_access` của role đã có. Lưu ý: sync fixture khi migrate ghi lại `desk_access` theo `role.json` (giống bảng §1).
- **Quyền**: CHỈ qua `setup_roles_and_permissions` (`add_permission` + `update_permission_property`).
  **Không dùng fixture `Custom DocPerm`**: khi DocType có bất kỳ dòng Custom DocPerm nào, Frappe bỏ DocPerm chuẩn → fixture chỉ chứa
  3 role sẽ làm role ERPNext khác mất quyền trên site mới; và tên dòng fixture khác tên dòng hàm tạo → nhân bản.
- Gọi từ `mypos/setup/install.py`:
  - `after_install` (site cài mới; `install-app` không chạy patch): lỗi được ném ra.
  - `after_migrate` (mỗi lần `bench migrate`): lỗi từng bước ghi Error Log "MYPOS: …" + in `[mypos_roles] LỖI`, **không** làm migrate thất bại.
- Idempotent, **chỉ thêm**: DocType chưa có Custom DocPerm → `setup_custom_perms` một lần (chép DocPerm chuẩn); thiếu dòng
  (parent, role, permlevel 0) → `add_permission`; cờ trong `PERMS` đang 0 → bật. Không tắt cờ, không xóa dòng nào (kể cả dòng admin thêm tay,
  dòng trùng — dòng trùng chỉ được in cảnh báo), không đụng DocType ngoài `PERMS`, không đụng User Permission. Không thiếu gì → không ghi DB.
- Ngoại lệ (2026-12-05): `PERMS_REVOKE` tắt đúng các cờ do lỗi cũ bật. Trước đó dòng mới luôn tạo kèm Read (`add_permission` mặc định
  "read") nên POS MANAGER có Read trên User (S6 FAIL); nay dòng mới tạo với quyền đầu tiên của `PERMS`, migrate tắt Read đó.
- Ngoại lệ (2026-12-06): `PERMS_DROP_ROLES` XÓA dòng Custom DocPerm của role không thuộc MYPOS: `MYPOS Menu` / `Manager`, `Sales User`. Hai role này
  từng nằm trong DocPerm của file JSON (MYPOS Menu, MYPOS Menu Item — đã bỏ khỏi JSON, chỉ còn System Manager); `setup_custom_perms` đã chép sang
  Custom DocPerm trên site cũ nên sửa JSON không đủ. Code MYPOS không dựa vào 2 role này (menu đọc phía server). Idempotent: không còn dòng → không
  ghi DB. Kiểm: `selfcheck/menu_perm_check.py` (chỉ đọc, chạy sau migrate).
- Chạy tay: `bench --site <site> execute mypos.setup.roles.setup_roles_and_permissions` (kết quả in ra terminal: dòng `[mypos_roles] …`).

## 4. Quy tắc module

Mỗi role phải có quyền **Read ít nhất một DocType module `MYPOS`** (MYPOS Menu/MYPOS Buzzer)
thì user không phải Administrator mới vào được các workspace MYPOS của module (`allowed_modules`).
Chữ module phải khớp chính xác `MYPOS` (`docs/code-standards.md` §1).

## 5. Workspace / Sidebar / Dock

**Đảo quyết định 2026-11-12 (`roles: []`) — chủ dự án duyệt 2026-11-25, ĐÃ TEST PASS (`8f2e389`):** mỗi vai trò có workspace riêng, giới hạn bằng
`Workspace.roles`; mọi workspace giới hạn role kèm thêm `System Manager` để System Manager / Administrator luôn thấy tất cả mà không cần
role POS. Sidebar "MYPOS" chỉ gồm 4 mục Workspace (lọc theo `roles` này); Dock "mypos" có một dòng Sidebar (không lọc role, chỉ bị bỏ
khi `has_app_permission` = False). Desktop Icon đã bỏ (0.3.1). Chi tiết: `workspace.md` §2.

| Workspace | roles |
|---|---|
| MYPOS Cashier | POS CASHIER, System Manager |
| MYPOS Kitchen | POS KITCHEN, System Manager |
| MYPOS Manager | POS MANAGER, System Manager |
| MYPOS Admin | System Manager |

- Không cấp thêm quyền DocType nào (`PERMS` không đổi). Link thiếu quyền Read tự ẩn. Loyalty Program: MANAGER chỉ Select + Read, có link ở
  workspace Manager từ 2026-12-05 (trước đó chỉ Admin);
  Pricing Rule / Promotional Scheme: POS MANAGER có S R W C trong `PERMS` (từ 0.4.0) → link hiện, không cần role đính kèm (§1).
- User có role `Workspace Manager` thấy mọi workspace (Frappe), kể cả workspace không thuộc vai trò.
- Không đặt `Role.home_page` (quyết định chủ dự án 2026-11-25: dễ xung đột khi user nhiều role).

## 6. Role đã tạo tay trên site

- Để patch hợp nhất (không xóa tay): patch chỉ bổ sung cờ thiếu.
- Xóa Role → mất Custom DocPerm + Has Role của role đó (user mất role). Nếu buộc xóa: `bench backup` trước.

## 7. Phân quyền màn POS (UI + API pha chế) — ĐÃ LÀM, đã test Pass (`2be2ae8`)

| Role | Menu thấy | Tab Pha chế thấy | Được chuyển |
|---|---|---|---|
| POS MANAGER (+ System Manager, Administrator) | Bán món, Đơn hàng, Pha chế | Chưa làm, Đã làm, Đã hoàn thành | Chưa làm→Đã làm, Đã làm→Đã hoàn thành |
| POS CASHIER | Bán món, Đơn hàng, Pha chế | Đã làm, Đã hoàn thành | Đã làm→Đã hoàn thành |
| POS KITCHEN | Pha chế | Chưa làm, Đã hoàn thành (chỉ xem) | Chưa làm→Đã làm |

- **Nguồn duy nhất**: hằng ở đầu `api/pos_api.py`: `NAV_BY_ROLE`, `KITCHEN_TABS_BY_ROLE`,
  `KITCHEN_TRANSITIONS_BY_ROLE` (khóa `manager`/`cashier`/`kitchen`). Đổi quyền chỉ sửa ở đây.
- `_pos_roles()` → `{manager, cashier, kitchen}`; nhiều role = **hợp quyền**.
- `get_pos_config` trả `roles`, `nav`, `kitchen_tabs`, `kitchen_transitions`; frontend chỉ đọc
  các khóa này (`lib/pos-context.tsx`: `navOf`, `kitchenTabsOf`, `kitchenTransitionsOf`), không tự suy từ role.
- **Chặn thật ở backend**: `get_kitchen_orders` (status ngoài quyền → `PermissionError`; không truyền
  status → chỉ trả tab được phép), `set_kitchen_status` (sai bước → `ValidationError`, đúng bước nhưng
  sai role → `PermissionError`). User không có role POS (và không phải System Manager/Administrator)
  → `PermissionError`; frontend hiện thông báo, `nav` rỗng.
- "Đã hoàn thành" chỉ lấy `posting_date = nowdate()` ở backend (Chưa làm / Đã làm lấy mọi ngày).
- Frontend: `AppHeader` ẩn mục theo `nav`; `App.tsx` chuyển hướng mục không được phép sang mục đầu
  tiên được phép (KITCHEN mở `/pos`, `/pos/orders` → `/pos/kitchen`); `Kitchen.tsx` tab theo
  `kitchen_tabs`, nút chỉ hiện khi bước nằm trong `kitchen_transitions`, tab mặc định = tab đầu tiên được phép.

### 7a. Màn theo dõi đơn `/pos/status` (treo TV, 2026-11-27) — ĐÃ TEST PASS (`c4ee619`)

- Mọi role POS xem được, KHÔNG nằm trong `NAV_BY_ROLE` (không có mục menu màn /pos; mở thẳng URL trên TV). Không có thao tác.
  Lối tắt Desk (2026-11-27): shortcut "Order Status" ở cả 4 workspace MYPOS (Cashier / Kitchen / Manager / Admin), hiển thị theo `roles` có sẵn
  của workspace, không đổi quyền (`workspace.md` §7).
- Cashier / Kitchen: profile mình thuộc (cùng lỗi màn Pha chế). MANAGER / System Manager / Administrator: chọn profile đang bật.
- Tài khoản TV: POS KITCHEN riêng (quyết định chủ dự án 2026-11-27); vẫn gọi được API "Chưa làm → Đã làm" → chưa chỉ đọc tuyệt đối. Role POS DISPLAY
  để sau. Chi tiết: `order_status.md`, `mypos/selfcheck/deploy.md` §4.

### 7b. Thông báo thu ngân khi đơn "Đã làm" (thẻ bàn, 2026-11-23) — ĐÃ TEST PASS trên bench DEV (`f2236b4`, `3736f85`, `4712d68`)

- API `pos_api.get_serve_queue()`: `_require_sale_role` (KITCHEN bị chặn); đơn của `resolve_pos_profile_name()` của người gọi (không gửi chéo chi nhánh),
  docstatus 1, Paid, không trả hàng, `custom_kitchen_status = "Đã làm"`, `order_channel != "QR"`; trả số thẻ bàn, tên khách ("" nếu khách vãng lai của POS Profile) + `is_walk_in`,
  số món, 2 món đầu, `waiting_seconds`.
- Frontend: `lib/serve.ts::useServeQueuePoller` gắn một lần ở `App.tsx`, **chỉ khi user có role POS CASHIER** (`config.roles.cashier`). Từ 2026-11-25
  (ĐÃ TEST PASS `86b6cb2`, `realtime.md`): hỏi phiên bản thay đổi (`get_pos_changes`, chỉ đọc Redis) mỗi 15 giây, chỉ gọi `get_serve_queue` khi phiên bản đổi
  + lưới an toàn 120 giây (trước: `get_serve_queue` mỗi 15 giây),
  dừng khi tab ẩn; store `store/serveQueue.ts`.
  - Đơn mới vào hàng chờ → toast "Bàn 07 sẵn sàng phục vụ" / "#00066 · Gọi khách lấy món" + 2 tiếng bíp (`order/alert.ts`). Toast **chỉ hiển thị**
    (không bấm, không điều hướng), tự tắt 8 giây.
  - **Toast dùng chung (2026-11-27, ĐÃ TEST PASS `f5bd875`)**: `store/toasts.ts` + `components/ToastStack.tsx` (gắn một lần ở App) cho Bán món /
    Đơn hàng / Pha chế: một cột, tối đa 3 (cũ nhất tắt trước), cùng `key` → thay nội dung (một sự kiện một toast), tự xuống dòng. Trước đó toast
    Pha chế + toast hàng chờ cùng vị trí cố định → đè / cắt chữ; và sự kiện realtime về trước khi `refreshServeQueue([đơn])` loại trừ đơn của chính
    máy → toast trùng. Màn Pha chế gọi `useServeQueue.mute([đơn])` TRƯỚC khi gửi "Đã làm" (`unmute` nếu lỗi; hạn 60 giây).
  - Màn Pha chế tab "Đã hoàn thành": món tóm tắt 1–2 dòng (không tùy chọn / tem / ghi chú); Chưa làm / Đã làm đủ chi tiết.
  - Chấm đỏ + số cạnh mục **"Pha chế"** = số đơn "Đã làm" kênh tại quầy (Mang đi + Tại quán, **không tính QR** → có thể nhỏ hơn số ở tab "Đã làm"
    của màn Pha chế khi có đơn QR).
  - Kết thúc đơn = nút "Đã hoàn thành" ở màn Pha chế (tab Đã làm) như luồng chuẩn; **không có bước "Đã phục vụ" riêng** (đã bỏ tab "Chờ phục vụ"
    ở Orders, 2026-11-23). Màn Pha chế bỏ đơn khỏi store ngay sau khi chuyển thành công (`dropItems`, không thêm request); thay đổi từ máy khác
    (hủy, quản lý xử lý) cập nhật ở lần poll kế.
  - Máy vừa bấm "Đã làm" chỉ hiện toast xác nhận của màn Pha chế (`refreshServeQueue([tên đơn])` không báo trùng).
- User chỉ có KITCHEN, MANAGER / Administrator không có role POS CASHIER: không poll, không toast, không chấm đỏ.

**Tồn đọng:**
- Toast "Đã báo quầy …" ở màn Pha chế chỉ hiện trên máy bấm nút; máy thu ngân nhận thông báo sau tối đa 15 giây (poll).
- KITCHEN không thấy tab "Đã làm": bấm "Đã làm" xong đơn biến mất khỏi màn hình họ cho tới khi giao món.

## 8. Phân quyền API whitelisted — trạng thái từng hàm (dòng chưa ghi "ĐÃ LÀM" = chưa kiểm role, task sau)

API hiện dùng `frappe.get_all` / `ignore_permissions=True` nên role chưa chặn được việc gọi API.

| Hàm | Đề xuất role |
|-----|--------------|
| `pos_api.get_pos_config` | **ĐÃ LÀM** (2026-12-23, M1): `_require_pos_role` — KITCHEN, CASHIER, MANAGER. 2026-12-10 (A2h): `branch_name` khác chi nhánh của người gọi → PermissionError (SM / Administrator không giới hạn) |
| `pos_api.get_menu_items` | **ĐÃ LÀM** (2026-12-23, M1): `_require_pos_role` — KITCHEN, CASHIER, MANAGER |
| `pos_api.get_buzzers` | **ĐÃ LÀM** (2026-12-23, M1): `_require_sale_role` — CASHIER, MANAGER. 2026-12-10 (A2h): `branch_name` khác chi nhánh của người gọi → PermissionError |
| `pos_api.search_customers` | **ĐÃ LÀM** (2026-12-23, M1): `_require_sale_role` — CASHIER, MANAGER |
| `pos_api.get_customer_loyalty` | **ĐÃ LÀM** (2026-12-23, M1): `_require_sale_role` — CASHIER, MANAGER |
| `pos_api.create_customer` | **ĐÃ LÀM** (2026-12-23, M1): `_require_sale_role` — CASHIER, MANAGER |
| `pos_api.create_draft_order` | **ĐÃ LÀM** (2026-11-17): `_require_sale_role` — CASHIER, MANAGER, System Manager, Administrator |
| `pos_api.preview_pricing` | **ĐÃ LÀM** (2026-12-23, M1): `_require_sale_role` — CASHIER, MANAGER |
| `pos_api.get_orders` | **ĐÃ LÀM** (2026-11-20): `_require_sale_role`; `scope="history"` chỉ MANAGER (`_order_scope`) |
| `pos_api.get_orders_summary` | **ĐÃ LÀM** (2026-11-20): như `get_orders`; `old_drafts` chỉ tính cho MANAGER |
| `pos_api.get_order_detail` | **ĐÃ LÀM** (2026-12-07): `_require_pos_role` + phạm vi chi nhánh (§2f); trả cờ `can_cancel_draft`, `can_cancel_paid`, `resolve_outcomes` |
| `pos_api.pay_cash` | **ĐÃ LÀM** (2026-11-17): `_require_sale_role`; + phạm vi chi nhánh (2026-12-07); 2026-12-10: giá dòng phải khớp bảng giá hiện tại (Q9), chặn khi đơn "Cần xử lý" (Q3c), thử lại khi xung đột khóa (M3) |
| ~~`pos_api.resolve_payment_review`~~ | **ĐÃ GỠ** (2026-12-15): không còn nút thu bù / xác nhận / hoàn tiền; chuyển khoản lệch chỉ gắn cờ "Cần xử lý", xử lý tay ngoài hệ thống (`sepay.md` §3d) |
| ~~`pos_api.get_shift_payment_adjustments`~~ | **ĐÃ GỠ** (2026-12-15) cùng phần hoàn tiền mặt của ca ở màn đóng ca / POS Shift Report |
| `pos_api.cancel_draft_order` | **ĐÃ LÀM** (2026-11-17): `_require_sale_role`; 2026-12-07: phạm vi chi nhánh, người tạo / chủ ca, nháp ca cũ chỉ quản lý (§2f); 2026-12-15: đơn "Cần xử lý" hủy được khi `force=1` (sau khi hoàn tay). Chưa làm: `force=1` chỉ MANAGER |
| `pos_api.cancel_paid_order` | **ĐÃ LÀM** (2026-12-07): POS MANAGER (bếp Chưa làm, ca đang mở) / SM / Administrator (bỏ qua điều kiện); lý do bắt buộc (§2f) |
| `pos_api.generate_qr` | **ĐÃ LÀM** (2026-12-07): `_require_sale_role` + phạm vi chi nhánh |
| `pos_api.close_qr` | **ĐÃ LÀM** (2026-12-15, POST): `_require_sale_role` + phạm vi chi nhánh; "Đang chờ" → "Đã đóng", tắt QR màn khách (`customer_display.md` §2) |
| `pos_api.get_payment_alerts` | **ĐÃ LÀM** (2026-12-15): `_require_sale_role`; chỉ đơn do chính người gọi tạo, POS Profile của người gọi (`sepay.md` §3d) |
| `customer_order_api.download_payment_qr` | Guest + token phiên (2026-12-15): chỉ đơn của phiên, URL ảnh do server ghép (`order-qr.md` §8) |
| `pos_api.get_serve_queue` | **ĐÃ LÀM** (2026-11-23): `_require_sale_role`, lọc POS Profile của người gọi (§7b). `confirm_pickup` đã bỏ |
| `pos_api.get_status_board` | **ĐÃ LÀM** (2026-12-23, M1): `_require_pos_role` — KITCHEN, CASHIER, MANAGER |
| `pos_api.get_kitchen_orders` | ĐÃ LÀM (§7) — lọc theo `KITCHEN_TABS_BY_ROLE` |
| `pos_api.set_kitchen_status` | ĐÃ LÀM (§7) — theo `KITCHEN_TRANSITIONS_BY_ROLE`; đơn đã kết thúc → từ chối (2026-11-20); + phạm vi chi nhánh (2026-12-07) |
| `pos_api.resolve_open_order` | **ĐÃ LÀM** (2026-11-20): `_require_sale_role` (§2d); đơn đã gộp chỉ manager. 2026-12-07: bước theo trạng thái, thu ngân chỉ ca mình, phạm vi chi nhánh (§2f) |
| `pos_invoice_hooks.get_status_board_orders` | **ĐÃ LÀM** (2026-12-23, M1): `_require_pos_role` — KITCHEN, CASHIER, MANAGER |
| `sepay.generate_qr_for_invoice` | **Không còn whitelisted** (2026-12-07) — chỉ gọi nội bộ từ `pos_api.generate_qr` / `customer_order_api` |
| `sepay.sepay_webhook` | Guest (giữ) — xác thực chữ ký **HMAC-SHA256** (`X-SePay-Signature` / `X-SePay-Timestamp`, secret `Branch.sepay_webhook_secret`, từ 0.2.0; `sepay.md` §1) |
| `customer_display_api.*` | **ĐÃ LÀM** (2026-11-24): `_require_sale_role`, chỉ trạng thái của chính user + POS Profile của người gọi (`customer_display.md`) |
| `customer_order_api.*` | Guest — kiểm tra token phiên khách, không dùng role (`order-qr.md`) |
| `order_status_api.*` (màn theo dõi đơn `/pos/status`) | **ĐÃ LÀM** (2026-11-27, test Pass `c4ee619`): `_require_pos_role` (KITCHEN, CASHIER, MANAGER); Cashier / Kitchen chỉ profile mình thuộc (`require_membership`), quản lý chọn profile; chỉ đọc, dữ liệu rút gọn (`order_status.md`) |

`get_pos_config` được gọi lúc tải mọi màn /pos kể cả Kitchen, nên phải cho KITCHEN.

**Rủi ro đã biết — "không làm đợt này" (chủ dự án quyết định 2026-12-10, sau test "phá" `selfcheck/chaos_*.py`):**
- **M1 — cổng role của API: ĐÃ LÀM 2026-12-23.** 9 hàm (`get_pos_config`, `get_menu_items`, `get_buzzers`, `search_customers`, `get_customer_loyalty`,
  `create_customer`, `preview_pricing`, `get_status_board`, `pos_invoice_hooks.get_status_board_orders`) trước đây gọi được bởi mọi user đăng nhập; nay kiểm
  role như bảng trên. Web khách `/order` chạy dưới Guest nên gọi lõi nội bộ `pos_api._create_customer` (không whitelisted), không gọi `create_customer`.
  Còn lại: `get_status_board*` vẫn trả đơn mọi chi nhánh cho role POS (frontend không dùng). Kiểm: `kitchen_desk_check` mục 5, `chaos_perms` D19.
- **M2 — đơn trùng ở /order:** bấm đúp / gửi lại song song cùng phiên tạo nhiều đơn nháp (vượt `MAX_OPEN_DRAFTS` khi song song). `chaos_qr` B9 ghi INFO.
- **H2 — tạo POS Invoice ngoài API MYPOS:** thu ngân (có Create / Submit POS Invoice) tạo + submit đơn qua REST với giá tùy ý. Đường thu tiền của MYPOS
  (`pay_cash`, webhook) đã kiểm giá (Q9) nhưng submit thẳng qua REST thì không. `chaos_perms` D20f ghi INFO.
- **A5a — đóng ca song song nhiều chi nhánh** (chủ dự án chấp nhận 2026-12-10, không viết API đóng ca riêng, không đổi luồng đóng ca): hai POS Closing
  Entry submit cùng lúc có thể lỗi MariaDB 1020 "Record has changed since last read in table 'tabSeries'" (ERPNext đánh số chứng từ gộp đơn trong cùng
  bảng `tabSeries`). [Inference, theo cơ chế rollback theo request của Frappe; sau A5a các kiểm toàn vẹn của `chaos_branches` (GL cân, tổng thanh toán, mỗi profile ≤ 1 ca mở) vẫn PASS] phiếu bị rollback cả giao dịch, không ghi nửa chừng; bấm đóng ca lại là xong. Chưa kiểm trường hợp ca ≥ 10 đơn (ERPNext gộp bằng job nền). Form POS Closing Entry báo tiếng Việt
  "Hệ thống đang bận, vui lòng bấm đóng ca lại." (`public/js/pos_closing_entry.js`, bắt `QueryDeadlockError` / `QueryTimeoutError` chỉ khi đang ở form
  này). `chaos_branches` A5a vẫn FAIL có chủ đích (ghi nhận rủi ro).

**Tồn đọng nghiệp vụ — pending (chủ dự án quyết định 2026-12-15):**
- **Pha nhầm / khách không nhận:** ĐÃ LÀM 2026-12-25 cho đơn "Đã làm" (hủy + tạo lại trong một giao dịch, phiếu hao hụt — `cancel_prepared.md`).
  Còn tồn đọng: voucher đền bù; ghi hao hụt khi kết thúc đơn "Khách không nhận" / "Không thực hiện được" không qua hủy đơn.
- **Tồn kho topping / đường / đá:** không quản lý. Topping là phụ thu (dòng "Phụ thu tùy chọn món" trong Thuế và phụ phí, `options.md` §9), không trừ
  nguyên liệu topping; đường / đá trừ theo định mức cố định của Product Bundle, không theo mức chọn. Khảo sát + 2 phương án (Item topping / phiếu xuất
  kho theo ánh xạ) ghi ở `options.md` §9c; chưa làm vì cần nhiều nghiệp vụ và đổi code lớn.

## 9. Trả đơn (0.5.0, `returns.md`)

- `return_api.*` (`get_return_options`, `preview_return`, `return_order`): **POS CASHIER + quản lý** (POS MANAGER / System Manager / Administrator;
  đổi 2026-12-05 từ "chỉ quản lý") — hằng `return_api.RETURN_ROLE_KEYS`, kiểm ở server. POS KITCHEN → PermissionError. Đơn phải thuộc POS Profile của
  người gọi (thu ngân: phải nằm trong Applicable for Users), trong ca đang mở. Bảng role × thao tác: `returns.md` §1. Không thêm quyền DocType (chứng từ
  trả tạo bằng `ignore_permissions` dưới user thu ngân của ca, sau khi kiểm quyền ở API).
- Chứng từ trả POS Invoice ngoài MYPOS bị chặn cho MỌI role (guard ở validate). CASHIER / MANAGER có create + submit Sales Invoice (`PERMS`, đóng ca
  cần — §2f); không role MYPOS nào có Cancel POS Invoice.
- 2026-12-07 (§2f): thu ngân chỉ trả đơn của ca mình (chủ ca); thu ngân khác cùng chi nhánh → PermissionError (`order_rules.return_actor_block`).

## 10. Mua hàng cho chi nhánh (0.5.0)

- **Quyền** (`PERMS`, §2): POS MANAGER tạo / submit Purchase Order → Purchase Receipt → Purchase Invoice → Payment Entry; Cancel + Amend CHỈ
  Purchase Order (ngoại lệ Van yêu cầu); không Delete ở đâu. Đã chạy thật (2026-12-05, rollback, Manager NH): chuỗi trên chạy được chỉ với quyền ở
  §2 + lookup 0.4.0, **không cần thêm Select / Read nào khác**. Các ô tùy chọn trên form KHÔNG có quyền (để trống được; muốn dùng thì cấp Select + Read
  qua `PERMS`): Project, Tax Category, Purchase Taxes and Charges Template, Shipping Rule, Incoterm, Payment Terms Template / Payment Term, Terms and
  Conditions, Material Request, Supplier Quotation, Batch, Quality Inspection... Client chỉ đọc Single Buying Settings (đã cấp).
- **Giới hạn chi nhánh = User Permission** (cấu hình theo user, seed s26):

  | Allow | applicable_for (thêm 0.5.0) | Giá trị |
  |---|---|---|
  | Warehouse | Purchase Order, Purchase Receipt, Purchase Invoice | kho chi nhánh |
  | Cost Center | Purchase Order, Purchase Receipt, Purchase Invoice, Payment Entry, Stock Entry | Cost Center chi nhánh |
  | Account | **chỉ** Payment Entry | 6 TK chi nhánh + TK phải trả mặc định Company (dùng chung) |
  | Mode of Payment | Payment Entry, Purchase Invoice, Purchase Order | Cash + QR Bank Transfer của chi nhánh |

  Không áp Account cho PO / PR / PI (`credit_to` = Creditors, `expense_account` có TK dùng chung như Stock Received But Not Billed → chặn nhầm).
  Supplier / Supplier Group dùng chung: không giới hạn (đúng thiết kế).
- **Cơ chế Frappe 16.61 (đã đọc mã + chạy thật)**: mở / lưu / submit phiếu kiểm User Permission trên MỌI ô Link của đầu phiếu VÀ dòng con
  (`permissions.has_user_permission`, applicable_for = DocType cha); danh sách + report (`build_match_conditions`) chỉ xét ô ĐẦU PHIẾU, mỗi ô
  "trống hoặc thuộc danh sách" (Strict = 0), các ô ghép AND. Payment Entry của B (`paid_from` = TK B) không hiện với Manager A.
- **Hook đầu phiếu** (`purchase_hooks/branch_header.py`, doc_events `validate` của PO / PR / PI / Payment Entry / Stock Entry; bỏ qua System Manager /
  Administrator và user không bị User Permission): tự điền Kho / Cost Center đầu phiếu (user chỉ có một giá trị được phép, hoặc mọi dòng cùng giá trị);
  dòng có Cost Center trống / = mặc định công ty ngoài quyền (ERPNext điền "Main - LC" vào dòng hàng → Submit bị chặn, đã chạy thật) → lấy theo đầu
  phiếu; vẫn trống → lỗi "Thiếu kho đầu phiếu" / "Thiếu Cost Center". Bắt buộc: PO / PR / PI Kho + Cost Center; Payment Entry Cost Center; Stock Entry
  ít nhất một kho đầu phiếu + Cost Center.
- **Loyalty Point Entry** (`purchase_hooks/loyalty_perm.py`, `permission_query_conditions` + `has_permission`): POS MANAGER (không phải System Manager)
  chỉ thấy dòng có hóa đơn (POS Invoice / Sales Invoice) thuộc POS Profile đọc được theo User Permission; dòng không có hóa đơn → chỉ Admin.
- **Còn KHÔNG giới hạn chắc chắn** (selfcheck `purchase_access_check` in WARN):
  - Phiếu trống ô đầu phiếu do Admin tạo hoặc tạo trước bản này: hiện trong DANH SÁCH / report của mọi Manager (mở phiếu vẫn bị chặn nếu dòng con
    thuộc chi nhánh khác). Admin tạo phiếu cho chi nhánh: điền Kho + Cost Center đầu phiếu.
  - Stock Entry chuyển kho giữa hai chi nhánh: Manager không submit được (kho bên kia bị chặn) → Admin làm.
  - Purchase Invoice "Is Paid" chọn `cash_bank_account` của chi nhánh khác: không chặn bằng Account; chỉ chặn qua Mode of Payment khi có chọn mode.
    [Unverified] chưa chạy thật ca này.
  - Manager thiếu User Permission → thấy mọi chi nhánh (như 0.4.0).
- **Loyalty Program** (2026-12-05, link ở workspace Manager): Manager CHỈ XEM (S R có sẵn từ 0.4.0, không thêm quyền), không có User Permission.
  Form cần: Customer Group, Territory, Company, Cost Center (S R) + Account (đã có) — đủ; Project (ô tùy chọn) không cấp. Đã chạy thật
  (`purchase_access_check` P10): Manager mở danh sách + form (cả chương trình có gắn Project) không lỗi quyền, sửa / tạo mới bị chặn.
