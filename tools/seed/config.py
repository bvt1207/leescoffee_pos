"""Cấu hình nạp dữ liệu demo từ "Data_Test.xlsx" / "Data Test.xlsx" (quyết định Van 2026-11-28, bản chốt cuối).

Không chứa tên Company / abbr: loader đọc từ site (common.Ctx). Không import frappe (clean.py dùng chung).
"""

# --- Đổi tên chi nhánh (Q5): một quy tắc cho mọi nơi ---------------------------
# "Chi nhánh A" -> "Chi nhánh LC Nguyễn Huệ" (giữ nguyên hoa / thường của "Chi"),
# áp cho Branch, Cost Center, Account, Mode of Payment, Price List, Warehouse, CSV tồn đầu kỳ.
BRANCH_KEYS = ("A", "B", "C")
BRANCH_LABEL = {
    "A": "LC Nguyễn Huệ",
    "B": "LC Lê Lợi",
    "C": "LC Thủ Đức",
}
BRANCH_TOKEN_RE = r"(?i)\b(chi nhánh)\s+([ABC])(?=$|[\s\-])"

# Hậu tố công ty trong file nguồn (vd " - LC") bị bỏ; loader thêm " - <abbr của site>".
SOURCE_SUFFIX_RE = r"\s+-\s+[A-Za-z]{1,8}$"

# --- File / sheet nguồn ---------------------------------------------------------
# Tên file chấp nhận (đúng 1 file tồn tại; có cả 2 -> dừng). Data.xlsx cũ bị bỏ qua.
XLSX_FILES = ("Data_Test.xlsx", "Data Test.xlsx")
OPENING_CSV_FILE = "LC_TON_DAU_KY_ERPNext_V16.csv"  # nguồn tồn đầu kỳ (khớp sheet Item)

SHEET_COMPANY = "Company (Ko cần import)"  # chỉ đọc tên Company trong file để nhận diện cột cha
SHEET_BRANCH = "Branch"
SHEET_COST_CENTER = "Cost center"
SHEET_ACCOUNT = "Account"
SHEET_MODE_OF_PAYMENT = "Mode of payment"
SHEET_WAREHOUSES = ("Warehouse (lần 1)", "Warehouse (lần 2)")
SHEET_UOM = "UOM"
SHEET_ITEM_GROUPS = ("Item group (lần 1)", "Item group (lần 2)", "Item group (lần 3)")
SHEET_ITEM = "Item"
SHEET_VARIANT = "Item - Các biến thể"
SHEET_PRICE_LIST = "Price list"
SHEET_SELLING = "Item price - giá bán"
SHEET_BUYING = "Item price - giá mua NVL"
SHEET_CUSTOMER_GROUP = "Customer group"
SHEET_CUSTOMER = "Customer"
SHEET_PRODUCT_BUNDLE = "Product Bundle"  # bước riêng, làm sau khi POS chạy; clean chỉ xuất CSV
SHEET_SUPPLIER_GROUP = "Supplier group"  # chỉ nạp khi with_suppliers
SHEET_SUPPLIER = "Supplier"

# Gốc cây trên site (cột cha trong file trỏ tới các gốc này -> loader tự tìm gốc của Company).
ROOT_WAREHOUSE_BASE = "All Warehouses"
ROOT_ITEM_GROUP = "All Item Groups"
ROOT_CUSTOMER_GROUP = "All Customer Groups"
ROOT_SUPPLIER_GROUP = "All Supplier Groups"

# --- UOM: ưu tiên dạng có sẵn trên site -----------------------------------------
UOM_MAP = {"lít": "Litre", "ml": "Millilitre", "gram": "Gram", "kg": "Kg"}  # khóa viết thường
SITE_UOMS = ("Litre", "Millilitre", "Gram", "Kg")  # phải có sẵn, không sửa

# --- Size (Q1): dùng lại Small / Medium / Large có sẵn ---------------------------
SIZE_ATTRIBUTE = "Size"
SIZE_ABBR = {"Small": "S", "Medium": "M", "Large": "L"}  # mã biến thể = <template>-<abbr>

# --- Khách vãng lai (Q8) -------------------------------------------------------
WALK_IN_CUSTOMER_GROUP = "Khách lẻ"
WALK_IN_TERRITORY = "Vietnam"

