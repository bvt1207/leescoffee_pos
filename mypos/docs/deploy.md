# Triển khai — MYPOS

> Tạo 2026-11-25. Số liệu template đã đọc từ bench CLI đang cài trên máy DEV (pipx `frappe-bench`, `bench/config/templates`)
> và Frappe v16.30. Phần không đọc được ghi [Unverified] / [Inference].

## 1. Triển khai thật: socket.io, nginx, gunicorn

### 1.1 Tiến trình (supervisor / systemd)

`sudo bench setup production <user>` sinh cấu hình supervisor (hoặc systemd) + nginx. Các tiến trình cần chạy:

| Tiến trình | Lệnh | Vai trò cho MYPOS |
|---|---|---|
| web | `gunicorn -b 127.0.0.1:<webserver_port> -w <gunicorn_workers> --max-requests … -t <http_timeout> --preload frappe.app:application` | mọi API `/api/method/...` |
| socketio | `node apps/frappe/socketio.js` (cổng `socketio_port`, mặc định 9000) | realtime (màn khách; giai đoạn 3 cho Pha chế / Orders) |
| worker(s) | `bench worker` | job nền (webhook không dùng; email, export…) |
| schedule | `bench schedule` | job `order_cancel.auto_cancel_stale_drafts` mỗi 5 phút |
| redis_cache, redis_queue | `redis-server config/redis_*.conf` | cache + **phiên bản thay đổi** (`mypos_chg:*`) + pub/sub realtime |

- `gunicorn_workers` mặc định = `số CPU × 2 + 1` (bench `get_gunicorn_workers`). Worker đồng bộ (sync): một request một lúc.
  DEV đang có `gunicorn_workers: 33` trong `common_site_config.json` nhưng DEV chạy `bench serve` (werkzeug) nên không dùng giá trị này.
- [Inference] Mỗi request API nặng ~20–40 ms CPU (đo thật bằng `mypos/selfcheck/poll_load_check.py` mục 8). Máy 4 vCPU ~100–200 request/giây.
  Trước khi giảm tải: ~1,6 request/giây/cửa hàng (ngưỡng ~40–60 cửa hàng / máy 4 vCPU). Sau giai đoạn 1 + 2 phần lớn request poll chỉ đọc Redis.

### 1.2 nginx

Template của bench (đã đọc) có sẵn:

```nginx
location /socket.io {
	proxy_http_version 1.1;
	proxy_set_header Upgrade $http_upgrade;
	proxy_set_header Connection "upgrade";
	proxy_set_header X-Frappe-Site-Name {{ site_name }};
	proxy_set_header Origin $scheme://$http_host;
	proxy_set_header Host $host;
	proxy_pass http://{{ bench_name }}-socketio-server;
}
```

- Có `gzip on` cho `application/json`, `application/javascript`, `text/css`… → phản hồi API được nén (DEV `bench serve` không nén).
- Production KHÔNG có `DEV_SERVER` → `www/pos.py` gửi `realtime.devServer = 0` → client socket.io nối **cùng origin** (`https://<domain>/socket.io`),
  không cần mở cổng 9000 ra ngoài.
- HTTPS: `sudo bench setup lets-encrypt <site>` (hoặc chứng chỉ riêng) → socket chạy WSS qua cùng `location /socket.io`.
- Socket xác thực: hostname `Origin` phải trùng `Host` (`realtime/middlewares/authenticate.js`) và cần cookie `sid` → đặt site theo domain thật
  (`bench setup add-domain` / tên site = domain), không truy cập bằng IP khác domain.

### 1.3 Redis

- `redis_socketio` (v16: thường trỏ cùng `redis_cache`) phải là Redis mà tiến trình web publish vào — `bench setup redis` sinh đúng.
- Khóa `mypos_chg:*` không TTL; mất (restart Redis không persist) → client tự tải lại (`docs/rules/realtime.md` §1).
- [Unverified] Chính sách `maxmemory` của `redis_cache.conf` trên máy thật: nếu đặt LRU và bộ nhớ đầy, khóa có thể bị đẩy ra — vẫn an toàn
  (khởi tạo lại số ngẫu nhiên) nhưng gây một lượt tải lại.

