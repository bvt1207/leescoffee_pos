"""Thêm 2 sheet "Script kiểm thử" + "Dữ liệu test" vào docs/checklist_phan_quyen_khoa_luan.xlsx (không đụng sheet khác).
Chạy lại an toàn: xóa rồi dựng lại đúng 2 sheet này.   python tools/uat/make_uat_sheet.py
Dữ liệu mẫu = dữ liệu đã nạp bằng tools/seed (stage 1-4) trên site dev local.com (đối chiếu 2026-12-11).
"""
import sys
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[2]
XLSX = ROOT / "docs" / "checklist_phan_quyen_khoa_luan.xlsx"
SHEET, DATA_SHEET = "Script kiểm thử", "Dữ liệu test"

URL = "http://localhost:8002"
QR_NH = "http://localhost:8002/order/10UCW--3OFl6_SNUzSM2BlaW"
QR_LL = "http://localhost:8002/order/MrMjsfK7NtVrvgmknItHcHcT"
CA, KI, MA = "POS CASHIER", "POS KITCHEN", "POS MANAGER"
CA_NH, KI_NH, MA_NH = "thungan.nguyenhue@example.com (NH)", "pha-che.nh@example.com (NH)", "quan-ly.nh@example.com (NH)"
CA_LL, MA_LL = "thungan.leloi@example.com (LL)", "quan-ly.ll@example.com (LL)"
ADMIN, GUEST = "Administrator", "Khách (điện thoại / cửa sổ ẩn danh)"
SIM = "Lệnh giả lập SePay (sheet Dữ liệu test, mục 8): sepay_pay.py --invoice <số đơn>"

# (phần, role, tài khoản, màn hình, bước, dữ liệu mẫu, kết quả mong đợi, ghi chú sẵn)
# Phần bắt đầu bằng "#" = dòng tiêu đề nhóm.
R = []


def sec(title):
    R.append(("#", title))


def tc(role, acc, screen, step, data, expect, note=""):
    R.append((role, acc, screen, step, data, expect, note))


sec("0. CHUẨN BỊ (làm 1 lần trước khi test)")
tc(ADMIN, "WSL Ubuntu", "Terminal", "cd ~/frappe-bench && bench start (để chạy suốt buổi test); mở " + URL, "Site local.com, cổng 8002",
   "Đăng nhập được Desk; bench có các tiến trình web, socketio, worker, schedule", "Dữ liệu mẫu đã nạp: tools/seed stage 1-4 (stage 4 nạp 2026-12-11)")
tc(ADMIN, ADMIN, "Desk > POS Opening Entry", "Lọc Status = Open", "—", "Không còn ca nào đang mở (nếu còn: đóng trước khi test)")
tc(ADMIN, ADMIN, "Desk > Loyalty Program; MYPOS Order QR", "Mở 'Khách thành viên'; mở danh sách MYPOS Order QR",
   "Sheet Dữ liệu test mục 4, 7", "Có chương trình 'Khách thành viên' (10.000đ = 1 điểm, 1 điểm = 1.000đ); 2 mã QR: Nguyễn Huệ, Lê Lợi")
tc("Tất cả", "9 tài khoản @example.com", "Trình duyệt", "Mỗi tài khoản 1 cửa sổ ẩn danh riêng (hoặc 1 profile trình duyệt riêng)",
   "Mật khẩu dev: giá trị SEED_STAFF_PASSWORD đã đặt khi chạy seed stage 3", "Đăng nhập được cả 9 tài khoản",
   "Quên mật khẩu: Administrator > User > Change Password")

sec("1. ĐĂNG NHẬP & PHÂN QUYỀN")
tc(MA, MA_NH, "/desk (màn Apps) > ô MYPOS", "Bấm ô MYPOS", "—",
   "Vào /desk/mypos-manager; sidebar MYPOS chỉ mục Manager; card: Shift & Cash, Order Handling, Menu & Promotions, QR & Display, Reports, Purchasing")
tc(CA, CA_NH, "/desk > ô MYPOS", "Bấm ô MYPOS", "—",
   "Vào /desk/mypos-cashier: shortcut Open MYPOS, Customer Display, Order Status; card Shift (POS Opening / Closing Entry). Không thấy Manager / Admin")
tc(KI, KI_NH, "/desk > ô MYPOS; mở " + URL + "/pos", "Bấm ô MYPOS; gõ URL /pos", "—",
   "Workspace Kitchen (shortcut Kitchen Screen, Order Status); /pos tự chuyển /pos/kitchen, chỉ có menu Pha chế")
tc(CA, CA_NH, "Thanh địa chỉ", "Gõ /app/purchase-order, /app/query-report/General Ledger, /app/query-report/POS Shift Report", "—",
   "Báo không có quyền ở cả 3 URL")
tc(KI, KI_NH, "Thanh địa chỉ", "Gõ /app/pos-opening-entry/new", "—", "Không có quyền tạo ca")

sec("2. MUA HÀNG / TỒN ĐẦU KỲ (Quản lý) rồi XEM BÁO CÁO KHO")
tc(MA, MA_NH, "MYPOS Manager > Reports > Stock Projected Qty", "Mở report (kho NH tự chọn sẵn); ghi lại số tồn", "Kho chi nhánh LC Nguyễn Huệ - LC",
   "Tồn đầu kỳ: TP-001 Croissant 12, TP-002 Nước suối 54, NL-001 Cà phê hạt 1.902 g, NL-002 Sữa tươi 2.530 ml",
   "Số là tồn lúc 2026-12-11; nếu đã bán trước đó thì ghi số thực tế làm mốc")
tc(MA, MA_NH, "Reports > Stock Ledger", "Lọc kho NH, Item TP-001", "—", "Thấy chứng từ Stock Reconciliation tồn đầu kỳ (Opening Stock) của kho NH")
tc(MA, MA_NH, "Purchasing > Purchase Order > + Add", "NCC, Required By = hôm nay, dòng hàng, Target Warehouse = kho NH (không chọn Cost Center) > Save > Submit",
   "Supplier: NCC Bánh đóng gói; Item TP-001 Bánh Croissant, SL 20, đơn giá 15.000 (Giá mua NH)",
   "Submit được; tổng 300.000; đầu phiếu tự điền Kho + Cost Center chi nhánh NH")
tc(MA, MA_NH, "PO vừa tạo > Create > Purchase Receipt", "Giữ nguyên số lượng > Save > Submit", "SL 20",
   "Submit được; Stock Projected Qty: TP-001 tăng 20 (12 → 32)")
tc(MA, MA_NH, "Purchase Receipt > Create > Purchase Invoice", "Save > Submit", "300.000", "Submit được; PO = Completed (đã nhận + đã lập hóa đơn đủ)")
tc(MA, MA_NH, "Purchase Invoice > Create > Payment", "Mode of Payment = Cash - Chi nhánh LC Nguyễn Huệ > Submit", "300.000",
   "Submit được; trả từ TK Cash NH vào Creditors; Purchase Invoice = Paid")