# --- Thanh toán (cập nhật A, 2026-11-28) --------------------------------------------
# Mỗi chi nhánh đúng 2 Mode of Payment: "Cash - Chi nhánh LC ..." (Cash) + "QR Bank Transfer - Chi nhánh LC ..." (Bank).
# File cũ còn "Transfer - Chi nhánh ..." -> clean.py đổi tên thành "QR Bank Transfer - ..." (giữ tài khoản Bank).
MODE_TYPES_PER_BRANCH = ("Cash", "Bank")
BANK_MODE_PREFIX = "QR Bank Transfer - "
LEGACY_BANK_MODE_PREFIX = "Transfer - "

# --- Khách mẫu (cờ with_demo_customers) --------------------------------------------
DEMO_EMAIL_DOMAIN = "example.com"  # chỉ nạp khách có email đúng tên miền này

# --- Ghi chú định mức (chỉ cảnh báo) ------------------------------------------------
ICE_ITEM = "NL-008"

# --- Giai đoạn 2 (quyết định Van 2026-11-28): POS Profile + MYPOS Menu + thu ngân thử ----------
POS_PROFILE_PREFIX = "POS - "  # "POS - Chi nhánh LC Thủ Đức"
MENU_PREFIX = "Menu - "  # "Menu - Chi nhánh LC Thủ Đức" (1 menu / Price List bán của chi nhánh)
# Thứ tự món = thứ tự tab nhóm trên /pos: Cà phê -> Trà -> Trà sữa -> Đồ uống (nước suối) -> Bánh ngọt.
MENU_ITEMS = ("TP-003", "TP-004", "TP-005", "TP-006", "TP-007", "TP-008", "TP-009", "TP-010", "TP-002", "TP-001")
# Món KHÔNG gửi pha chế (cờ "Gửi pha chế" = 0 trên dòng MYPOS Menu, mypos 0.3.0): bánh + nước đóng chai, thu ngân giao tại quầy.
# Món còn lại của MENU_ITEMS = 1 (đồ uống pha chế). Dữ liệu demo -> đặt ở seed, không đặt trong app (white-label).
MENU_NO_KITCHEN = ("TP-001", "TP-002")
# Thu ngân thử: 1 user / chi nhánh, mặc định ở POS Profile chi nhánh đó. Mật khẩu Van tự đặt trên Desk.
TEST_CASHIERS = {
    "A": "thungan.nguyenhue@example.com",
    "B": "thungan.leloi@example.com",
    "C": "thungan.thuduc@example.com",
}
CASHIER_ROLE = "POS CASHIER"

# --- Giai đoạn 3 (quyết định Van 2026-11-29): dữ liệu test mypos 0.3.0 (s20-s27) ------------------------------
BRANCH_CODE = {"A": "NH", "B": "LL", "C": "TD"}  # tiền tố thẻ bàn / email nhân viên

# s20: thẻ bàn — buzzer_number là TÊN bản ghi (duy nhất toàn site) -> "NH1".."NH6", "LL1".., "TD1".. (Q2-a)
BUZZERS_PER_BRANCH = 6

# s21: tùy chọn món (MYPOS Option Group), nhận diện theo title. Phụ thu chỉ cho topping (cộng SAU CTKM, options.md §9).
OPTION_GROUPS = (
    {"title": "Mức đường", "selection_type": "Chọn 1", "required": 1, "sort_order": 10, "legacy_field": "sugar_level",
     "values": (("0%", 0, 0), ("30%", 0, 0), ("50%", 0, 0), ("70%", 0, 0), ("100%", 1, 0)),
     "targets": (("Item Group", "Đồ uống", 0), ("Item", "TP-002", 1))},
    {"title": "Mức đá", "selection_type": "Chọn 1", "required": 1, "sort_order": 20, "legacy_field": "ice_level",
     "values": (("0%", 0, 0), ("50%", 0, 0), ("70%", 0, 0), ("100%", 1, 0)),
     "targets": (("Item Group", "Đồ uống", 0), ("Item", "TP-002", 1))},
    {"title": "Topping", "selection_type": "Chọn nhiều", "required": 0, "sort_order": 30, "legacy_field": "none",
     "values": (("Trân châu", 0, 10000), ("Thạch", 0, 5000), ("Kem cheese", 0, 15000)),
     "targets": (("Item Group", "Trà", 0), ("Item Group", "Trà sữa", 0))},  # Q3: cà phê chỉ có đường + đá
)  # values: (label, is_default, extra_price); targets: (target_type, item_group | item, exclude)