### 1.4 Kiểm sau khi triển khai

1. `sudo supervisorctl status` → web, socketio, worker, schedule, redis đều RUNNING.
2. `curl -s "https://<domain>/socket.io/?EIO=4&transport=polling"` → bắt đầu `0{"sid":`.
3. Mở `/pos/customer` → DevTools Network → WS: `101 Switching Protocols`, không có request socket.io màu đỏ.
4. `bench --site <site> console`: `check_poll_load(...)` PASS; ghi số ms / SQL mục 8 để so với DEV.
5. Tắt tạm socketio (`supervisorctl stop <bench>-node-socketio`) → Pha chế vẫn nhận đơn mới trong ≤ 5 giây (poll phiên bản 4 giây) → bật lại.

## 2. DEV (WSL2, `bench start`)

- socket.io nghe `::9001`; Windows chỉ tới được qua `localhost:9001` / `[::1]:9001`, **không** qua `127.0.0.1:9001` → mở site bằng
  `http://localhost:8001` (chi tiết `docs/rules/realtime.md` §6).

## 3. Link trong mã QR đặt món (`/order/<token>`) — địa chỉ TỰ ĐỘNG (2026-12-19)

- Dựng ở MỘT nơi: `doctype/mypos_order_qr/mypos_order_qr.py` (`build_order_url`, `order_url_info`). **Không dùng `frappe.utils.get_url`**: ở
  developer_mode Frappe nối `webserver_port` của bench vào địa chỉ (`frappe/utils/data.py` `get_url`, đã đọc mã v16.61) → link qua ngrok thành
  `https://<ngrok>:8002/...`, điện thoại không vào được (`ERR_CONNECTION_TIMED_OUT`).
- Địa chỉ lấy từ **request của người dùng đã đăng nhập đang mở form mã QR**: giao thức = `X-Forwarded-Proto` (http / https) nếu có, không thì scheme
  của request; tên miền = `Host` của request, **kèm cổng chỉ khi chính trình duyệt đã dùng cổng đó**. Không tự nối cổng của bench. Host có ký tự lạ
  → không sinh địa chỉ. Guest / chạy nền (không request) → không sinh địa chỉ.
- Mỗi lần mở form / bấm "In mã QR" / "Sao chép URL" đều tính lại; form hiện đúng địa chỉ được mã hóa vào QR, "Sao chép URL" chép địa chỉ này.
  Field `order_url` (giữ để tương thích) **ẩn trên form** (giá trị đã lưu có thể là địa chỉ cũ), chỉ cập nhật khi lưu bản ghi có request — không dùng để in.
- **Ghi đè tùy chọn:** `bench --site <site> set-config mypos_public_url "https://<tên miền>"` → mọi mã QR dùng địa chỉ này (bỏ "/" cuối), kể cả khi
  mở Desk bằng localhost. Không bắt buộc. Dùng khi Desk của quản lý chỉ mở được bằng địa chỉ nội bộ nhưng khách vào bằng tên miền khác.
- Kiểm địa chỉ trước khi in (form hiện cảnh báo):

| Mở Desk bằng | Địa chỉ trong QR | In |
|---|---|---|
| `http://localhost:8002`, `127.0.0.1`, `[::1]` | giữ nguyên (có cổng) | Vẫn hiện ảnh QR để xem thử; **khóa nút "In mã QR"** + cảnh báo đỏ "Mã QR này chỉ dùng được trên máy này; hãy mở Desk bằng tên miền công khai rồi in lại." |
| IP mạng riêng (`192.168.x.x`, `10.x.x.x`, `172.16-31.x.x`), vd. `http://192.168.1.20:8002` | giữ cổng trình duyệt dùng | Được, cảnh báo "chỉ dùng được khi cùng mạng wifi" |
| ngrok, vd. `https://<tên-miền-tĩnh>.ngrok-free.dev` | `https://<ngrok>/order/<token>` (không cổng) | Được |
| Tên miền cloud, vd. `https://pos.<tên miền>` | `https://pos.<tên miền>/order/<token>` | Được |