tc(MA, MA_NH, "Reports > Purchase Order Analysis", "Lọc hôm nay", "PO vừa tạo", "PO: đã nhận 100%, đã lập hóa đơn 100%; chỉ thấy PO của NH")
tc(MA, MA_NH, "Reports > General Ledger", "Lọc Voucher = Purchase Receipt / Purchase Invoice / Payment Entry vừa tạo", "—",
   "Bút toán cân: Nợ Stock NH 300.000; Nợ Creditors / Có Cash NH 300.000 khi trả tiền")
tc(MA, MA_NH, "Purchase Order mới", "Đổi kho sang Kho chi nhánh LC Lê Lợi; gõ URL PO của Lê Lợi (nếu có)", "Kho Lê Lợi",
   "Không chọn được / báo không có quyền (chỉ chi nhánh mình)")
tc(MA, MA_NH, "Purchase Order đã Submit", "Tạo PO nháp khác > Submit > Cancel > Amend", "SL 1",
   "PO hủy + sửa lại được; Purchase Receipt / Invoice / Payment Entry KHÔNG có nút Cancel")

sec("3. CẤU HÌNH BÁN HÀNG (Quản lý xem lại trước khi bán)")
tc(MA, MA_NH, "Menu & Promotions > MYPOS Menu", "Mở 'Menu - Chi nhánh LC Nguyễn Huệ'", "10 món (sheet Dữ liệu test mục 3)",
   "Đủ 10 món; cột Gửi pha chế: TP-001 Croissant, TP-002 Nước suối = 0, còn lại = 1")
tc(MA, MA_NH, "Menu & Promotions > Pricing Rule", "Xem danh sách đang bật", "Mục 5",
   "5 luật: Latte từ 2 ly giảm 10%; Croissant giảm 5.000; Mua 2 Nước suối tặng 1; Mua 2 Trà sữa trân châu tặng 1 (cùng size); Hoá đơn từ 150.000 giảm 5% (chỉ Price List NH)")
tc(MA, MA_NH, "Menu & Promotions > MYPOS Option Group", "Mở 3 nhóm", "Mục 6",
   "Mức đường (0-100%, mặc định 100%), Mức đá (0-100%, mặc định 100%), Topping (Trân châu +10.000, Thạch +5.000, Kem cheese +15.000) chỉ Trà / Trà sữa")
tc(MA, MA_NH, "Menu & Promotions > Loyalty Program", "Mở 'Khách thành viên'", "—", "Xem được; không có nút Save / New / Delete (Quản lý chỉ xem)")
tc(MA, MA_NH, "QR & Display > MYPOS Order QR", "Mở mã của Nguyễn Huệ > 'In mã QR'", QR_NH, "Hiện ảnh mã QR + đường dẫn /order/<token>")
tc(MA, MA_NH, "QR & Display > MYPOS Banner > + Add (tùy chọn)", "Tiêu đề, ảnh ngang 16:9 (bỏ chọn Is Private), POS Profile = POS - Chi nhánh LC Nguyễn Huệ > Save",
   "Ảnh JPG/WebP ≤ 500 KB", "Lưu được; banner hiện ở /pos/customer và đầu trang /order của NH", "Bỏ qua nếu không có ảnh")

sec("4. MỞ CA (Thu ngân)")
tc(CA, CA_NH, URL + "/pos", "Chưa mở ca: chọn 1 món > Tạo đơn", "Cà phê đen S", "Bị chặn, thông báo tiếng Việt yêu cầu mở ca trước")
tc(CA, CA_NH, "MYPOS Cashier > Shift > POS Opening Entry > + Add",
   "POS Profile = POS - Chi nhánh LC Nguyễn Huệ; Cashier tự điền (bị khóa); bảng tiền đầu ca: Cash 500.000, QR Bank Transfer 0 > Save > Submit",
   "Tiền đầu ca 500.000", "Submit được, Status = Open")
tc(CA, CA_NH, "POS Opening Entry > + Add", "Mở ca thứ hai cùng POS Profile", "—", "Bị chặn: 'Ca của … tại … chưa đóng'")
tc(CA, CA_NH, "Tab thứ 2: " + URL + "/pos/customer (màn khách)", "Để mở suốt buổi bán (giả lập màn hình quay ra khách)", "—",
   "Hiện banner (hoặc logo + tên quán NH) khi giỏ trống")
tc(KI, KI_NH, "Cửa sổ thứ 2: " + URL + "/pos/status (giả lập TV)", "Để mở suốt buổi bán", "—",
   "2 cột 'Đang chuẩn bị' / 'Sẵn sàng nhận món'; không có nút")

sec("5. BÁN HÀNG TẠI QUẦY — luồng chính (chi nhánh Nguyễn Huệ)")
tc(CA, CA_NH, "/pos (Bán món)", "Đơn 1: Mang đi, không chọn khách. Thêm Cà phê sữa size M (Đường 70%, Đá 50%) + Bánh Croissant x1. Nhìn giỏ và màn khách",
   "Cà phê sữa M 30.000; Croissant 30.000 - 5.000 KM", "Giỏ: Croissant giảm 5.000; Tổng 55.000; màn khách hiện cùng món + tổng 55.000")
tc(CA, CA_NH, "/pos > Tạo đơn", "Bấm Tạo đơn", "Đơn 1", "Tự chuyển Đơn hàng, mở sẵn đơn Nháp 55.000; khách 'Khách lẻ'; ghi số đơn (#xxxxx) vào Ghi chú")
tc(CA, CA_NH, "Đơn hàng > đơn 1 > Thu tiền mặt", "Thu tiền mặt", "55.000",
   "Đơn Đã thanh toán; hóa đơn in bắt buộc hiện ra (bấm In); màn khách 'Thanh toán thành công' rồi về banner; TV: đơn ở cột Đang chuẩn bị")
tc(KI, KI_NH, "/pos/kitchen tab Chưa làm", "Mở đơn 1", "Đơn 1",
   "Chỉ thấy Cà phê sữa M (Đường 70% · Đá 50%) + dòng 'Lấy tại quầy: Bánh Croissant'; tem ly chỉ có cà phê")
tc(KI, KI_NH, "/pos/kitchen", "Bấm 'Đã làm' đơn 1", "Đơn 1",
   "Đơn rời màn pha chế; máy thu ngân: toast '#xxxxx · Gọi khách lấy món' + chấm đỏ cạnh 'Pha chế' (≤ 15 giây); TV: sang cột Sẵn sàng")
tc(KI, KI_NH, "/pos/kitchen", "Xem các tab của màn Pha chế", "—",
   "Pha chế chỉ thấy tab 'Chưa làm' và 'Đã hoàn thành' (xem); không có nút 'Đã hoàn thành' (bước giao món là của thu ngân)")
tc(KI, KI_NH, "/pos/kitchen > đơn bất kỳ > In tem / phiếu pha chế", "Bấm in tem ly và phiếu pha chế", "Đơn đang Chưa làm",
   "Tem ly: mỗi ly một tem (mã ngắn, món, size, đường / đá / topping); phiếu pha chế không in giá")
