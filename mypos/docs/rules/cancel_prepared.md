# Hủy đơn "Đã làm", phiếu hao hụt, tạo lại đơn (2026-12-25)

> Paths: `doctype/pos_invoice_hooks/order_waste.py` (quy tắc, phiếu, tiền), `api/pos_api.py` (`get_cancel_options`, `get_recreate_data`,
> `preview_pricing(recreate_of)`, `recreate_prepared_order`, `cancel_prepared_order`), `doctype/sepay/sepay.py`, `api/customer_order_api.py`,
> `public/js/pos_invoice.js`, `pos_invoice_list.js`, `pos/src/components/{CancelPreparedModal,ConfirmDifference}.tsx`, `store/recreate.ts`, `pages/{Orders,POS}.tsx`.
> Kiểm: `mypos.selfcheck.cancel_prepared_check.check_cancel_prepared`.

## 1. Theo trạng thái pha chế

| Trạng thái | Hủy đơn đã thanh toán | "Trả đơn" (`returns.md`) |
|---|---|---|
| Chưa làm | `cancel_paid_order` (quản lý), hoàn toàn bộ tồn — không đổi | Như cũ |
| Đã làm, có món pha chế | **Hủy + tạo lại** (thu ngân chủ ca, quản lý) hoặc **Hủy không tạo lại** (chỉ quản lý) | Ẩn nút, server chặn cả đơn |
| Đã làm, chỉ món quầy | Như trên | Như cũ |
| Đã hoàn thành | Không có trên /pos; System Manager / Administrator dùng `cancel_paid_order` | Ẩn nút, server chặn mọi món |

Luôn chặn: đơn đã gộp, đơn ngoài ca đang mở, đơn đã có chứng từ trả. Hủy CẢ ĐƠN, lý do bắt buộc. Tạo lại: ca của đơn phải còn mở với mọi người, kể cả quản trị.

## 2. Kho từng dòng (server quyết định, `line_kinds`)

- **Món pha chế** (cờ "Gửi pha chế" đã lưu trên dòng; hàng tặng tra cờ theo MYPOS Menu): không hoàn kho, khóa. Client gửi `restock = 1` → từ chối.
- **Món không pha chế**: mặc định hoàn kho; đổi được từng dòng sang "Không hoàn" → ghi hao hụt chính món đó.
- Phiếu hao hụt = MỘT Stock Entry `Material Issue`. Product Bundle: nguyên liệu theo **`packed_items` đã lưu trên đơn**. Món không quản lý tồn: bỏ qua;
  không còn gì để xuất → không có phiếu.
- Kho = kho của dòng; Cost Center = của POS Profile; tài khoản = `Branch.waste_expense_account`. Cần ghi hao hụt mà field trống / sai → chặn, báo rõ.
- Trừ đúng một lần: POS Invoice chưa gộp không ghi sổ kho; Cancel trả hết tồn khả dụng, phiếu trừ lại phần hao hụt trong cùng giao dịch; đóng ca không
  gom đơn đã hủy.

## 3. Hủy + tạo lại (một thao tác)

1. "Hủy đơn" → lý do, Hoàn kho / Không hoàn → "Tiếp tục tạo lại đơn" → giỏ điền sẵn (`get_recreate_data`, chỉ đọc). **Đơn cũ chưa bị hủy.**
2. Sửa món → "Tạo lại đơn #…" → `recreate_prepared_order`. "Thoát", F5, mất mạng: giỏ chỉ ở bộ nhớ trình duyệt, đơn cũ không đổi.
3. Server, MỘT giao dịch: khóa dòng đơn cũ, đọc lại trạng thái + ca → hủy + phiếu hao hụt → dựng đơn mới (giá, khuyến mãi, tồn tính lại) → chuyển tiền → submit
   → liên kết + thông báo quản lý. Lỗi bất kỳ → quay lại hết. Bấm hai lần / hai máy → lần sau báo "đã được hủy và tạo lại thành đơn …".
- Đơn mới thuộc **chủ ca** của đơn cũ (đóng ca gom theo `owner`), kể cả khi quản lý thao tác; Comment ghi người thật. Vào thẳng "Chưa làm".
- Giỏ được cộng tồn của món quầy sắp hoàn kho (`stock_bonus`); server vẫn kiểm lại. Món ngừng bán / hết hàng: bỏ qua, báo tên bằng toast.

## 4. Tiền (`transfer_payments`)

Tiền đơn cũ chuyển sang đơn mới, không hoàn rồi thu lại; phần chênh **chỉ bằng tiền mặt**.

| Đơn mới so với đơn cũ | Đơn cũ tiền mặt | Đơn cũ chuyển khoản |
|---|---|---|
| Bằng | Cash = đơn mới | Bank = đơn cũ |
| Cao hơn | Cash = đơn mới | Bank = đơn cũ + Cash = phần thu thêm |
| Thấp hơn | Cash = đơn mới | Bank = đơn cũ, `change_amount` = tiền mặt trả lại |