- DEV dùng ngrok miễn phí có tên miền ổn định: chạy ngrok tới cổng web bench (`ngrok http --url=<tên miền ngrok> 8002`), **mở Desk bằng tên miền
  ngrok** rồi in mã. [Unverified] ngrok giữ nguyên Host header (mặc định); nếu chạy với `--host-header=rewrite` thì Host thành localhost → form chặn in.
- **Đẩy lên cloud / đổi tên miền:** mã đã in mang địa chỉ cũ (token không đổi). Mở Desk bằng tên miền thật → mở từng `MYPOS Order QR` → **In mã QR
  lại** và dán lại tại quán. Muốn thu hồi mã: bỏ chọn `enabled`, tạo mã mới.
- Trang `/order` dùng đường dẫn tương đối cho JS / CSS / API (`www/mypos_order.html`) → chạy được dưới mọi địa chỉ.

## 4. Treo TV màn theo dõi đơn (`/pos/status`, 2026-11-27)

Màn chỉ đọc cho khách nhìn: "Đang chuẩn bị" / "Sẵn sàng nhận món" (`docs/rules/order_status.md`).

**Tài khoản**
- Tạo User riêng cho TV (vd. "TV quầy <chi nhánh>"), role **chỉ** `POS KITCHEN`, thêm vào **Applicable for Users** của POS Profile chi nhánh
  (`default = 1`). Không gán role khác.
- Mật khẩu mạnh; chỉ đăng nhập trên trình duyệt của TV; không dùng chung cho người pha chế / thu ngân.
- Lưu ý: về kỹ thuật tài khoản POS KITCHEN vẫn gọi được API chuyển trạng thái "Chưa làm → Đã làm" (màn TV không có nút nào, nhưng ai có
  mật khẩu vẫn mở được `/pos/kitchen`). Đây **chưa phải tài khoản chỉ đọc tuyệt đối**; role POS DISPLAY chỉ xem là việc tồn đọng.

**Trình duyệt (Chrome / Edge trên mini PC / TV box)**
1. Đăng nhập Desk bằng tài khoản TV một lần (cookie phiên được nhớ), mở `https://<tên miền>/pos/status`.
   DEV: `http://localhost:8001/pos/status` (không dùng `127.0.0.1`, `realtime.md` §6).
2. Toàn màn hình: nhấn **F11** (thoát: F11). Con trỏ tự ẩn sau 3 giây không di chuột.
3. Hoặc chế độ kiosk (tự toàn màn hình, không thanh địa chỉ; thoát bằng Alt+F4):
   `chrome.exe --kiosk --noerrdialogs --disable-session-crashed-bubble https://<tên miền>/pos/status`
4. Tự mở lại khi khởi động máy:
   - Windows: tạo shortcut với lệnh ở bước 3, đặt vào `shell:startup` (Win+R → `shell:startup`).
   - Linux (mini PC): file `~/.config/autostart/pos-status.desktop` với `Exec=chromium --kiosk https://<tên miền>/pos/status`.
   - Tắt chế độ ngủ / tắt màn hình của hệ điều hành; tắt cập nhật tự khởi động lại giờ mở cửa.
5. Phiên đăng nhập Frappe hết hạn (mặc định theo "Session Expiry" của System Settings) → màn hiện lỗi đăng nhập: đăng nhập lại.
   [Unverified] Nếu hay hết hạn, tăng Session Expiry cho site hoặc đăng nhập lại mỗi sáng.