tc(KI, KI_NH, "Thanh địa chỉ", "Gõ /pos/orders và /pos", "—", "Tự chuyển về /pos/kitchen (pha chế không bán, không thu tiền, không trả đơn)")
tc(CA, CA_NH, "Pha chế > tab Đã làm", "Bấm 'Đã hoàn thành' đơn 1", "Đơn 1", "Đơn sang tab Đã hoàn thành; chấm đỏ giảm; TV: đơn biến mất")
tc(CA, CA_NH, "/pos", "Đơn 2: Tại quán, chọn thẻ bàn NH1; khách: gõ SĐT 0901000003 (Lê Ngọc Mai); Latte M x2 > Tạo đơn > Thu tiền mặt",
   "Latte M 35.000 x2; thẻ NH1", "Giỏ: Latte giảm 10% → 63.000; hiện điểm của khách (0 điểm); đơn Đã thanh toán, thẻ NH1 Đang dùng")
tc(MA, MA_NH, "/pos/kitchen", "Quản lý mở màn Pha chế", "—", "Quản lý thấy cả 3 tab Chưa làm / Đã làm / Đã hoàn thành và làm được mọi bước chuyển")
tc(CA, CA_NH, "/pos", "Đơn 3 (thử lỗi): Tại quán, chọn lại thẻ NH1 > Tạo đơn", "Cà phê đen S", "Bị chặn: 'Thẻ bàn số NH1 đang giữ cho đơn …'; chọn NH2 thì tạo được",
   "Đơn này để dùng ở bước hủy nháp bên dưới (để nháp)")
tc(KI, KI_NH, "/pos/kitchen", "Đơn 2: 'Đã làm'", "Đơn 2", "Thu ngân nhận toast 'Bàn NH1 sẵn sàng phục vụ'")
tc(CA, CA_NH, "Pha chế > tab Đã làm", "Đơn 2: 'Đã hoàn thành'", "Đơn 2", "Thẻ NH1 trả về Sẵn sàng (chọn lại được ở đơn mới)")
tc(CA, CA_NH, "Đơn hàng > đơn nháp (đơn 3) > Hủy", "Lý do 'Nhập sai đơn' > Xác nhận", "Đơn 3",
   "Đơn chuyển Đã hủy; thẻ NH2 trả lại; Desk: custom_cancel_reason = 'Thủ công: Nhập sai đơn'")
tc(CA, CA_NH, "/pos", "Đơn 4 (KM + topping + giảm hóa đơn): Mang đi. Trà sữa trân châu M x2; Trà đào cam sả L x2 chọn Topping Thạch; Latte L x1. Xem giỏ",
   "TS trân châu M 35.000 x2 (+ tặng 1); Trà đào L 35.000 x2 + Thạch 5.000 x2; Latte L 40.000",
   "Giỏ có dòng tặng 'Trà sữa trân châu · M' 0đ; Phụ thu topping 10.000; Giảm hóa đơn 5% = 9.000 (tính trên tiền món 180.000, không gồm topping); Tổng 181.000",
   "Số giảm hóa đơn theo quy tắc options.md §10; lệch thì ghi số thực tế + chụp màn hình")
tc(CA, CA_NH, "/pos > Tạo đơn > Đơn hàng > QR", "Tạo đơn 4, bấm 'QR'", "Đơn 4",
   "Hiện VietQR 181.000; thẻ 'Chờ QR'; màn khách hiện mã VietQR; nút Thu tiền mặt vẫn có")
tc(CA, CA_NH, "Đơn hàng > khung QR đơn 4", "Bấm × đóng mã QR (khách đổi ý muốn trả tiền mặt)", "Đơn 4",
   "Màn khách (/pos/customer) tắt QR ngay, vẫn hiện đơn + số tiền; thẻ đơn đổi 'Chờ QR' -> 'QR đã đóng'")
tc(CA, CA_NH, "Đơn hàng > đơn 4 > QR", "Bấm 'QR' lần nữa (khách lại muốn chuyển khoản)", "Đơn 4",
   "Hiện lại đúng mã QR cũ (cùng nội dung chuyển khoản); màn khách hiện lại QR; thẻ 'Chờ QR'")
tc(ADMIN, "WSL Ubuntu", "Terminal", "Chạy lệnh giả lập SePay chuyển ĐỦ cho đơn 4", SIM,
   "HTTP 200, 'Xác nhận thanh toán SePay thành công'; đơn 4 Đã thanh toán (≤ 5 giây trên màn Đơn hàng); màn khách 'Thanh toán thành công'")
tc(CA, CA_NH, "/pos", "Đơn 5 (đổi điểm): khách SĐT 0901000001 (Nguyễn Minh Anh, 100 điểm). Bạc xỉu M + Cà phê đen M; nhập đổi 20 điểm > Tạo đơn > Thu tiền mặt",
   "Bạc xỉu M 30.000; Cà phê đen M 25.000; đổi 20 điểm = 20.000", "Giỏ: Tạm tính 55.000; 'Đổi 20 điểm' -20.000; phải thu 35.000; đơn Đã thanh toán")
tc(CA, CA_NH, "/pos > tìm khách 0901000001", "Chọn lại khách (đơn mới, chưa tạo)", "—",
   "Điểm còn 83 (= 100 - 20 + 3 điểm tích từ 35.000)", "ERPNext tích điểm = phần nguyên(tổng tiền / 10.000)")
tc(CA, CA_NH, "/pos", "Thử lỗi đổi điểm: khách 0901000002 (Trần Hoàng Nam, 50 điểm), Nước suối x1, nhập đổi 60 điểm; rồi nhập đổi 50 điểm",
   "Nước suối 20.000", "60 điểm: báo không đủ điểm. 50 điểm (= 50.000 > tổng 20.000): bị chặn / giới hạn, tổng không âm", "Bỏ giỏ sau khi thử")
tc(CA, CA_NH, "/pos", "Đơn 6 (tặng hàng, không pha chế): Mang đi, Nước suối x2 > Tạo đơn > Thu tiền mặt",
   "Nước suối 20.000 x2", "Giỏ có dòng tặng 'Nước suối đóng chai' 0đ (tổng 3 chai, trả 40.000); sau thu tiền: KHÔNG hiện ở màn Pha chế; TV: cột Sẵn sàng ngay")
tc(CA, CA_NH, "Pha chế > tab Đã làm", "Đơn 6: 'Đã hoàn thành'", "Đơn 6", "Đơn kết thúc")
tc(CA, CA_NH, "/pos", "Thử tạo khách mới: Thêm khách, tên 'Khách UAT 01', SĐT 0909123456 > chọn vào giỏ", "SĐT chưa có trong hệ thống",
   "Tạo được khách, gắn vào giỏ; tìm lại bằng 0909123456 thấy khách", "Bỏ giỏ sau khi thử")