# s22: khuyến mãi = Pricing Rule chuẩn ERPNext theo MÓN (mypos tính theo tổng qty mỗi mã, options.md §7), nhận diện theo title.
# Q4-a: luật giảm % TOÀN HÓA ĐƠN chưa kiểm với mypos -> tồn đọng, không nạp.
PRICING_RULES = (
    {"title": "Latte từ 2 ly giảm 10%", "item_code": "TP-006", "rate_or_discount": "Discount Percentage",
     "discount_percentage": 10, "discount_amount": 0, "min_qty": 2},
    {"title": "Croissant giảm 5.000", "item_code": "TP-001", "rate_or_discount": "Discount Amount",
     "discount_percentage": 0, "discount_amount": 5000, "min_qty": 0},
)

# s28: khuyến mãi TẶNG HÀNG (Pricing Rule "Product", same_item = 1) để test dòng hàng tặng trên /pos (2026-12-04).
# Món thường + món có size (đặt trên template -> mua size nào tặng đúng size đó). Không trùng món của PRICING_RULES.
# s29: khuyến mãi GIẢM TRÊN CẢ HÓA ĐƠN (Pricing Rule apply_on Transaction) — 1 luật / Price List bán của chi nhánh (2026-12-05).
# Mỗi khoảng thời gian chỉ nên bật MỘT luật hóa đơn cho một Price List (ERPNext áp lần lượt, luật sau ghi đè; mypos options.md §10).
TRANSACTION_RULE = {"title": "TEST - Hoa don tu 150.000 giam 5%", "min_amt": 150000, "discount_percentage": 5,
                    "apply_discount_on": "Grand Total"}

GIFT_RULES = (
    {"title": "Mua 2 Nước suối tặng 1", "item_code": "TP-002", "min_qty": 2, "free_qty": 1},
    {"title": "Mua 2 Trà sữa trân châu tặng 1 (cùng size)", "item_code": "TP-010", "min_qty": 2, "free_qty": 1},
)

# s24: nhân viên thử mỗi chi nhánh (Q1: @example.com). Role đúng tên trong app mypos; quản lý kèm role ERPNext (roles.md §1).
KITCHEN_ROLE = "POS KITCHEN"
MANAGER_ROLE = "POS MANAGER"
# mypos 0.4.0 (2026-12-04, Van duyệt): quản lý CHỈ còn POS MANAGER; quyền cần thiết nằm trong PERMS của mypos
# (docs/rules/roles.md §1). s24 gỡ các role cũ dưới đây khỏi quản lý thử (chỉ user @example.com của seed).
MANAGER_EXTRA_ROLES = ()
MANAGER_REMOVED_ROLES = ("Sales User", "Sales Manager", "Stock User", "Auditor")
STAFF = {
    "A": {"kitchen": "pha-che.nh@example.com", "manager": "quan-ly.nh@example.com"},
    "B": {"kitchen": "pha-che.ll@example.com", "manager": "quan-ly.ll@example.com"},
    "C": {"kitchen": "pha-che.td@example.com", "manager": "quan-ly.td@example.com"},
}
# Mật khẩu dev: CHỈ đọc từ biến môi trường này khi chạy với --reset-staff-passwords (Q6), không bao giờ ghi vào file.
STAFF_PASSWORD_ENV = "SEED_STAFF_PASSWORD"

# s26: User Permission. Warehouse chỉ cho quản lý, giới hạn doctype (Item có bảng kho mặc định -> không áp mọi doctype).
# "Stock Ledger Entry" (2026-12-04, mypos 0.4.0): report Stock Ledger chỉ lọc kho theo User Permission Warehouse áp cho Stock Ledger Entry
# (erpnext stock_ledger.py, get_allowed_docs_for_doctype) -> quản lý chỉ thấy kho chi nhánh mình.
MANAGER_WAREHOUSE_DOCTYPES = ("Stock Entry", "Stock Reconciliation", "Bin", "Stock Ledger Entry",
                              # mypos 0.5.0 mua hàng (docs/rules/roles.md §10): kho đầu phiếu + dòng hàng của chứng từ mua
                              "Purchase Order", "Purchase Receipt", "Purchase Invoice")
# mypos 0.4.0: General Ledger / Gross Profit lọc theo chi nhánh qua User Permission (build_match_conditions):
# Account (6 tài khoản chi nhánh) -> chỉ GL Entry; Cost Center chi nhánh -> GL Entry + Sales Invoice.
MANAGER_ACCOUNT_DOCTYPES = ("GL Entry",)
MANAGER_COST_CENTER_DOCTYPES = ("GL Entry", "Sales Invoice",
                                # mypos 0.5.0: chứng từ mua / thanh toán / kho (hook đầu phiếu bắt buộc Cost Center)
                                "Purchase Order", "Purchase Receipt", "Purchase Invoice", "Payment Entry", "Stock Entry")