**Kiểm**
- Chấm góc phải: xanh = cập nhật trực tiếp (socket), vàng = cập nhật định kỳ 4 giây (không có socket) hoặc lỗi tạm, đỏ = mất kết nối ≥ 30 giây
  (danh sách vẫn giữ bản cuối). Đổi trạng thái ở màn Pha chế → TV đổi trong ≤ 1 giây khi có socket, ≤ 5 giây khi không.

## 5. Sidebar MYPOS và workspace theo role (kiểm sau cài / sau migrate)

### 5.1 Kiểm

```bash
bench --site <site> execute mypos.selfcheck.sidebar_check.check_sidebar
bench --site <site> execute mypos.selfcheck.apps_screen_check.check_apps_screen
bench --site <site> execute mypos.selfcheck.apps_screen_roles_check.check_apps_screen_roles
bench --site <site> execute mypos.selfcheck.dock_check.check_dock
bench --site <site> execute mypos.selfcheck.workspace_shortcut_check.check_workspace_shortcuts
```

Kiểm tay (mỗi tài khoản: cửa sổ ẩn danh, đăng nhập lại; user test KHÔNG có role `Workspace Manager`):

Từ 0.3.1 mỗi tài khoản có role POS thấy thêm rail trái (Dock) với MỘT nút "MYPOS" (bấm → cùng điểm đến với ô trên màn Apps).

| Tài khoản | Màn Apps: ô MYPOS → điểm đến | Sidebar MYPOS | PASS / FAIL |
|---|---|---|---|
| Administrator | Ô MYPOS → `/desk/mypos-admin` | 4 mục: Admin, Manager, Cashier, Kitchen; không có mục DocType lẻ | |
| POS MANAGER | `/desk/mypos-manager` | chỉ Manager | |
| POS CASHIER | `/desk/mypos-cashier` | chỉ Cashier | |
| POS KITCHEN | `/desk/mypos-kitchen` | chỉ Kitchen | |
| Không role POS | không có ô MYPOS, không có rail MYPOS | không thấy sidebar MYPOS | |

Mục thừa cần để ý: MYPOS Option Group, MYPOS Order QR, MYPOS Menu (hoặc DocType bất kỳ) xuất hiện trực tiếp trong sidebar MYPOS.

### 5.2 Dự phòng: 16.61 vẫn sinh mục thừa hoặc không nạp Sidebar từ file

Cho Frappe tự xuất file chuẩn rồi lấy file đó làm bản chuẩn của repo:

1. `bench --site <site> set-config developer_mode 1` → `bench --site <site> clear-cache` → khởi động lại bench.
2. Desk → Sidebar (`/desk/sidebar`): nếu đã có "MYPOS" thì mở, không thì New: Title `MYPOS`, Module `MYPOS`, Header Icon `milestone`,
   Standard bật, 4 dòng Link → Workspace: Cashier / MYPOS Cashier / receipt, Kitchen / MYPOS Kitchen / computer,
   Manager / MYPOS Manager / chart, Admin / MYPOS Admin / settings. Save.
   Xóa (hoặc ghi lại tên) mọi Sidebar khác có Module = MYPOS.
3. Frappe ghi file vào `apps/mypos/mypos/mypos/sidebar/mypos/mypos.json` (developer_mode + standard). Kiểm: `git -C apps/mypos diff`.
4. Copy file đó về repo phát triển (`<repo>/mypos/mypos/mypos/sidebar/mypos/mypos.json` nếu app nằm trong thư mục con `mypos/`), commit; ghi lại khác biệt so với bản cũ.
5. Tắt lại: `bench --site <site> set-config developer_mode 0`, clear-cache, khởi động lại; chạy lại §5.1.

## 6. Phát hành lên GitHub (`bench get-app` cần app ở GỐC repo)

Repo phát hành công khai: **`https://github.com/bvt1207/mypos`**, nhánh `main` và `version-16` (cùng commit). Repo phát triển (private) có
app ở thư mục con `mypos/`; nhánh phát hành được tách bằng `git subtree split`:

```bash
cd <repo phát triển>
git subtree split --prefix=mypos -b mypos-release     # nhánh local, gốc = nội dung thư mục mypos/
git push <remote repo mypos> mypos-release:main
git push <remote repo mypos> mypos-release:version-16
```

- Kiểm trước khi push (clone tạm: `pyproject.toml` ở gốc, số file, không tên cũ / đường dẫn cá nhân / khóa, email tác giả), tạo repo,
  chuyển Public, tag, cài thử, xử lý khi lỡ lộ thông tin: hướng dẫn từng bước nằm ở repo phát triển (`tools/github_release_steps.md`).
- Không sửa trực tiếp trên repo phát hành: mọi thay đổi đi qua repo phát triển rồi split lại (sửa trực tiếp làm nhánh split lệch).
- Cài: `bench get-app https://github.com/bvt1207/mypos.git --branch version-16` rồi theo [install.md](install.md) §2.
- Cập nhật bench đã cài từ GitHub: `bench update --app mypos` (hoặc `git pull` trong `apps/mypos`), `npm run build` trong `apps/mypos/pos`,
  `bench build --app mypos`, `bench --site <site> migrate`, khởi động lại bench.

## 7. Demo từ máy local qua Cloudflare Tunnel (2026-12-23)

- Named tunnel: `cloudflared` (WSL) → `http://localhost:8002`. Khóa tunnel (`cert.pem`, `<id>.json`) nằm ở `~/.cloudflared`, **không** đưa vào repo.
- `~/.cloudflared/config.yml`: `ingress` một dòng `hostname: <tên miền>` → `service: http://localhost:8002`, dòng cuối `service: http_status:404`.
  Không đặt `httpHostHeader` (địa chỉ mã QR lấy theo Host, §3).
- Giới hạn `/order` theo IP: site demo đặt `mypos_login_ip_limit` 100, `mypos_order_ip_limit` 100, `mypos_new_customer_ip_limit` 50
  (`bench --site <site> set-config -p <khóa> <số>`; mặc định và ý nghĩa: `docs/rules/order-qr.md` §3).
- Realtime không đi qua tunnel → màn hình tự hỏi lại mỗi 3–4 giây; `/pos/status` hiện chấm vàng.
- `/pos` khi chưa đăng nhập trả 403 (đúng thiết kế).
- **Không mở tunnel vào `bench start` thường**: nó bật `DEV_SERVER` (API trả traceback cho cả khách) và debugger Werkzeug. Khi demo chạy
  `bench start --no-dev --procfile <Procfile demo>`, dòng `web` dùng gunicorn (`127.0.0.1:8002`, WSGI = `frappe.app.application_with_statics()`), và tắt
  System Settings → "Allow Error Traceback". Không sửa mã Frappe. Script (`demo_start.sh`, `demo_stop.sh`, `check_leak.sh`) nằm ngoài repo; chúng cố tình
  gây lỗi dưới quyền khách và không mở tunnel khi còn lộ. Đổi mật khẩu mọi tài khoản trước khi mở tunnel.
- Không chạy selfcheck / `chaos_*` khi tunnel đang mở.
- Webhook SePay: `https://<tên miền>/api/method/mypos.mypos.doctype.sepay.sepay.sepay_webhook` (HMAC-SHA256). Đổi tên miền → in lại mã QR (§3).

## 8. Frappe Cloud — phương án sau này (chưa làm, chưa thử trên FC)

- Cần `package.json` ở GỐC app để FC build frontend: script `build` = `cd pos && npm ci --include=dev --no-audit --no-fund && npm run build`
  (đã thử build trong thư mục tạm trên WSL; chưa thử trên FC).
- App ở gốc repo (§6). Trên máy chủ production bật lại realtime theo §1.2; đặt lại `mypos_new_customer_ip_limit` theo nhu cầu.