tc(CA, CA_NH, "/pos", "Thử vượt tồn: Bánh Croissant, gõ số lượng 999 trong giỏ", "Tồn Croissant NH (sau mua hàng ~30)",
   "Số lượng tự hạ về mức tồn + toast 'chỉ còn N'; nút + tắt ở mức tồn", "Bỏ giỏ sau khi thử")
tc(CA, CA_NH, "/pos", "Đơn 7 (để trả hàng): Mang đi, Bánh Croissant x2 + Nước suối x1 > Tạo đơn > Thu tiền mặt",
   "Croissant 25.000 x2; Nước suối 20.000", "Tổng 70.000; Đã thanh toán; không vào màn Pha chế")
tc(CA, CA_NH, "Đơn hàng > đơn 7 > Trả đơn", "Chọn 1 Croissant, lý do 'Khách đổi ý' > Xác nhận > In phiếu trả", "1 Croissant",
   "'Hoàn tiền mặt 25.000'; tự sang tab 'Đã trả', phiếu trả bắt buộc in; đơn gốc huy hiệu 'Đã trả một phần'")
tc(MA, MA_NH, "/pos/orders > đơn 7 > Trả đơn", "Trả nốt các món còn lại", "1 Croissant + 1 Nước suối", "Tổng hoàn 70.000; 'Đã trả toàn bộ'; nút Trả đơn biến mất")
tc(CA, CA_NH, "/pos", "Đơn 8: Mang đi, Cà phê đen S > Tạo đơn > Thu tiền mặt (để Chưa làm)", "20.000", "Đơn Đã thanh toán, Chưa làm")
tc(KI, KI_NH, "/pos/kitchen", "Đơn 8: 'Đã làm'", "Đơn 8", "Đơn sang Đã làm")
tc(CA, CA_NH, "Đơn hàng > đơn 8 > Trả đơn", "Mở hộp trả đơn", "Đơn 8", "Dòng cà phê mờ 'Đã pha chế, không thể trả'")
tc(CA, CA_NH, "Đơn hàng > đơn 8 > Xử lý đơn", "Chọn 'Khách không nhận', lý do 'Khách bỏ về'", "Đơn 8", "Đơn kết thúc 'Khách không nhận'; rời tab Đã làm")
tc(CA, CA_NH, "/pos", "Đơn 9: Mang đi, Trà chanh M > Tạo đơn > Thu tiền mặt (để Chưa làm)", "25.000", "Đơn Đã thanh toán, Chưa làm")
tc(CA, CA_NH, "Đơn hàng > đơn 9 > Xử lý đơn", "Mở danh sách kết quả", "Đơn 9",
   "Đơn Chưa làm chỉ cho chọn 'Không thực hiện được' (không có 'Khách không nhận'); lý do bắt buộc. Chọn 'Hết nguyên liệu' > Xác nhận")
tc(CA, CA_NH, "Đơn hàng > đơn đã thanh toán", "Tìm nút hủy đơn đã thanh toán", "Đơn bất kỳ", "Thu ngân KHÔNG có nút hủy đơn đã thanh toán")
tc(CA, CA_NH, "/pos", "Đơn 10: Mang đi, Cà phê sữa S > Tạo đơn > Thu tiền mặt (để Chưa làm)", "25.000", "Đơn Đã thanh toán, Chưa làm")
tc(MA, MA_NH, "/pos/orders > đơn 10 > Hủy đơn đã thanh toán", "Lý do 'Khách hủy' > Xác nhận", "Đơn 10",
   "Đơn chuyển Đã hủy; rời màn Pha chế + TV; (nếu đơn đã 'Đã làm' thì không hủy được)")

sec("6. ĐẶT MÓN QR CỦA KHÁCH + THANH TOÁN CHUYỂN KHOẢN (lưu ảnh QR; lệch / trùng chỉ gắn cờ \"Cần xử lý\"; đóng QR)")
tc(GUEST, "SĐT mới 0912000001", QR_NH, "Mở link, đăng nhập SĐT + tên 'Khách QR 1'", "—",
   "Logo + tên 'LC Nguyễn Huệ', banner (nếu có); vào menu", "Mở bằng localhost để cùng máy test")
tc(GUEST, "Khách QR 1", "/order > menu > giỏ", "Mang đi: Trà chanh M + Trà sữa truyền thống M chọn Topping Trân châu > Đặt món",
   "25.000 + 30.000 + 10.000", "Giỏ tổng 65.000; màn thanh toán: VietQR 65.000 + đếm ngược 15 phút")
tc(GUEST, "Khách QR 1", "/order > màn thanh toán", "Bấm 'Lưu ảnh QR'; bấm 'Chép' ở Nội dung chuyển khoản", "—",
   "Điện thoại: bảng chia sẻ -> Lưu hình ảnh (máy tính: tải file <mã đơn>.png); chép được nội dung; có ghi chú mã QR hết hạn sau khoảng 15 phút; "
   "KHÔNG hiện số tài khoản", "Máy không lưu được: nhấn giữ ảnh QR -> Lưu ảnh")
tc(ADMIN, "WSL Ubuntu", "Terminal", "Giả lập chuyển ĐỦ cho đơn QR (số đơn xem ở màn Đơn hàng, chip QR)", SIM,
   "Điện thoại: đã thanh toán > 'Đơn của tôi' Đang chuẩn bị; Đơn hàng / Pha chế có chip 'QR'")
tc(KI, KI_NH, "/pos/kitchen", "Xem đơn QR ở tab Chưa làm", "Đơn QR", "Thẻ đơn có chip 'QR', món + tùy chọn (topping Trân châu)")
tc(KI, KI_NH, "/pos/kitchen", "Đơn QR: 'Đã làm'", "Đơn QR", "Điện thoại: banner 'mời đến quầy nhận' + rung / bíp; thu ngân KHÔNG nhận toast (đơn QR)")
tc(CA, CA_NH, "Pha chế > tab Đã làm", "Đơn QR: 'Đã hoàn thành'", "Đơn QR", "Điện thoại: đơn sang Lịch sử")
tc(GUEST, "SĐT 0901000002 (Trần Hoàng Nam)", QR_NH, "Thoát, đăng nhập lại bằng 0901000002", "Khách thành viên 50 điểm",
   "Hiện điểm + hạng của khách; KHÔNG có ô đổi điểm (kênh QR chưa có OTP)")
tc(GUEST, "Khách QR 1", "/order", "Đặt đơn QR mới: Cà phê sữa M", "30.000", "VietQR 30.000")
tc(ADMIN, "WSL Ubuntu", "Terminal", "Giả lập chuyển THIẾU 10.000 (hiếm vì QR động, thử lớp bảo vệ)", SIM + " --delta -10000",
   "Điện thoại: 'Đang kiểm tra thanh toán', ẩn mã QR, không lưu / sinh lại QR được; Đơn hàng: nhãn 'Cần xử lý', chi tiết 'Chuyển thiếu: đã nhận 20.000 / cần 30.000'")
