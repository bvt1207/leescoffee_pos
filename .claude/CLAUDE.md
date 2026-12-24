# CLAUDE.md — Leescoffee POS (leescoffee_pos)

> File này là bộ não của dự án. Claude Code đọc file này đầu mỗi phiên làm việc để
> hiểu bối cảnh mà không cần giải thích lại. Xem mục 9 để biết quy tắc tự bảo trì
> file này: từ nay Claude Code tự cập nhật, Van không chỉnh tay.
>
> **Từ 2026-11-27: app chính là `mypos/`** (app `mypos`, module `MYPOS`, port từ `leescoffee_pos/`, branch `mypos-port`) — xem **mục 13** (`.claude/rules/mypos-app.md`).
> `leescoffee_pos/` và `.claude/rules/leescoffee_pos/` CHỈ ĐỌC (tham khảo lịch sử); quy tắc hiện hành nằm ở `mypos/docs/` và `mypos/CLAUDE.md`.

## 1. Bối cảnh dự án

- Đây là đồ án/khóa luận tốt nghiệp: xây dựng module quản lý bán hàng tại điểm bán
  (POS) cho doanh nghiệp F&B, chạy trên nền ERPNext (Frappe Framework).
- Trường hợp thực tế dùng để thiết kế và demo: **Lee's Coffee** (chuỗi cà phê).
- Đề cương nộp trường dùng tên chung "Xây dựng hệ thống quản lý bán hàng tại điểm bán
  cho doanh nghiệp F&B dựa trên nền tảng ERPNext" — không nêu tên Lee's Coffee, không
  nêu AI trong tên đề tài. Bản thiết kế/demo thực tế vẫn nhắm vào Lee's Coffee và có
  thể mở rộng thêm các phần nâng cao sau khi đề cương được duyệt.
- Dự án cá nhân, ưu tiên: đúng nghiệp vụ, chạy được thật để demo hội đồng, có tài
  liệu rõ ràng để viết báo cáo khóa luận.

## 1b. Nguyên tắc đa dụng (white-label) — RẤT QUAN TRỌNG

Đây là sản phẩm POS dùng chung cho nhiều doanh nghiệp F&B, không phải app riêng cho
Lee's Coffee. **Lee's Coffee chỉ là dữ liệu demo** để trình bày trước hội đồng, sau
này Van sẽ triển khai hệ thống này cho các doanh nghiệp F&B khác nữa.

- **Tuyệt đối không hardcode** tên "Lee's Coffee"/"leescoffee", logo, banner, màu
  thương hiệu hay bất kỳ nội dung đặc thù nào của Lee's Coffee vào code, template,
  hay asset tĩnh (frontend lẫn backend).
- Mọi thông tin thương hiệu (tên quán, logo, banner, màu chủ đạo...) phải là **dữ
  liệu cấu hình** đọc từ **`Branch`**, không phải giá trị viết chết trong code.
  - **`Branch` là nguồn cấu hình duy nhất** (từ 2026-11-08): thương hiệu (`brand_name`,
    `brand_logo`, `brand_phone`, `brand_address`; `brand_banner` đã bỏ 2026-11-25 — ảnh banner lấy từ DocType
    `MYPOS Banner`), SePay (`sepay_*`) và `company`. Chi nhánh lấy từ `POS Profile.branch`: POS Profile đang bật
    **bắt buộc có Branch** và **mỗi Branch tối đa một POS Profile đang bật** (chặn khi lưu, 2026-11-25, đã test Pass
    `61473b5`, `26754ee`, `740584b`; checklist cấu hình cửa hàng: `branch.md` §5). Code
    **không còn `Leescoffee POS Settings`** (đã xóa khỏi repo; patch
    `patches/v1_remove_pos_settings.py` xóa DocType + bản ghi Single trên DB).
    Chi tiết: `.claude/rules/leescoffee_pos/branch.md`.
- Giao diện thiết kế theo phong cách quán cà phê nói chung (đẹp, chuyên nghiệp, đủ
  tốt để demo) — không thiết kế riêng theo bộ nhận diện của Lee's Coffee.