# mypos 0.5.0: Payment Entry trả NCC — Account = 6 TK chi nhánh + TK phải trả mặc định của Company (dùng chung, đọc lúc chạy).
# KHÔNG áp Account cho PO / PR / PI (credit_to = Creditors, expense_account có TK dùng chung -> chặn nhầm).
MANAGER_PAYMENT_ACCOUNT_DOCTYPES = ("Payment Entry",)
# mypos 0.5.0: Mode of Payment (Cash + QR Bank Transfer của chi nhánh) -> Payment Entry / Purchase Invoice (Is Paid) / Purchase Order (lịch thanh toán).
MANAGER_MODE_OF_PAYMENT_DOCTYPES = ("Payment Entry", "Purchase Invoice", "Purchase Order")

# s27: TỒN TEST (Q5) — Stock Reconciliation riêng, ghi chú TEST_STOCK_MARKER để dễ tìm / Cancel khi gỡ.
# (khóa chi nhánh, mã, số lượng mới). Kết quả dự kiến: Thủ Đức TP-007 S/M/L = 0 (hết Đào ngâm) + nước suối = 0;
# Lê Lợi sữa tươi 250 ml -> Latte L = 0, size khác còn ít; Nguyễn Huệ Croissant tồn sổ 12.
TEST_STOCK_MARKER = "SEED TEST STOCK mypos 0.3.0"
TEST_STOCK = (
    ("C", "NL-009", 0),
    ("C", "TP-002", 0),
    ("B", "NL-002", 250),  # Latte L cần 280 ml -> 0; Latte S/M (160/220) = 1; Bạc xỉu, trà sữa còn 1-3
    ("A", "TP-001", 12),  # 2026-11-29: Van bán hết 2 -> nâng tồn sổ 12 (khả dụng ~10 khi còn 2 đơn chưa gộp)
)

# ---------------- Giai đoạn 4 (--stage 4): dữ liệu kiểm thử toàn luồng (UAT, 2026-12-11) ----------------
# s30: chương trình khách thành viên (Loyalty Program, Single Tier). ERPNext: điểm tích = tiền / collection_factor;
# 1 điểm đổi được conversion_factor đồng. Chỉ gán cho khách nhóm LOYALTY["customer_group"] (khách lẻ / doanh nghiệp không tích điểm).
LOYALTY = {
    "name": "Khách thành viên",
    "tier": "Thành viên",
    "collection_factor": 10000,   # 10.000 đ = 1 điểm
    "conversion_factor": 1000,    # 1 điểm = 1.000 đ khi đổi
    "expiry_days": 365,
    "expense_account_base": "Marketing Expenses",  # "<tên> - <abbr>": tài khoản chi phí khi đổi điểm (mypos options.md §10b)
    "customer_group": "Khách thành viên",
}
# SĐT khách mẫu (tìm khách theo SĐT ở /pos). Chỉ ghi khi Customer.mobile_number đang trống; SĐT đã thuộc khách khác -> lỗi.
CUSTOMER_MOBILES = {
    "Nguyễn Minh Anh": "0901000001", "Trần Hoàng Nam": "0901000002", "Lê Ngọc Mai": "0901000003",
    "Phạm Đức Huy": "0901000004", "Võ Thanh Thảo": "0901000005", "Đặng Quốc Bảo": "0901000006",
    "Bùi Khánh Linh": "0901000007", "Hồ Minh Tuấn": "0901000008", "Nguyễn Thảo Vy": "0901000009",
    "Trần Gia Hân": "0901000010", "Lê Thành Đạt": "0901000011", "Phan Nhật Minh": "0901000012",
    "Công ty TNHH An Phúc": "0281000001", "Công ty TNHH Minh Thành": "0281000002",
}
# Điểm đầu kỳ để thử đổi điểm ngay (Loyalty Point Entry không gắn hóa đơn, đánh dấu bằng purchase_amount = 0 + Comment).
OPENING_POINTS = {"Nguyễn Minh Anh": 100, "Trần Hoàng Nam": 50}
OPENING_POINTS_MARKER = "SEED UAT điểm đầu kỳ"
# s31: mã QR đặt món (MYPOS Order QR) — chi nhánh khóa A (đã bật SePay trên site dev) + B (chưa bật SePay: thử thông báo lỗi).
ORDER_QR_BRANCH_KEYS = ("A", "B")