tc(CA, CA_NH, "Đơn hàng > đơn QR thiếu", "Thử 'Thu tiền mặt'", "—", "Nút Thu tiền mặt bị khóa (server cũng chặn); KHÔNG có nút thu bù / xác nhận / hoàn",
   "Xử lý tay ngoài hệ thống (gọi khách, hoàn tiền nếu cần)")
tc(CA, CA_NH, "Đơn hàng > đơn QR thiếu > Hủy đơn", "Lý do 'Khác' + ghi chú 'đã hoàn tiền tay' > tick xác nhận > Hủy", "—",
   "Có cảnh báo 'chỉ hủy sau khi đã hoàn tiền cho khách ngoài hệ thống'; đơn chuyển Đã hủy")
tc(CA, CA_NH, "/pos > Tạo đơn > QR", "Đơn tại quầy: Cà phê đen M > Tạo đơn > QR", "25.000", "VietQR 25.000")
tc(ADMIN, "WSL Ubuntu", "Terminal", "Giả lập chuyển DƯ 5.000", SIM + " --delta 5000",
   "Đơn vẫn nháp, nhãn 'Cần xử lý' ('Chuyển dư: đã nhận 30.000 / cần 25.000'); KHÔNG tự xác nhận", "Để nguyên để thử cảnh báo đóng ca (mục 9)")
tc(CA, CA_NH, "/pos > Tạo đơn > QR > đóng QR > Thu tiền mặt", "Đơn tại quầy: Nước suối x1 > Tạo đơn > QR > × đóng QR > Thu tiền mặt", "20.000",
   "Màn khách: tắt QR khi đóng, rồi 'Thanh toán thành công' ~5 giây và về màn chờ; đơn Đã thanh toán bằng tiền mặt")
tc(ADMIN, "WSL Ubuntu", "Terminal", "Giả lập chuyển ĐỦ cho đơn vừa thu tiền mặt (khách đã quét QR trước khi đóng)", SIM,
   "Phản hồi 'cần đối soát'; đơn giữ thanh toán tiền mặt; nhãn 'Cần xử lý' (Thanh toán trùng); thu ngân tạo đơn thấy toast trên /pos + chuông Desk; quản lý nhận thông báo",
   "Hoàn tiền trùng làm tay ngoài hệ thống")
tc(CA, CA_NH, "/pos > Tạo đơn > QR > đóng QR", "Đơn tại quầy: Trà chanh S > Tạo đơn > QR > × đóng QR (chưa thu tiền)", "20.000", "Thẻ 'QR đã đóng'")
tc(ADMIN, "WSL Ubuntu", "Terminal", "Giả lập chuyển ĐỦ cho đơn Trà chanh (tiền về sau khi đã đóng QR)", SIM,
   "Đơn tự xác nhận Đã thanh toán (chuyển khoản); màn khách 'Thanh toán thành công' nếu đang hiện đơn này")
tc(GUEST, "Khách QR 1", QR_LL, "Mở link QR của Lê Lợi (chưa có ca Lê Lợi mở)", "—", "Báo 'Quán chưa mở bán'")

sec("7. CHI NHÁNH KHÁC + TỒN KHO THẤP (Lê Lợi)")
tc(CA, CA_LL, "POS Opening Entry > + Add", "POS Profile = POS - Chi nhánh LC Lê Lợi, Cash 300.000 > Submit", "—", "Ca Lê Lợi Open")
tc(CA, CA_LL, "/pos (Lê Lợi)", "Xem thẻ món Latte", "Sữa tươi LL chỉ 250 ml (Latte M cần 220 ml, L cần 280 ml)",
   "Latte L: 0 (đỏ, mờ, không thêm được); Latte M: còn 1; Bạc xỉu M: 1")
tc(CA, CA_LL, "/pos (Lê Lợi)", "Latte M, bấm + lên 2", "—", "Không tăng quá 1 + toast 'chỉ còn 1'")
tc(CA, CA_LL, "/pos (Lê Lợi)", "Bán Latte M x1, Thu tiền mặt", "35.000", "Đã thanh toán; Latte M về 0")
tc(KI, "pha-che.ll@example.com (LL)", "/pos/kitchen", "Đăng nhập pha chế Lê Lợi; bấm 'Đã làm' đơn Latte", "—",
   "Chỉ thấy đơn Lê Lợi (Latte M vừa bán), không thấy đơn Nguyễn Huệ; đơn sang Đã làm")
tc(CA, CA_LL, "Pha chế > tab Đã làm", "Đơn Latte: 'Đã hoàn thành'", "—", "Đơn kết thúc (không chặn đóng ca Lê Lợi)")
tc(GUEST, "Khách QR 1", QR_LL, "Mở lại link QR Lê Lợi > đăng nhập > đặt món > thanh toán", "—",
   "Không đặt / thanh toán QR được: thông báo tiếng Việt (chi nhánh chưa cấu hình thanh toán chuyển khoản)", "Lê Lợi cố ý chưa cấu hình SePay")
tc(CA, CA_LL, "/pos/orders", "Tìm đơn của Nguyễn Huệ (gõ số đơn NH)", "Số đơn NH", "Không thấy đơn chi nhánh khác")
tc(MA, MA_LL, "Desk > POS Invoice", "Xem danh sách", "—", "Chỉ thấy đơn của Lê Lợi")
tc(MA, MA_LL, "Purchasing > Purchase Order", "NCC Sữa, NL-002 Sữa tươi 3.000 ml, đơn giá 35, kho Lê Lợi > Submit > Create Purchase Receipt > Submit", "105.000",
   "Tồn sữa tươi LL 250 → 3.250 ml; /pos Lê Lợi: Latte M, L có hàng lại (≈ 13-14 ly M)")
tc(CA, CA_LL, "POS Closing Entry", "Đóng ca Lê Lợi (xem mục 9 cho cách đóng)", "Tiền mặt đếm = 335.000", "Đóng được; đơn Lê Lợi Consolidated")
tc(CA, CA_LL, "POS Closing Entry > + Add", "Thử đóng ca của Nguyễn Huệ", "Ca NH", "Bị chặn (chỉ đóng ca của chính mình)")

sec("8. BÁO CÁO GIỮA CA (Quản lý Nguyễn Huệ)")
tc(MA, MA_NH, "Reports > POS Shift Report", "Hôm nay, POS Profile NH", "—",
   "Ca đang mở có Check 'Open'; số hóa đơn, Cash, Bank khớp các đơn đã bán; cột Cash Refunds (manual) = 5.000")
tc(MA, MA_NH, "Reports > Stock Projected Qty", "Kho NH", "So với mốc ở mục 2",
   "TP-001 giảm theo số Croissant đã bán (đơn trả hàng cộng lại); NL-001 Cà phê hạt giảm theo định mức (Cà phê sữa M 18 g/ly…)",
   "Định mức: sheet Dữ liệu test mục 3")
tc(MA, MA_NH, "/pos/orders > Lịch sử", "Xem đơn các ngày trước", "—", "Quản lý xem được Lịch sử; thu ngân chỉ thấy Ca hiện tại")