- Dữ liệu mẫu để test/demo (tên món, giá, logo Lee's Coffee...) nhập qua Desk UI
  hoặc fixtures dữ liệu demo — không nhúng cứng vào source code của app.
- Tên app kỹ thuật hiện tại (`leescoffee_pos`) và App title ("Leescoffee POS") chỉ
  là tên đặt lúc khởi tạo, không bắt buộc đổi ngay — nhưng nếu về sau cần dùng lại
  cho khách hàng khác, nên cân nhắc đổi sang tên trung tính hơn.
- *Lưu ý: `allow_bulk_edit: 1` đã thêm vào field `items` của MYPOS Menu (tương tác Download/Upload Frappe).*

## 2. Nền tảng, công nghệ & nguyên tắc kiến trúc

| Hạng mục            | Giá trị                                                                      |
| ------------------- | ---------------------------------------------------------------------------- |
| Platform            | ERPNext v16 (Frappe Framework — DocType, workflow, permission, REST API)     |
| Backend             | Python (Frappe Framework)                                                    |
| Frontend POS        | React + TypeScript (TSX) — app riêng, không dùng frontend có sẵn của ERPNext |
| App name (kỹ thuật) | `leescoffee_pos`                                                             |
| App title           | "Leescoffee POS"                                                             |
| Publisher           | BVTHACH                                                                      |

**Nguyên tắc kiến trúc quan trọng nhất — không được vi phạm:**
ERPNext là hệ điều hành bên dưới. **Giữ nguyên và tận dụng tối đa các DocType lõi có
sẵn**, đặc biệt là **`POS Invoice`** — đây là doctype giao dịch chính mà quầy bán
hàng thực tế tạo ra (đã có 164 bản ghi thật đang chạy trên bench), **không phải**
`Sales Invoice`. Các doctype lõi khác cần giữ nguyên: `Customer`, `Item`,
`POS Profile`, `POS Opening Entry`, `POS Closing Entry`, `Payment Entry`, `Stock`,
`Mode of Payment`. Module `leescoffee_pos` **chỉ mở rộng thêm**, không thay thế các
DocType bán hàng/kế toán chuẩn. Lý do: (1) đúng với tên đề tài "dựa trên nền tảng
ERPNext", (2) tận dụng được kế toán/kho có sẵn, (3) khối lượng code ít hơn nhiều so
với viết lại toàn bộ hệ thống bán hàng.

**Ghi chú quan trọng về vòng đời:** `POS Invoice` đã có sẵn field `status` chuẩn của
ERPNext (Draft → Paid → Consolidated, hoặc Return/Cancelled...) — dùng cho mục đích
thanh toán/kế toán, **giữ nguyên, không đụng vào**. Vòng đời pha chế
(`Đang pha chế: Chưa làm → Đã làm → Đã hoàn thành`, xem mục 3) phải nằm ở **1 Custom
Field riêng** (`custom_kitchen_status`) trên `POS Invoice`, không dùng chung field
`status` gốc, tránh xung đột với logic có sẵn của ERPNext. Validate chỉ cho set
`custom_kitchen_status` khi `status == "Paid"` (chính xác hơn `docstatus == 1`, vì
`docstatus == 1` cũng bao gồm cả Consolidated/Return). `POS Invoice` sau khi đóng ca
được ERPNext tự gộp vào `Sales Invoice` qua `POS Invoice Merge Log` — cơ chế có sẵn,
không cần động vào.

Khi cần dữ liệu mới không có sẵn trong ERPNext (loại đơn, kênh đặt món, trạng thái
pha chế, thẻ bàn...), thứ tự ưu tiên:

1. Custom DocType **mới hoàn toàn**, đặt đúng `module = Leescoffee POS` khi tạo, để
   file JSON nằm trong app (đi theo git bình thường) — **không phải Custom DocType
   rời trong DB**.
2. Chỉ dùng Custom Field (gắn lên DocType chuẩn như **`POS Invoice`**) khi thực sự
   cần thêm thuộc tính — ví dụ `order_type`, `order_channel`, `custom_kitchen_status`,
   Link tới thẻ bàn. Phải export qua **fixtures** trong `hooks.py` để đi theo git —
   xem mục 6.

## 3. Mô hình nghiệp vụ — giai đoạn hiện tại (2 luồng)

Đã tách sang `.claude/rules/business-model.md` (2026-11-27, nguyên văn): 2 luồng Take Away / Dine In tại quầy, `order_type` / `order_channel`,
payment-gated `custom_kitchen_status`, thẻ bàn, phân quyền màn POS, tùy chọn món, web QR, CTKM, khách vãng lai, màn khách, `payment_status`,
workspace, `/pos/status`, giảm tải poll.

## 3b. Định hướng mở rộng — Kênh QR (app riêng, làm SAU giai đoạn hiện tại)

Đây là 1 **app Frappe riêng, kết nối với app lõi này**, không gộp chung vào giai
đoạn hiện tại. Ghi lại đây để không quên thiết kế, nhưng **chưa triển khai ngay**.

> **Cập nhật 2026-11-14 (quyết định Van):** Takeaway QR + Dine In QR bản cơ bản làm NGAY trong app lõi
> (`api/customer_order_api.py`, mã `MYPOS Order QR` theo Branch, `order_channel = "QR"`), không tách app riêng.
> Bản này không có số bàn, không VIP, không OTP (không đổi điểm). Các phần đó vẫn để sau. Chi tiết: `order-qr.md`.

- **Takeaway QR**: khách tự đặt món mang đi qua QR → thanh toán trên điện thoại →
  hệ thống tạo đơn thật sau khi thanh toán thành công → khách nhận thông báo khi
  đơn xong → **tự xuống quầy lấy** (giống cơ chế gọi số của Take Away hiện tại).
- **Dine In QR**: QR gắn theo từng bàn, có **đính kèm số bàn** khi quét. Mặc định:
  khi có thông báo đơn xong, khách **tự biết xuống quầy lấy** — giống Takeaway QR.
- **Ngoại lệ khách VIP** (chỉ Dine In QR): nếu khách/bàn được đánh dấu VIP, hệ thống
  báo cho **nhân viên chủ động mang đồ uống tới tận bàn** thay vì khách tự xuống
  lấy. Cần: (a) field/flag đánh dấu VIP (Customer hoặc phiên đặt món), (b) logic rẽ
  nhánh ở bước thông báo hoàn thành.
- Định danh khách qua SĐT (tìm-hoặc-tạo Customer theo SĐT, không OTP ở bản đầu) cho
  bất kỳ kênh QR nào.

## 4. Định hướng phát triển & môi trường làm việc

- Hiện trạng: xem checklist mục 7 và `.claude/docs/task_handoff.md`.
- Cách tiếp cận: làm từng phần nhỏ nhất một, theo đúng thứ tự phụ thuộc (mục 7).
- Frontend React/TSX cho POS phát triển riêng, gọi REST API của Frappe (hoặc nhúng
  qua Frappe Web Page nếu tiện hơn khi demo) — chưa chốt cứng, quyết định khi bắt
  đầu phần frontend.

**Ràng buộc môi trường làm việc — RẤT QUAN TRỌNG:** Claude Code chạy trong thư mục
`PROJECTPOS`, **bên ngoài** Frappe bench thật (`frappe-benchver16`). Đây không phải
site ERPNext đang chạy.

- **Không tự ý chạy** `bench migrate`, `bench install-app`, hay bất kỳ lệnh cần site
  thật đang hoạt động.
- Đưa code vào chạy thật diễn ra **thủ công, ngoài phạm vi Claude Code**: Van tự
  review commit, tự đẩy lên GitHub, tự copy vào `frappe-benchver16/apps/leescoffee_pos`,
  tự chạy lệnh bench trên bench thật.
- **Sau mỗi task, luôn để lại mục "Lệnh cần chạy thủ công"** liệt kê chính xác lệnh
  Van cần chạy trên bench thật.
- **Git**: Claude Code **tự `git commit`** sau mỗi task hoàn thành (message rõ
  ràng). **Không tự `git push`** — Van tự xem diff rồi mới đẩy lên GitHub.

**Quy trình đồng bộ code (PROJECTPOS → bench thật):** `PROJECTPOS` và
`frappe-benchver16/apps/leescoffee_pos` là **2 thư mục tách biệt**, không chung git
repo — đồng bộ bằng **copy thủ công**, không phải `git pull`.

1. Claude Code hoàn thành task, tự `git commit` tại `PROJECTPOS`.
2. Van xem diff, tự `git push` lên GitHub.
3. Van tự copy các file đã đổi sang `frappe-benchver16/apps/leescoffee_pos`.
4. Van tự chạy lệnh bench cần thiết trên bench thật.

Vì là copy tay, Claude Code cần: (a) sau mỗi task, liệt kê rõ **danh sách file đã
tạo/sửa** (đường dẫn đầy đủ) — không nói chung chung; (b) không tự xóa/đổi tên file
đã có nếu không cần thiết, vì Van không đồng bộ bằng git nên khó phát hiện.

## 5. Quy ước code & quy tắc tổng quát

- Quy ước chi tiết được lưu trong `.claude/rules/` (xem file cụ thể).
- Tên DocType, field: tiếng Anh, snake_case cho fieldname (`order_type`, `order_channel`), Title Case cho DocType name (`MYPOS Buzzer`).
- **Tiền tố DocType mới: `MYPOS`** (2026-11-15): `Leescoffee Menu` / `Leescoffee Menu Item` / `Leescoffee Buzzer` đã đổi
  thành `MYPOS Menu` / `MYPOS Menu Item` / `MYPOS Buzzer` (patch `v1_rename_mypos_doctypes`, [pre_model_sync], **đã test Pass**:
  `fb935d7`, `0b35c20`, `c78d4e4`). Giữ module `Leescoffee POS`, package `leescoffee_pos`, tên method API, route.
  Đổi tên DocType: `frappe.rename_doc` (v16 không có `ignore_permissions`) + SQL sửa phần sót; xóa tay thư mục doctype cũ
  trên bench trước khi migrate.
- Mọi DocType mới của app phải chọn đúng `Module = Leescoffee POS`.
- Business logic đặt trong `leescoffee_pos/leescoffee_pos/doctype/<doctype>/...py` theo đúng convention chuẩn của Frappe.
- Document Events (before_insert, validate, on_submit...) khai báo tập trung trong `hooks.py`, trỏ tới file logic riêng.
- **Không hardcode** tên quán, logo path, banner, hay bất kỳ chuỗi/asset đặc thù nào của Lee's Coffee trong component React hay Python — luôn đọc từ `Branch` (mục 1b).
- **Checklist bắt buộc cho mọi file DocType JSON** (lỗi thực tế đã gặp, dễ tái diễn):
  - Phải có `"doctype": "DocType"` ở gốc file — thiếu dòng này gây lỗi `KeyError: 'doctype'` khi chạy `bench migrate`.
  - Giá trị `fieldtype` phải đúng casing chuẩn Frappe (Title Case): `Section Break`, `Link`, `Data`, `Check`, `Select`, `Password`, `Attach Image`, `Small Text`...
  - Trước khi báo "xong", tự rà lại toàn bộ file JSON vừa tạo theo đúng 2 điểm trên.
- **Đường dẫn import module**: mọi đường dẫn import trỏ vào code bên trong thư mục module (doctype/, hoặc các thư mục con khác cùng cấp) bắt buộc viết đủ `leescoffee_pos.leescoffee_pos.<đường dẫn>`, không viết tắt 1 cấp `leescoffee_pos.<đường dẫn>`.
  (Ví dụ: `leescoffee_pos.leescoffee_pos.doctype.pos_invoice_hooks.pos_invoice_hooks.PosInvoiceHooks.on_submit`).

- **Native lifecycle method vs doc_events** (checklist mới):
  - Native Document lifecycle method (validate, before_save, on_update, on_submit...)
    viết trực tiếp trong class kế thừa Document → Frappe tự gọi. **KHÔNG đăng ký lại trong hooks.py -> doc_events**.
  - Custom cross-cutting logic cần hook từ app (như POS Invoice) → dùng doc_events.
  - Frappe v16 resolve doc_events theo "module.attribute" — KHÔNG reference trực tiếp "module.ClassName.method".
    Giữ class để tổ chức logic, nhưng expose thêm module-level wrapper function cùng tên sự kiện, mỗi hàm chỉ
    gọi lại method tương ứng trên class. hooks.py chỉ reference tới wrapper này.
  - DocType thuần cấu hình (như MYPOS Menu Item), không có custom lifecycle logic → không thêm doc_events chỉ để cho có.
- Ví dụ trong mục này viết `...PosInvoiceHooks.on_submit` để minh họa đường dẫn đầy đủ;
  `hooks.py` thực tế reference module-level wrapper `...pos_invoice_hooks.on_submit`.
- **Tên module (đã thống nhất 2026-11-08):** chữ `module` của mọi DocType/Workspace phải **khớp chính xác** `Leescoffee POS` (như `modules.txt`, Module Def). Lệch chữ → user không phải Administrator bị PermissionError khi vào các workspace MYPOS (`/desk/mypos-*`), vì `allowed_modules` lấy từ `module` của các DocType user có quyền Read.
  Mỗi khi sửa `module` trong JSON, thêm/tăng `"modified"` để migrate nạp lại.

## 6. Triển khai & fixtures

- Custom Field gắn lên DocType chuẩn của ERPNext phải khai báo trong `fixtures` của
  `hooks.py` và chạy `bench export-fixtures` để sinh file JSON commit vào git.
  Custom DocType mới hoàn toàn thì **không cần** fixtures.
- **Hiện trạng `hooks.py` (giữ nguyên, quyết định của Van):** `fixtures` đang export
  thêm 3 DocType của app (`MYPOS Buzzer`, `MYPOS Menu`,
  `MYPOS Menu Item`) bên cạnh Custom Field của `POS Invoice`,
  `POS Invoice Item`, `POS Profile`, `Branch`, `Customer.mobile_number`. Đây là ngoại lệ
  so với nguyên tắc trên — không tự xóa các dòng này.
- **Role & quyền (2026-11-12):** 3 role `POS CASHIER` / `POS KITCHEN` / `POS MANAGER` qua fixture
  `role.json`; quyền DocType **chỉ** qua patch `v1_create_pos_roles` (+ `after_install` cho cài
  mới), **không** dùng fixture `Custom DocPerm`. Bảng quyền, role ERPNext đi kèm MANAGER, ghi chú
  phân quyền API: `.claude/rules/leescoffee_pos/roles.md`.
- Không commit `site_config.json`, API key SePay, hay bất kỳ secret nào — dùng
  `bench set-config` hoặc biến môi trường trên từng site.
- Trước khi coi 1 phần là "xong": đây là bước Van tự làm trên bench thật (cài lại
  trên site sạch nếu nghi ngờ phụ thuộc ngầm) — Claude Code không tự làm được bước
  này, chỉ cần viết code đúng chuẩn và để lại danh sách lệnh cần chạy và test case
  (mục 9).

## 7. Lộ trình — Giai đoạn hiện tại (Take Away quầy + Dine In quầy/thẻ bàn)

Quy ưữc: chỉ tick `[x]` sau khi Van duyệt task (mục 9).

- [x] DocType cấu hình gốc `Leescoffee POS Settings` (Single DocType) — chi nhánh
      mặc định, thông tin thương hiệu dạng cấu hình. **Đã test Pass**. *Đã ngưng dùng
      (2026-11-08): code chỉ đọc Branch; DocType đã xóa (giai đoạn 2, patch
      `v1_remove_pos_settings`) — **Đã test Pass** (`b2e1614`).*
- [x] `MYPOS Buzzer` (tên cũ `Leescoffee Buzzer`, Custom DocType) + Custom Field trên `POS Invoice`
      (`order_type`, `order_channel`, `custom_kitchen_status`, `buzzer`). **Đã test Pass**.
- [x] Branch — thông tin từng chi nhánh, cấu hình SePay riêng theo chi nhánh nếu cần
      (không còn fallback Settings). **Đã test Pass**. Thêm field `company` và bỏ
      phụ thuộc Settings (2026-11-08) — **Đã test Pass** (`1b92c1a`, `b041c8e`).
- [x] Tích hợp thanh toán SePay tại quầy — sinh VietQR động, xác nhận qua webhook, dùng native ERPNext POS Invoice.payments flow (xóa create_payment_entry())
      **Đã test Pass** (TC1-TC5, duplicate webhook trả về `{success: true, already_processed: true}`)
- [x] `MYPOS Menu` + `MYPOS Menu Item` DocType (tên cũ `Leescoffee Menu` / `Leescoffee Menu Item`) — chọn Price List, child table
      load Item/Item Price tự động, phân biệt Template/Variant, loại Stock/Service theo
      `is_stock_item`. **Đã test Pass**. (Chi tiết logic: `.claude/rules/leescoffee_pos/menu.md`)
- [x] Status board: Đang làm / Hoàn thành cho cả Take Away và Dine In, gọi tên/số
      hoặc thẻ bàn khi xong
- [ ] Frontend React/TSX cho POS: chọn món, chọn loại đơn, thanh toán — giao diện
      phong cách quán cà phê tổng quát, không hardcode branding Lee's Coffee
- [ ] Màn hình pha chế (barista screen)
- [x] Web đặt món QR giai đoạn 1 (backend): DocType `MYPOS Order QR`, `customer_order_api.py` (token
      phiên HMAC, rate limit, cô lập đơn theo phiên, không đổi điểm), job dọn đơn Draft QR, webhook SePay
      xác thực API key + idempotent + save/submit dưới Administrator. **Đã test Pass** (self-test 65/65;
      `d64e1d7`, `948d1bc`, `99fdf30`, `17b5d85`, `fa4844e`). Rule: `.claude/rules/leescoffee_pos/order-qr.md`
- [ ] Web đặt món QR giai đoạn 2 (frontend `/order`): đăng nhập, menu + option, giỏ + preview, QR thanh toán,
      "Đơn của tôi" + banner sẵn sàng, chip "QR" ở Orders/Kitchen. Đã test Pass từng phần: webhook Draft → Paid
      (`d563ed8`); "Đơn của tôi" theo khách + giỏ localStorage + Thoát/F5 (self-test `run_order_history_selftest`,
      `4e9629b`, `fbbc4ac`); giao diện mới + banner carousel MYPOS Banner (2026-11-25, đợt 1 + 2, `ee66aa6`, `5f1fe0d`).
      Chờ test: giảm request (`a1d75c9`), chip QR màn nhân viên
- [x] Màn hình khách `/pos/customer` + DocType `MYPOS Banner`: banner 5 giây, món + tổng tiền (CTKM, phụ thu, đổi điểm),
      VietQR, thanh toán thành công (phải thu 0). **Đã test Pass** (`d13b37c`, `4d06ddd`). Rule: `.claude/rules/leescoffee_pos/customer_display.md`
- [ ] Chuẩn bị demo hội đồng, nhập dữ liệu Lee's Coffee qua Desk UI làm dữ liệu demo
- [x] Port sang app mới `mypos` (module `MYPOS`, Frappe / ERPNext 16.61, bench mới `~/frappe-bench`, site `local.com`): không còn chuỗi
      tên app cũ, Sidebar / màn Apps theo 16.61, bộ selfcheck chạy được khi site chưa có dữ liệu. **Đã test Pass 22/22** (2026-11-27,
      `check_everything`; `3747288`, `984aa69`). Chi tiết mục 13.
- [x] Dữ liệu demo cho site dev (`tools/seed/`, ngoài app mypos): dữ liệu nền (3 chi nhánh LC Nguyễn Huệ / Lê Lợi / Thủ Đức, kho,
      tài khoản, 6 Mode of Payment, 37 Item + 24 biến thể S/M/L, giá, tồn đầu kỳ, khách mẫu, NCC) + Giai đoạn 2 (3 thu ngân thử,
      POS Profile, MYPOS Menu). Chạy `run.py` độc lập (dry-run / trial / apply), không qua `bench execute`. **Đã test Pass** (2026-11-28,
      `82ddc6c` .. `351af7e`). Product Bundle (định mức) chưa nạp. Chi tiết: `tools/seed/README.md`
- [x] Sửa mypos: Mode of Payment chỉ theo bảng Payments của POS Profile (tiền mặt = Cash, QR / webhook / `/order` = Bank của profile),
      menu /pos chỉ theo Price List của profile. **Đã test Pass** (selfcheck 23/23 + bán thử 2026-11-28, `ae33380`).
      Rule: `mypos/docs/rules/pos_profile.md` §1b
- [x] Webhook SePay xác thực bằng HMAC-SHA256 (`X-SePay-Signature` / `X-SePay-Timestamp`, secret `Branch.sepay_webhook_secret`, lệch giờ
      ≤ 300 giây, chống phát lại) thay "API Key" (Frappe 16.61 trả 401); xóa field SePay cũ bằng patch `v1_remove_sepay_api_key`; bản **0.2.0**
      + `mypos/CHANGELOG.md`. **Đã test Pass** (selfcheck 25/25 + webhook thật qua Postman 2026-11-28, `a93cf2f`, `2d6dd46`).
      Rule: `mypos/docs/rules/sepay.md` §1
- [x] Tồn kho trên /pos + chặn bán vượt tồn + cờ "Gửi pha chế" (bản **0.3.0**): tồn khả dụng theo kho POS Profile (trừ đã bán chưa gộp + đơn nháp
      giữ chỗ; món Product Bundle = số ly tối đa theo định mức), server khóa Bin + chạy lại khi xung đột khóa (MariaDB 1020), độc lập Allow Negative
      Stock; webhook thiếu tồn -> giữ Draft + needs_review; Stock Ledger Entry tăng phiên bản; `MYPOS Menu Item.send_to_kitchen` (đơn không món pha chế
      -> "Đã làm" ngay). **Đã test Pass** (selfcheck 31/31, 2026-11-29, `0e14934`, `d7a33be`). Rule: `mypos/docs/rules/stock.md`
- [x] Dữ liệu test 0.3.0 (`tools/seed --stage 3`, s19 + s20-s27): cờ Gửi pha chế, 18 thẻ bàn NH/LL/TD, 3 nhóm tùy chọn (topping chỉ Trà /
      Trà sữa), 2 Pricing Rule theo món, 24 Product Bundle / 174 dòng, 6 user pha chế / quản lý @example.com + Applicable for Users +
      27 User Permission, tồn test (Stock Reconciliation đánh dấu Comment "SEED TEST STOCK"). Mật khẩu dev chỉ qua biến môi trường.
      **Đã apply + duyệt** (2026-11-29, `f78c98f`). Tồn đọng: Pricing Rule giảm % toàn hóa đơn chưa kiểm với mypos. Chi tiết: `tools/seed/README.md`
- [x] Điều hướng Desk Frappe 16.61 (bản **0.3.1**): Dock `mypos/dock/mypos/mypos.json` một dòng Sidebar "MYPOS" (rail trái), lọc role ở 4 mục
      Workspace của Sidebar (mục DocType / URL không lọc role nên không đưa vào Sidebar); bỏ 4 Desktop Icon + `desktop_icon_check`, thêm `dock_check`
      (vẫn 31 test); không cần patch (migrate tự dọn Desktop Icon mồ côi). **Đã test Pass** (2026-11-30, Van báo Pass, `c00e1c2`).
      Rule: `mypos/docs/rules/workspace.md` §2
- [x] Sửa mypos: dòng hàng tặng (Pricing Rule tặng hàng) hiện tên món thay vì mã — món có size "<món gốc> · <size>" — ở giỏ /pos, /order, chi tiết
      đơn, Pha chế, màn khách, hóa đơn; `gift_name_check` (32 test). Không đổi phiên bản. **Đã test Pass** (2026-12-04, Van báo Pass, `5eea3b8`).
      Tồn đọng: dòng tặng không mang cờ Gửi pha chế (coi là cần pha chế). Dữ liệu test: `tools/seed` s28_gift_rule (2 luật tặng, đã apply 2026-12-04).
      Rule: `mypos/docs/rules/options.md` §7
- [x] mypos **0.4.0** (gộp): card Reports cho Manager / Admin (POS Shift Report, POS Register, Stock Ledger, Stock Projected Qty — bản bọc
      `Branch Stock Projected Qty` cho Manager, General Ledger, Gross Profit) giới hạn chi nhánh bằng User Permission (Account / Cost Center /
      Warehouse / POS Profile), quyền mở report bằng Custom Role; Manager chỉ còn POS MANAGER (+ PERMS bù); seed s24 / s26 đã apply; sửa tên hàng tặng.
      **Đã test Pass** (2026-12-04, Van báo Pass, 34 selfcheck; `c0973e1`, `0de2cc0`, `dc7ade3`, `f9bfb52`). Rule: `mypos/docs/rules/reports.md`
      Bổ sung sau tag v0.4.0 (vẫn số 0.4.0): POS Shift Report Group By + ô Cashier theo chi nhánh (`get_cashiers`), POS MANAGER chỉ Select trên User,
      sửa setup quyền (dòng mới không tự bật Read, `PERMS_REVOKE`). **Đã test Pass** (2026-12-05, Van báo Pass; `e238474`, `4ddd0e6`, `7d5d145`).
      Sửa khuyến mãi giảm trên cả hóa đơn (Pricing Rule Transaction): tính ngay từ xem trước (`apply_transaction_discount`), tách "Giảm hóa đơn" khỏi
      "Đổi điểm", QR SePay theo `rounded_total or grand_total`; seed s29 (3 luật TEST theo Price List chi nhánh, đã apply). **Đã test Pass**
      (2026-12-05, Van báo Pass, 35 selfcheck; `cd20895`, `7852f33`). Rule: `mypos/docs/rules/options.md` §10
- [x] mypos **0.5.0** — trả đơn ở màn Đơn hàng: POS Invoice trả chuẩn ERPNext (theo dòng, nhiều lần), chỉ trong ca đang mở, hoàn CHỈ tiền mặt,
      dòng pha chế chỉ khi Chưa làm / Không thực hiện được, hàng tặng / đổi điểm chỉ trả toàn bộ, giảm hóa đơn phân bổ (lần cuối = đã thu − đã hoàn),
      khóa dòng + request_id, chặn chứng từ trả ngoài MYPOS (guard validate), POS Shift Report cột Returns. **Đã test Pass** (2026-12-05, Van báo Pass,
      36 selfcheck; `2667d19`, `1c6d353`, `c3d90e2`, `736abdd`). Rule: `mypos/docs/rules/returns.md`. Tồn đọng: đường vòng Sales Invoice trả thẳng
      (CASHIER / MANAGER có create + submit Sales Invoice) chưa chặn.
      Bổ sung (vẫn 0.5.0): POS CASHIER được trả đơn (server kiểm role + chi nhánh + ca); tab **"Đã trả"** = danh sách chứng từ trả (ca hiện tại + Lịch sử,
      số đếm theo poll), trả xong tự chuyển tab + phiếu trả bắt buộc in như hóa đơn (cờ `custom_receipt_printed`, không chặn đóng ca), deep link `?ret=`,
      giao diện gọn (không nhãn in). **Đã test Pass** (2026-12-05, Van báo Pass; `ca5d647`, `8181b54`, `8728c1a`, `f194f8f`).
      Ranh giới phát hành 0.4.0 = `cd20895` (commit cuối chưa có code trả đơn).
      Bổ sung sau tag v0.5.0 (vẫn ghi 0.5.0, tag không đổi): POS MANAGER mua hàng (PO có Cancel / Amend; PR / PI / Payment Entry), hook đầu phiếu
      theo chi nhánh, Loyalty Point Entry lọc theo POS Profile, card Purchasing + Purchase Order Analysis, POS Shift Report dòng Total + giờ làm
      (Hours / Check) + ô Cashier không Link User. **Đã test Pass** (2026-12-05, Van báo Pass, 37 selfcheck; `fc50704`, `990267d`, `8637c8a`).
      Rule: `mypos/docs/rules/roles.md` §10, `reports.md` §5, §7, §8. Tồn đọng: giờ làm pha chế (đề xuất ở `reports.md` §8).
      Workspace MYPOS Manager thêm Loyalty Program (Manager chỉ xem, quyền S R sẵn có). **Đã test Pass** (2026-12-05, Van báo Pass; `14ab04d`).
- [x] mypos (vẫn 0.5.0) — chỉ dùng 3 role POS, không role đính kèm; POS MANAGER tick Allow Modules Stock, Buying, Accounting, MYPOS; MYPOS Menu / Menu Item
      bỏ quyền role `Manager`, `Sales User` (JSON + `roles.py::PERMS_DROP_ROLES` xóa Custom DocPerm khi migrate); selfcheck `menu_perm_check` (38 test);
      báo cáo `docs/checklist_phan_quyen_khoa_luan.xlsx` (checklist gồm web đặt món QR, ma trận phân quyền). **Đã test Pass** (2026-12-06, Van báo Pass
      38/38; `91863fa`). Rule: `mypos/docs/rules/roles.md` §1, §3
- [x] mypos (vẫn 0.5.0) — mở ca trước, rồi mới tạo đơn: bỏ tự mở ca (`_ensure_opening_entry`), thêm `pos_api._require_open_shift` (chỉ đọc, ca theo
      user, quản lý không bán trong ca thu ngân); thu ngân nhập tiền đầu ca theo Mode of Payment trên Desk; ca mở từ ngày trước: chưa chốt (ERPNext 16.61
      tự chặn "Outdated"); selfcheck `shift_owner_check` / `payment_mode_check` / `walk_in_customer_check` thêm mục (vẫn 38 test); checklist khóa luận
      dòng 13 (CheckList B17, H17). **Đã test Pass** (2026-12-07, Van báo Pass). Rule: `mypos/docs/rules/roles.md` §2b.
      Tồn đọng: form mở / đóng ca trong máy POS (`/pos`); thông báo tiếng Việt cho ca "Outdated".
- [x] mypos (vẫn 0.5.0) — vòng đời đơn theo vai trò (`mypos/mypos/mypos/doctype/pos_invoice_hooks/order_rules.py`): sửa tay trạng thái pha chế trên
      Desk / REST bị chặn (System Manager / Administrator được, có Comment); "Xử lý đơn": Chưa làm → chỉ Không thực hiện được, Khách không nhận chỉ từ
      Đã làm, thu ngân chỉ đơn ca mình; hủy nháp: người tạo / chủ ca, ca cũ chỉ quản lý; `cancel_paid_order` (POS MANAGER khi Chưa làm + ca đang mở,
      quản trị bỏ qua điều kiện, lý do bắt buộc; Cancel chuẩn bị chặn); trả hàng chỉ chủ ca + quản lý; 7 API kiểm chi nhánh; `sepay.generate_qr_for_invoice`
      bỏ whitelist; bỏ Create / Submit POS Invoice Merge Log của CASHIER (đã kiểm bằng đóng ca thật). POS Invoice / Sales Invoice giữ Create / Submit:
      đóng ca + trả hàng cần (đã thử bỏ, lỗi thật — rủi ro đã biết). Selfcheck `invoice_lifecycle_check` (39 test), lệnh chỉ đọc `kitchen_anomalies`;
      checklist khóa luận CheckList + Phân quyền. **Đã test Pass** (2026-12-07, selfcheck 39/39 + Van duyệt; `33a22e9`). Rule: `mypos/docs/rules/roles.md` §2f.
      Tồn đọng: API đóng ca / trả hàng chạy quyền cao (để thu hẹp quyền Desk); hoàn chuyển khoản làm tay; đóng ca ≥ 10 đơn (job nền) chưa kiểm quyền.

- [x] mypos (vẫn 0.5.0) — test "phá" hệ thống + đợt sửa (2026-12-09 .. 12-10): bộ `mypos/selfcheck/chaos_*.py` (4 nhóm, chạy riêng); webhook SePay: tiền về
      sau đóng ca / lệch số tiền giữ nháp + báo quản lý (`c77af57`, Van báo Pass 39/39); đợt 2: kiểm chữ ký trước khi tra đơn, khớp mã trong nội dung, tiền về
      sau hết hạn QR / thanh toán trùng / giá lệch / nhiều mã, quản lý "Xác nhận" / "Hoàn tiền" ở màn Đơn hàng, khóa thu tiền mặt / hủy ở server, giá phía
      server (Price List profile, menu chi nhánh, so giá lúc thu tiền), thẻ bàn `<chi nhánh>-<số>` (cần migrate), mở ca thứ hai báo tiếng Việt, thử lại có giãn
      cách, bỏ thẻ HTML trong lý do, chặn số lượng nan / inf, cấu hình / thẻ bàn chỉ chi nhánh mình. Rule: `mypos/docs/rules/sepay.md`
      §3c'–§3e, `roles.md` §2b, §8 (rủi ro đã biết M1 / M2 / H2). Đóng ca song song nhiều chi nhánh lỗi khóa `tabSeries`: rủi ro đã biết, Van chấp nhận 2026-12-10 (form đóng ca báo tiếng Việt, `roles.md` §8 A5a).
      Đã push `49eebb0` (Van báo 39/39). Đợt 3 (Van báo 40/40, 2026-12-10): đổi điểm = dòng "Đổi điểm" âm (`options.md` §10b); thu bù / hoàn tiền làm tay + ghi nhận,
      "Chờ hoàn", đóng ca: tiền mặt cần đếm, POS Shift Report, /order "Đang kiểm tra thanh toán" (`sepay.md` §3e–§3f); `payment_adjust_check` (40 test).
      **Đã test Pass** (2026-12-10, Van báo Pass 40/40 + duyệt; `46dc8e0`, `498e4a6`). Tồn đọng: A5a (đóng ca song song, chấp nhận), M1 / M2 / H2.
- [x] mypos (vẫn 0.5.0) — rút gọn chuyển khoản dư / thiếu (2026-12-15): QR động (số tiền cố định khi quét) nên dư / thiếu hiếm xảy ra; gỡ "Đã thu bù",
      "Xác nhận", "Hoàn tiền + hủy", "Đã hoàn" (`resolve_payment_review`), "Chờ hoàn", nhật ký thu bù / hoàn, tự xác nhận khi chuyển bù đủ, tiền mặt cần đếm
      ở đóng ca + POS Shift Report (`payment_adjust.py`, `get_shift_payment_adjustments`). Giữ: khớp tiền tự xác nhận; lệch -> nháp + cờ "Cần xử lý" (không nút,
      xử lý tay ngoài hệ thống); webhook trùng ghi một lần; /order không hiện lại QR; khóa Thu tiền mặt; Hủy cần xác nhận (force); đóng ca cảnh báo.
      Selfcheck `payment_guard_check` (thay `payment_adjust_check`, vẫn 40 test). **Đã test Pass** (2026-12-15, check_everything 40/40 + chaos_sepay 72/72,
      Van báo Pass; `e73ac5a`). Rule: `mypos/docs/rules/sepay.md` §3d. Tồn đọng: sheet "Script kiểm thử" + `tools/uat/make_uat_sheet.py` còn bước thu bù / hoàn.
- [x] mypos (vẫn 0.5.0) — đóng QR đồng bộ màn khách + /order lưu ảnh QR (2026-12-15): `pos_api.close_qr` ("Đang chờ" → "Đã đóng", cần migrate; màn khách tắt QR
      ngay, thu tiền mặt → "Thanh toán thành công" → màn chờ, hủy → màn chờ, hủy "Đã đóng" vẫn xác nhận); tiền về sau đóng: nháp đủ tiền tự xác nhận, đã thu
      tiền mặt → "Thanh toán trùng" + Notification Log + toast thu ngân (`get_payment_alerts`); `/order` nút "Lưu ảnh QR" qua `download_payment_qr` (server ghép
      URL theo đơn, chỉ đơn của phiên), chép nội dung chuyển khoản (không hiện số tài khoản). Selfcheck `customer_display_qr_check`, `order_qr_download_check`
      (42 test). **Đã test Pass** (2026-12-15, 42/42 + chaos_sepay 72/72, Van báo Pass TC1–TC5; `17fc72c`). Rule: `mypos/docs/rules/customer_display.md` §2,
      `order-qr.md` §8. Pending: pha nhầm / khách không nhận; tồn kho topping (giữ là phụ thu) — `mypos/docs/rules/roles.md` §8, `options.md` §9c.
- [x] mypos (vẫn 0.5.0) — địa chỉ mã QR đặt món tự động + lưu ảnh QR trên iPhone (2026-12-19): bỏ `frappe.utils.get_url` (developer_mode nối `:8002`
      → điện thoại qua ngrok không vào được); địa chỉ lấy từ request của người đã đăng nhập (X-Forwarded-Proto + Host, cổng chỉ khi trình duyệt dùng),
      `mypos_public_url` chỉ là ghi đè tùy chọn; form tính lại mỗi lần xem / in, localhost vẫn hiện QR nhưng khóa In, IP mạng riêng cảnh báo, ẩn `order_url` cũ.
      `/order` "Lưu ảnh QR": tải sẵn ảnh, `navigator.share` đồng bộ (iOS NotAllowedError), dự phòng `<a download>` → ảnh to + nhấn giữ. Selfcheck
      `order_qr_url_check` (43 test). **Đã test Pass** (2026-12-19, 43/43, Van báo Pass; `aa9facf`, `a5e0b72`). Rule: `mypos/docs/deploy.md` §3,
      `mypos/docs/rules/order-qr.md` §1a, §8. Ghi chú: trang trắng iPhone qua ngrok miễn phí = trang cảnh báo ngrok (ERR_NGROK_6024) chèn vào order.js /
      order.css, không sửa app (chẩn đoán 2026-12-19).
- [x] mypos (vẫn 0.5.0) — hủy đơn "Đã làm" + tạo lại đơn trong một giao dịch, phiếu hao hụt (2026-12-25): `pos_invoice_hooks/order_waste.py`,
      `pos_api.recreate_prepared_order`; tiền / SePay / điểm / thẻ bàn / đơn /order chuyển sang đơn mới, chênh lệch chỉ tiền mặt; "Hủy không tạo lại"
      (`cancel_prepared_order`) chỉ quản lý; món pha chế xuất kho bằng Stock Entry Material Issue; "Trả đơn" ẩn + chặn với "Đã hoàn thành", "Đã làm" có món pha chế;
      TK `Branch.waste_expense_account`. Selfcheck `cancel_prepared_check` (44 test).
      **Đã test Pass** (2026-12-25, 44/44 + chaos_perms 43/43 + chaos_sepay 72/72, Van báo Pass). Rule: `mypos/docs/rules/cancel_prepared.md`. Tồn đọng: hàng tặng
      không bị trừ kho khi đóng ca (có từ trước, `mypos/docs/rules/stock.md` §7).

## 7b. Lộ trình — Giai đoạn mở rộng (app riêng, làm SAU, xem mục 3b)

Chi tiết thiết kế: `.claude/docs/qr-channel-design.md` (chưa implement)

- [ ] App Frappe riêng cho kênh QR, kết nối với app lõi qua API/DocType dùng chung
- [ ] Takeaway QR: đặt món mang đi qua QR → thanh toán → thông báo → khách tự xuống
      quầy lấy
- [ ] Dine In QR: QR gắn số bàn → mặc định thông báo khách tự xuống quầy lấy
- [ ] Cơ chế khách VIP cho Dine In QR: đánh dấu VIP → nhân viên chủ động giao tận
      bàn thay vì khách tự lấy
- [x] Định danh khách qua SĐT (tìm-hoặc-tạo Customer) cho các kênh QR — làm trong app lõi (mục 7), không OTP
- [ ] OTP cho đăng nhập QR → mở đổi điểm Loyalty cho kênh QR
- [ ] Web Push báo đơn sẵn sàng khi khách đóng tab

## 8. Việc KHÔNG làm ở bản đầu (out of scope)

- Không xây dựng lại POS Invoice/Sales Invoice/kế toán từ đầu.
- Không làm app di động riêng cho khách hàng (dùng web mobile-friendly là đủ).
- Không làm tách bill nhóm nhiều người trong 1 phiên QR (pre-pay đơn giản trước).
- Kênh QR: chỉ làm bản cơ bản trong app lõi (2026-11-14, `order-qr.md`); không làm số bàn, VIP, OTP,
  đổi điểm qua QR ở bản đầu — xem mục 3b/7b.
- Không tự nghiên cứu thuật toán AI mới — nếu có tầng giám sát/dự đoán vận hành,
  chỉ tích hợp phương pháp có sẵn phù hợp với bài toán thực tế.

## 9. Tự bảo trì tài liệu & quy trình mỗi task

Claude Code tự bảo trì file này. Van không chỉnh tay. Mỗi task đi theo đúng nhịp:

1. **Code xong** → tự `git commit` code, rồi báo cáo gồm: danh sách file đã tạo/sửa,
   lệnh Van cần chạy thủ công, và mục **Test case** (quy ước bên dưới).
2. **Van tự test** trên bench thật rồi phản hồi.
3. **Van duyệt** (nói "duyệt", "ok" hoặc tương đương) → Claude Code mới cập nhật
   CLAUDE.md: tick checklist mục 7, `rules/project-structure.md` (cấu trúc thư mục, mục 10), ghi quyết định mới nếu
   có. Commit riêng, message bắt đầu bằng `docs:`.
4. **Van báo lỗi** → sửa code, báo cáo lại; không đụng CLAUDE.md cho tới khi duyệt.

Quy ước mục **Test case** trong mỗi báo cáo:

- Tối đa 5 test case, mỗi test 1 dòng theo mẫu:
  `[TC1] Thao tác trên Desk UI hoặc bench console -> Kết quả mong đợi`.
- Gồm: 1–2 test đường chính, 1 test trường hợp lỗi (nhập thiếu field bắt buộc, gán
  thẻ bàn đang bận...), 1 test dữ liệu đã lưu còn nguyên sau khi reload.
- Chỉ viết test Van tự chạy được trên bench thật; không viết test giả định Claude
  Code tự chạy được.
- Cuối phần test ghi sẵn dòng: `Kết quả: Pass / Fail (Van điền)`.

Các quy tắc bảo trì khác:

- Khi cấu trúc thư mục code thay đổi (thêm DocType, file mới, tổ chức lại), cập nhật
  `rules/project-structure.md` (mục 10) cho khớp thực tế — nhưng chỉ sau khi Van duyệt task (bước 3).
- Khi CLAUDE.md vượt khoảng 300–400 dòng, hoặc 1 mục quá dài/chi tiết, tự đề xuất
  tách mục đó ra file riêng trong `rules/` (`workflow.md`, `design.md`,
  `tech-defaults.md`...), chỉ giữ 1–2 dòng tham chiếu trong CLAUDE.md — không xóa
  nội dung, chỉ di chuyển.
- Khi phát hiện 1 thao tác lặp lại nhiều lần theo đúng quy trình cố định (ví dụ mỗi
  lần tạo DocType mới đều theo N bước giống nhau), chủ động đề xuất viết thành
  `skills/<tên-việc>.md` thay vì lặp lại hướng dẫn mỗi lần.
- Mỗi lần tự sửa CLAUDE.md hoặc tách file mới, báo rõ đã sửa mục nào, tách ra file
  nào, để Van không phải đọc lại toàn bộ file.

## 10. Cấu trúc thư mục

Cây thư mục đầy đủ (đã đối chiếu đĩa) nằm ở `.claude/rules/project-structure.md`. Mỗi khi thêm/đổi
DocType, file hay thư mục, cập nhật file đó (sau khi Van duyệt task, mục 9).

## 11. Ghi chú SePay

Chi tiết luồng `generate_qr_for_invoice()` và `sepay_webhook()` (đã đối chiếu
`sepay.py`) và kết quả test: xem `.claude/rules/leescoffee_pos/sepay.md`.

## 12. Quản lý ngữ cảnh phiên (xem .claude/rules/session-management.md)

- Mỗi task là 1 phiên; mỗi phiên cách nhau bởi quá trình review/push của Van.
- Sau `bench migrate` + test pass, Van nói "duyệt" -> cập nhật CLAUDE.md (tick checklist), commit "docs:"
- Từ ~60% token, nhắc Van mở phiên mới để tránh tự nén.
- Nếu cắt giữa task: ghi `.claude/docs/task_handoff.md`

## 13. App `mypos` (port 2026-11-27) — nơi làm việc từ nay

Đã tách sang `.claude/rules/mypos-app.md` (2026-11-27, nguyên văn): vị trí app, khác biệt so với app cũ, cách kiểm (`check_everything`),
quy trình copy sang bench + quyền chạy bước copy trong WSL, việc làm sau mỗi task.