- Có chênh → hộp xác nhận số tiền. Client gửi `expected_difference`; khác số server tính → từ chối, báo số mới.
- Tiền trả lại dùng **tiền thối chuẩn của ERPNext** (`change_amount`, `account_for_change_amount` = tài khoản tiền mặt). Hai chỗ phải bù:
  - `keep_change_row`: thêm dòng tiền mặt = 0 SAU submit (ERPNext xóa dòng 0 lúc submit); thiếu nó, đóng ca không trừ tiền thối vào tiền mặt.
  - `post_change_gl` (hook `on_submit` Sales Invoice, CHỈ hóa đơn gộp có tiền thối mà không có dòng thanh toán trên tài khoản đó): ghi bút toán tiền thối
    khi `POS Settings.post_change_gl_entries` tắt; thiếu nó, khách còn dư công nợ. Không đổi cấu hình POS Settings.
- Mode tiền mặt và chuyển khoản **phải khác tài khoản**: chung một tài khoản thì ERPNext trừ tiền thối hai lần khi gộp.
- Tạo lại nhiều lần: phần chuyển khoản gốc giữ nguyên, tiền mặt tự cân.
- **Điểm**: giữ số điểm đã đổi nếu còn hợp lệ (`preview_pricing(recreate_of)` tính điểm như đơn cũ đã hủy); điểm tích, khuyến mãi, hàng tặng tính lại.
- **Thẻ bàn**: giữ thẻ khách đang cầm; đổi được thẻ khác còn trống.
- **SePay**: đơn mới mang `transaction_ref` + `sepay_payment_log`, KHÔNG mang `payment_code`. Webhook của mã cũ xét trên đơn thay cuối chuỗi: gửi lại →
  `already_processed`; giao dịch khác → "Thanh toán trùng". Không ghi "Có tiền về sau khi hủy" (`sepay.md` §3 4c).
- **Đơn /order**: giữ kênh QR, mã QR, phiên, khách; không thẻ bàn, không đổi điểm. Điện thoại khách: đơn mới xuất hiện, đơn cũ "Đã thay bằng đơn #…".

## 5. Hủy không tạo lại

`cancel_prepared_order`: chỉ quản lý (thu ngân: PermissionError, không thấy nút), lý do + `refund_confirmed` (đã hoàn tiền cho khách) bắt buộc. Có trên /pos và Desk.
Tiền mặt lấy từ két (đơn hủy không vào tiền dự kiến), chuyển khoản hoàn tay. Đơn đã trả lại tiền mặt trước đó (cột cuối bảng §4) mà bị hủy hẳn: hoàn cho
khách bằng số tiền của đơn, quản lý tự đối soát phần tiền mặt đã trả với chuyển khoản.

## 6. Field và hiển thị

Field chỉ đọc, `no_copy`, server bỏ giá trị nhập tay (`guard_fields`): `custom_prepared_cancel` (chỉ khi có ≥ 1 món pha chế), `custom_prepared_cancel_reason`,
`custom_cancel_note`, `custom_cancelled_by`, `custom_cancelled_at`, `custom_waste_entry`, `custom_recreated_from`. `custom_kitchen_status` giữ "Đã làm".

- `custom_recreated_from` là **Data có index**, không phải Link: Frappe chặn submit chứng từ có Link tới chứng từ đã hủy. Chiều ngược (đơn cũ → đơn mới) là
  truy vấn trên field này (`replacement_of`), không lưu thêm.
- Chi tiết đơn /pos: "Đơn tạo lại: #…" và "Tạo lại từ đơn #…" bấm được. Desk: hai link ở đầu form.
- Danh sách POS Invoice: ô lọc "Hủy sau pha chế", "Lý do hủy"; nhãn cam "Hủy sau pha chế". Đơn hủy trước 2026-12-25 không có cờ.
- **"Lý do hủy" (`custom_prepared_cancel_reason`) dùng chung cho mọi đường hủy tay** (2026-12-25): 5 lựa chọn Nhập sai đơn, Pha nhầm, Khách đổi ý, Khách
  không nhận, Khác. Mỗi luồng có danh sách riêng, server từ chối lý do của luồng kia:

  | Luồng | Lý do nhận | Hằng |
  |---|---|---|
  | Hủy nháp, hủy đơn đã thanh toán còn "Chưa làm" | Nhập sai đơn, Khách đổi ý, Khác (bắt buộc ghi chú) | `order_cancel.MANUAL_REASONS` |
  | Hủy đơn "Đã làm" (tạo lại / không tạo lại) | Pha nhầm, Khách đổi ý, Khách không nhận, Khác (bắt buộc ghi chú) | `order_waste.PREPARED_REASONS` |

  Hủy tự động (QR hết hạn, quá 2 giờ) và client cũ không gửi lý do: để trống. `custom_cancel_reason` vẫn là nhật ký (nguồn + lý do + ghi chú). Cờ "Hủy sau
  pha chế" không gắn cho đơn nháp / "Chưa làm". Kiểm: `pos_invoice_filter_check` F6.
- Mỗi lần hủy đơn có món đã pha → Notification Log cho quản lý chi nhánh, kèm mã đơn thay.

## 7. Lưu ý

- Đơn "Không thực hiện được" mà bếp ĐÃ bấm "Đã làm" (`kitchen_done_at`): dòng pha chế vẫn khóa khi trả.
- Dòng hàng tặng luôn mang cờ "Gửi pha chế" 1 lúc tạo đơn → đơn toàn món quầy nhưng có quà vẫn vào "Chưa làm" (tồn đọng cũ); khi hủy xét theo cờ trên menu.
- Topping / đường / đá không quản lý tồn (`options.md` §9c) → không nằm trong phiếu hao hụt.