sec("9. ĐÓNG CA (Thu ngân Nguyễn Huệ)")
tc(CA, CA_NH, "/pos", "Tạo 1 đơn nháp Cà phê đen S (không thu tiền)", "—", "Đơn nháp")
tc(CA, CA_NH, "MYPOS Cashier > Shift > POS Closing Entry > + Add", "Chọn POS Opening Entry của ca NH > Save > Submit", "—",
   "Bị chặn, liệt kê đơn nháp (và đơn Đã thanh toán còn Chưa làm / Đã làm nếu có)")
tc(CA, CA_NH, "POS Closing Entry > Save (chưa Submit)", "Lưu phiếu khi còn đơn 'Cần xử lý' (đơn chuyển dư ở mục 6)", "—",
   "Hộp cảnh báo (không chặn) liệt kê đơn nháp 'Cần xử lý'; nhưng đơn nháp kênh quầy vẫn chặn Submit như mọi đơn nháp")
tc(CA, CA_NH, "Đơn hàng", "Hủy đơn nháp Cà phê đen S (lý do 'Nhập sai đơn'); hủy đơn 'Cần xử lý' (tick xác nhận đã hoàn tiền tay); kết thúc mọi đơn còn Chưa làm / Đã làm", "—",
   "Không còn đơn dở")
tc(CA, CA_NH, "POS Closing Entry > bảng thanh toán", "Nhập Closing Amount = Expected cho Cash và QR Bank Transfer > Submit",
   "Tiền mặt dự kiến (ERPNext) = 500.000 đầu ca + các đơn tiền mặt",
   "Submit được; không còn phần 'tiền mặt cần đếm' / 'chờ hoàn' (tính năng thu bù / hoàn đã gỡ 2026-12-15)")
tc(CA, CA_NH, "Desk > POS Invoice", "Lọc POS Profile NH, hôm nay", "—", "Các đơn của ca = Consolidated; có Sales Invoice gộp (POS Invoice Merge Log)")
tc(CA, CA_NH, "/pos", "Thử tạo đơn sau khi đóng ca", "—", "Bị chặn: chưa mở ca")

sec("10. BÁO CÁO TỔNG HỢP (Quản lý + Admin)")
tc(MA, MA_NH, "Reports > POS Shift Report", "Hôm nay, POS Profile NH; Group By = Shift", "—",
   "Dòng ca đã đóng: Invoices, Cash, Bank khớp phiếu đóng ca; Returns = 2 chứng từ trả, tổng 70.000; Cash Refunds 5.000; Cash to Count = Cash − 5.000; "
   "Overpaid Awaiting Refund 2.000; dòng Total in đậm")
tc(MA, MA_NH, "POS Shift Report", "Group By = Cashier, rồi Day, POS Profile, Branch", "—",
   "Mọi cách nhóm cộng đúng; Average Sale = Sales / số hóa đơn; Hours = giờ đóng − giờ mở ca")
tc(MA, MA_NH, "Reports > POS Register", "Hôm nay, POS Profile NH", "—", "Danh sách đơn của ca theo Mode of Payment (Cash / QR Bank Transfer NH)")
tc(MA, MA_NH, "Reports > Gross Profit", "Hôm nay, Group By Item", "—", "Doanh thu + giá vốn theo món (giá vốn món pha chế lấy từ định mức nguyên liệu)")
tc(MA, MA_NH, "Reports > General Ledger", "Hôm nay, Group By Account", "—",
   "Có: Sales NH, Cash NH, Bank NH, Stock NH / COGS NH; Marketing Expenses 20.000 (tiền 20 điểm đã đổi ở đơn 5)")
tc(MA, MA_NH, "Reports > Stock Ledger", "Kho NH, hôm nay", "—",
   "Xuất kho nguyên liệu theo định mức cho từng ly; Croissant / Nước suối trừ theo số bán, cộng lại theo số trả; dòng tặng cũng trừ kho")
tc(MA, MA_NH, "Menu & Promotions > Loyalty Point Entry", "Xem danh sách", "—",
   "Lê Ngọc Mai +6 (đơn 2: 63.000); Nguyễn Minh Anh −20 và +3 (đơn 5); chỉ thấy điểm của đơn NH")
tc(MA, MA_LL, "POS Shift Report; General Ledger; Stock Projected Qty", "Mở 3 report, thử đổi bộ lọc sang NH", "—",
   "Chỉ thấy dữ liệu Lê Lợi; đổi sang NH: lỗi quyền hoặc không có dữ liệu")
tc(ADMIN, ADMIN, "MYPOS Admin > Reports", "Mở POS Shift Report, Group By Branch", "—", "Thấy cả Nguyễn Huệ và Lê Lợi")
tc(CA, CA_NH + " / " + KI_NH, "Thanh địa chỉ", "Gõ /app/query-report/POS Shift Report", "—", "Không có quyền")

sec("11. TÌNH HUỐNG BỔ SUNG (tùy chọn)")
tc(GUEST, "Khách QR 1", QR_NH, "Đặt đơn QR, KHÔNG thanh toán, chờ > 20 phút (cần ca NH đang mở + scheduler bật)", "—",
   "Đơn tự chuyển Đã hủy, lý do 'Tự động (QR hết hạn): …'")
tc(CA, CA_NH + " + máy thứ 2", "/pos trên 2 máy", "Khi tồn Croissant còn 1: 2 máy cùng thêm 1 Croissant, bấm Tạo đơn gần như cùng lúc", "—",
   "Một máy tạo được; máy kia báo 'Không đủ hàng để tạo đơn …'")
tc(CA, "thungan.thuduc@example.com (TD)", "/pos (Thủ Đức, cần mở ca TD)", "Xem Trà đào cam sả và Nước suối", "TD: Đào ngâm = 0, Nước suối = 0",
   "Trà đào (mọi size) và Nước suối hiện 0, không thêm được")

HEAD = ["STT", "Mã TC", "Role", "Tài khoản (chi nhánh)", "Màn hình / đường dẫn", "Bước thực hiện", "Dữ liệu mẫu", "Kết quả mong đợi",
        "Status", "Ghi chú / Issue"]
WIDTH = [6, 8, 14, 26, 30, 48, 30, 52, 10, 34]


def build_script(wb):
    ws = wb.create_sheet(SHEET)
    thin = Side(style="thin", color="BFBFBF")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    wrap = Alignment(wrap_text=True, vertical="top")
    ws["A1"] = "KỊCH BẢN KIỂM THỬ TOÀN LUỒNG MYPOS — 3 role POS CASHIER / POS KITCHEN / POS MANAGER"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = (f"Site {URL} | Chi nhánh chính: LC Nguyễn Huệ (NH, đã bật SePay) | Phụ: LC Lê Lợi (LL, chưa bật SePay, sữa tươi thấp) | "
                "Làm từ trên xuống; ghi số đơn vào Ghi chú. Dữ liệu + tài khoản: sheet 'Dữ liệu test'.")
    ws["A2"].alignment = Alignment(wrap_text=True)
    ws.merge_cells("A2:J2")
    ws.row_dimensions[2].height = 30
    ws["A3"], ws["C3"], ws["E3"], ws["G3"] = "Tổng:", None, None, None
    hdr_row = 5
    last = hdr_row + len(R)
    rng = f"I{hdr_row + 1}:I{last}"
    ws["A3"] = "Tổng TC"
    ws["B3"] = f'=COUNTA(B{hdr_row + 1}:B{last})'
    ws["C3"] = "PASS"
    ws["D3"] = f'=COUNTIF({rng},"PASS")'
    ws["E3"] = "FAIL"
    ws["F3"] = f'=COUNTIF({rng},"FAIL")'
    ws["G3"] = "Chưa test / BLOCKED / N/A"
    ws["H3"] = f'=B3-D3-F3'
    for c in ("A3", "C3", "E3", "G3"):
        ws[c].font = Font(bold=True)
    for i, h in enumerate(HEAD, start=1):
        cell = ws.cell(hdr_row, i, h)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="4B3621")
        cell.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
        cell.border = border
        ws.column_dimensions[cell.column_letter].width = WIDTH[i - 1]
    sec_fill = PatternFill("solid", fgColor="EADBC8")
    role_fill = {CA: "E2EFDA", KI: "FFF2CC", MA: "DDEBF7"}
    r, n, part, k = hdr_row, 0, 0, 0
    for row in R:
        r += 1
        if row[0] == "#":
            part += 1
            k = 0
            ws.cell(r, 1, row[1]).font = Font(bold=True)
            for col in range(1, len(HEAD) + 1):
                ws.cell(r, col).fill = sec_fill
                ws.cell(r, col).border = border
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=len(HEAD))
            continue
        n += 1
        k += 1
        role, acc, screen, step, data, expect, note = row
        vals = [n, f"P{part - 1}-{k:02d}", role, acc, screen, step, data, expect, "", note]
        for col, v in enumerate(vals, start=1):
            cell = ws.cell(r, col, v)
            cell.alignment = wrap
            cell.border = border
        if role in role_fill:
            ws.cell(r, 3).fill = PatternFill("solid", fgColor=role_fill[role])
        ws.cell(r, 3).font = Font(bold=True)
    # cột B tổng chỉ đếm dòng có Mã TC: dòng tiêu đề nhóm ghi ở cột A (đã merge) -> cột B trống
    dv = DataValidation(type="list", formula1='"PASS,FAIL,BLOCKED,N/A"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(rng)
    ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"PASS"'], fill=PatternFill("solid", fgColor="C6EFCE")))
    ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"FAIL"'], fill=PatternFill("solid", fgColor="FFC7CE")))
    ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=['"BLOCKED"'], fill=PatternFill("solid", fgColor="FFEB9C")))
    ws.freeze_panes = f"C{hdr_row + 1}"
    ws.auto_filter.ref = f"A{hdr_row}:J{last}"
    return n


DATA = [
    ("1. Tài khoản test (mật khẩu dev = giá trị SEED_STAFF_PASSWORD đã đặt khi seed stage 3)",
     ["Tài khoản", "Role", "Chi nhánh / POS Profile", "Dùng cho"],
     [["thungan.nguyenhue@example.com", CA, "LC Nguyễn Huệ / POS - Chi nhánh LC Nguyễn Huệ", "Thu ngân chính"],
      ["pha-che.nh@example.com", KI, "LC Nguyễn Huệ", "Pha chế + TV /pos/status"],
      ["quan-ly.nh@example.com", MA, "LC Nguyễn Huệ", "Quản lý chính: mua hàng, xử lý tiền, báo cáo"],
      ["thungan.leloi@example.com", CA, "LC Lê Lợi / POS - Chi nhánh LC Lê Lợi", "Chi nhánh thứ 2, tồn thấp"],
      ["pha-che.ll@example.com", KI, "LC Lê Lợi", "(dự phòng)"],
      ["quan-ly.ll@example.com", MA, "LC Lê Lợi", "Kiểm cô lập chi nhánh, mua sữa tươi"],
      ["thungan.thuduc@example.com", CA, "LC Thủ Đức / POS - Chi nhánh LC Thủ Đức", "Tùy chọn: món hết hàng"],
      ["pha-che.td@example.com / quan-ly.td@example.com", f"{KI} / {MA}", "LC Thủ Đức", "(dự phòng)"],
      ["Administrator", "System Manager", "Mọi chi nhánh", "Chuẩn bị, chạy lệnh giả lập, báo cáo toàn hệ thống"]]),
    ("2. Chi nhánh",
     ["Chi nhánh", "Kho", "Price List bán", "Thanh toán", "Ghi chú"],
     [["LC Nguyễn Huệ (NH)", "Kho chi nhánh LC Nguyễn Huệ - LC", "Giá bán Chi nhánh LC Nguyễn Huệ", "Cash NH (mặc định) + QR Bank Transfer NH — SePay ĐÃ bật",
       "Có luật giảm hóa đơn 5% từ 150.000; thẻ bàn NH1..NH6"],
      ["LC Lê Lợi (LL)", "Kho chi nhánh LC Lê Lợi - LC", "Giá bán Chi nhánh LC Lê Lợi", "Cash LL + QR LL — SePay CHƯA bật", "Sữa tươi 250 ml; thẻ LL1..LL6"],
      ["LC Thủ Đức (TD)", "Kho chi nhánh LC Thủ Đức - LC", "Giá bán Chi nhánh LC Thủ Đức", "Cash TD + QR TD — SePay CHƯA bật",
       "Đào ngâm 0, Nước suối 0; thẻ TD1..TD6"]]),
    ("3. Menu + giá bán (giống nhau 3 chi nhánh) + định mức chính",
     ["Mã", "Món", "Giá S / M / L (hoặc giá)", "Gửi pha chế", "Định mức size M (Product Bundle)"],
     [["TP-003", "Cà phê đen", "20.000 / 25.000 / 30.000", "Có", "Cà phê hạt 18 g, đá 120 g, ly M, nắp, ống hút"],
      ["TP-004", "Cà phê sữa", "25.000 / 30.000 / 35.000", "Có", "Cà phê hạt 18 g, sữa đặc 25 ml, đá 120 g, ly M…"],
      ["TP-005", "Bạc xỉu", "25.000 / 30.000 / 35.000", "Có", "Cà phê 12 g, sữa tươi 140 ml, sữa đặc 25 ml, đá 100 g…"],
      ["TP-006", "Latte", "30.000 / 35.000 / 40.000", "Có", "Cà phê 18 g, sữa tươi 220 ml (L: 280 ml), đá 120 g…"],
      ["TP-007", "Trà đào cam sả", "25.000 / 30.000 / 35.000", "Có", "Trà 4 g, siro đào 25 ml, đào ngâm 50 g, đường 9 g, sả, cam, đá…"],
      ["TP-008", "Trà chanh", "20.000 / 25.000 / 30.000", "Có", "Trà 4 g, đường 12 g, chanh 30 g, đá 120 g…"],
      ["TP-009", "Trà sữa truyền thống", "25.000 / 30.000 / 35.000", "Có", "Trà 3 g, sữa tươi 90 ml, bột kem 16 g, đường 12 g, đá…"],
      ["TP-010", "Trà sữa trân châu", "30.000 / 35.000 / 40.000", "Có", "Như TP-009 + trân châu khô 20 g"],
      ["TP-002", "Nước suối đóng chai", "20.000", "Không", "Hàng tồn kho trực tiếp (NH 54 chai)"],
      ["TP-001", "Bánh Croissant", "30.000", "Không", "Hàng tồn kho trực tiếp (NH 12 cái trước mua hàng)"]]),
    ("4. Khách hàng + điểm (chương trình 'Khách thành viên': 10.000đ = 1 điểm; 1 điểm = 1.000đ; TK chi phí Marketing Expenses - LC)",
     ["Khách", "SĐT", "Nhóm", "Điểm ban đầu"],
     [["Nguyễn Minh Anh", "0901000001", "Khách thành viên", "100"], ["Trần Hoàng Nam", "0901000002", "Khách thành viên", "50"],
      ["Lê Ngọc Mai", "0901000003", "Khách thành viên", "0"], ["Phạm Đức Huy … Phan Nhật Minh", "0901000004 … 0901000012", "Khách thành viên", "0"],
      ["Công ty TNHH An Phúc / Minh Thành", "0281000001 / 0281000002", "Khách doanh nghiệp (không tích điểm)", "—"],
      ["Khách vãng lai", "—", "Khách lẻ (mặc định khi không chọn khách)", "Không tích điểm"]]),
    ("5. Khuyến mãi (Pricing Rule đang bật)",
     ["Luật", "Áp dụng", "Ví dụ"],
     [["Latte từ 2 ly giảm 10%", "TP-006 mọi size, tổng SL trong đơn ≥ 2", "2 Latte M: 70.000 → 63.000"],
      ["Croissant giảm 5.000", "TP-001", "30.000 → 25.000"],
      ["Mua 2 Nước suối tặng 1", "TP-002 SL ≥ 2", "Thêm dòng tặng 0đ"],
      ["Mua 2 Trà sữa trân châu tặng 1 (cùng size)", "TP-010 SL ≥ 2", "Tặng đúng size đã mua"],
      ["Hoá đơn từ 150.000 giảm 5%", "Price List NH, tiền món (chưa gồm topping) ≥ 150.000", "Giảm 5% tiền món"]]),
    ("6. Tùy chọn món",
     ["Nhóm", "Giá trị", "Áp dụng"],
     [["Mức đường (Chọn 1, bắt buộc)", "0 / 30 / 50 / 70 / 100% (mặc định 100%)", "Đồ uống, trừ Nước suối"],
      ["Mức đá (Chọn 1, bắt buộc)", "0 / 50 / 70 / 100% (mặc định 100%)", "Đồ uống, trừ Nước suối"],
      ["Topping (Chọn nhiều)", "Trân châu +10.000; Thạch +5.000; Kem cheese +15.000", "Chỉ Trà, Trà sữa"]]),
    ("7. Đặt món QR, thẻ bàn, mua hàng",
     ["Mục", "Giá trị", "Ghi chú"],
     [["Link QR Nguyễn Huệ", QR_NH, "Nếu không mở được localhost, thay bằng http://local.com:8002/order/…"],
      ["Link QR Lê Lợi", QR_LL, "Lê Lợi chưa bật SePay → không thanh toán QR được"],
      ["Thẻ bàn", "NH1..NH6, LL1..LL6, TD1..TD6", "Chỉ đơn Tại quán"],
      ["Nhà cung cấp", "NCC Cà phê, NCC Sữa, NCC Nguyên liệu pha chế, NCC Bao bì, NCC Bánh đóng gói, NCC Trái cây tươi, NCC Nước uống đóng chai", ""],
      ["Giá mua (Giá mua Chi nhánh …)", "Croissant 15.000; Nước suối 6.000; Sữa tươi 35 / ml; Cà phê hạt 250 / g", ""]]),
    ("8. Lệnh giả lập SePay báo tiền chuyển khoản (thay cho chuyển tiền thật; chạy trong WSL Ubuntu, site phải đang chạy)",
     ["Việc", "Lệnh"],
     [["Chuẩn bị (mỗi terminal 1 lần)",
       'PY=~/frappe-bench/env/bin/python; REPO="/mnt/c/Users/ADMIN/OneDrive/Pictures/Năm 4 UIT/ERPNEXT/PROJECTPOS"; cd ~/frappe-bench/sites'],
      ["Chuyển đủ", '"$PY" "$REPO/tools/uat/sepay_pay.py" --invoice <số đơn, vd. 03210>'],
      ["Chuyển thiếu 10.000", '"$PY" "$REPO/tools/uat/sepay_pay.py" --invoice <số đơn> --delta -10000'],
      ["Chuyển dư 5.000", '"$PY" "$REPO/tools/uat/sepay_pay.py" --invoice <số đơn> --delta 5000'],
      ["Chuyển đúng một số tiền", '"$PY" "$REPO/tools/uat/sepay_pay.py" --invoice <số đơn> --amount 5000'],
      ["Lưu ý", "Đơn phải đã có mã thanh toán (đã bấm 'QR' ở Đơn hàng, hoặc khách đã đặt ở /order). Chỉ chi nhánh NH có Secret HMAC."]]),
]


def build_data(wb):
    ws = wb.create_sheet(DATA_SHEET)
    ws.column_dimensions["A"].width = 44
    for col in "BCDE":
        ws.column_dimensions[col].width = 40
    thin = Side(style="thin", color="BFBFBF")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    r = 1
    ws.cell(r, 1, "DỮ LIỆU MẪU + TÀI KHOẢN CHO KỊCH BẢN KIỂM THỬ (site dev local.com, đối chiếu 2026-12-11)").font = Font(bold=True, size=13)
    r += 2
    for title, head, rows in DATA:
        ws.cell(r, 1, title).font = Font(bold=True, size=12)
        r += 1
        for i, h in enumerate(head, start=1):
            c = ws.cell(r, i, h)
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="4B3621")
            c.border = border
        for row in rows:
            r += 1
            for i, v in enumerate(row, start=1):
                c = ws.cell(r, i, v)
                c.alignment = Alignment(wrap_text=True, vertical="top")
                c.border = border
        r += 2


def main():
    wb = load_workbook(XLSX)
    for name in (SHEET, DATA_SHEET):
        if name in wb.sheetnames:
            del wb[name]
    n = build_script(wb)
    build_data(wb)
    wb.save(XLSX)
    print(f"OK: {n} test case, sheet '{SHEET}' + '{DATA_SHEET}' -> {XLSX}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
