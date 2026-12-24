import { useCallback, useEffect, useRef, useState } from "react";
import { downloadPaymentQr, errorText, OrderApiError, orderApi } from "../api";
import { clock, money, orderTypeLabel } from "../format";
import { usePolling } from "../poll";
import type { CustomerOrder, PaymentQr } from "../types";
import { IconCheck, IconChevronLeft, IconCopy } from "./icons";

const POLL_MS = 3000;
/** Giữ màn "Thanh toán thành công" bao lâu trước khi tự mở "Đơn của tôi" (khách có thể bấm đi ngay). */
const PAID_HOLD_MS = 2200;

/**
 * Màn chuyển khoản: hiện VietQR + số tiền + nội dung, đếm ngược hạn thanh toán (giây do server
 * tính), tự kiểm tra trạng thái đơn mỗi 3 giây. Webhook SePay xác nhận -> đơn chuyển "Chưa làm".
 */
export default function PaymentView({
	token,
	invoiceName,
	onPaid,
	onBack,
	onSessionExpired,
}: {
	token: string;
	invoiceName: string;
	onPaid: (o: CustomerOrder) => void;
	onBack: () => void;
	onSessionExpired: () => void;
}) {
	const [qr, setQr] = useState<PaymentQr | null>(null);
	const [order, setOrder] = useState<CustomerOrder | null>(null);
	const [left, setLeft] = useState<number | null>(null);
	const [error, setError] = useState("");
	// Khóa của ô vừa chép ("account" | "amount" | "content"), hiện "Đã chép" 2 giây.
	const [copied, setCopied] = useState("");
	const [saveMsg, setSaveMsg] = useState("");
	// Ảnh QR tải SẴN qua server (download_payment_qr) ngay khi QR hiện ra, để lúc bấm "Lưu ảnh QR" gọi navigator.share ĐỒNG BỘ trong cú chạm
	// (iOS từ chối share sau một bước await mạng: NotAllowedError, 2026-12-19). Tải lại khi mã thanh toán đổi.
	const [qrFile, setQrFile] = useState<File | null>(null);
	const [qrFileState, setQrFileState] = useState<"idle" | "loading" | "ready" | "error">("idle");
	const [qrFileUrl, setQrFileUrl] = useState("");
	// Dự phòng cuối: hiện ảnh to + hướng dẫn nhấn giữ.
	const [bigQr, setBigQr] = useState(false);
	const [qrLoaded, setQrLoaded] = useState(false);
	// Đơn vừa xác nhận thanh toán: hiện màn thành công ngắn rồi mới gọi onPaid (luồng sau đó không đổi).
	const [paidOrder, setPaidOrder] = useState<CustomerOrder | null>(null);
	const total = useRef(0);
	const deadline = useRef(0);
	const paidRef = useRef(false);

	const fail = useCallback(
		(err: unknown) => {
			if (err instanceof OrderApiError && err.sessionExpired) onSessionExpired();
			else setError(errorText(err));
		},
		[onSessionExpired]
	);

	// Sinh (hoặc lấy lại — idempotent) mã QR. Unmount (về menu) -> abort.
	useEffect(() => {
		const ctrl = new AbortController();
		(async () => {
			try {
				const [q, o] = await Promise.all([
					orderApi.createPaymentQr(token, invoiceName),
					orderApi.getOrder(token, invoiceName, ctrl.signal),
				]);
				if (ctrl.signal.aborted) return;
				setQr(q);
				setOrder(o);
				deadline.current = Date.now() + q.expires_in * 1000;
				total.current = q.expires_in;
				setLeft(q.expires_in);
			} catch (err) {
				if (!ctrl.signal.aborted) fail(err);
			}
		})();
		return () => ctrl.abort();
	}, [token, invoiceName, fail]);

	const expired = order?.stage === "expired" || order?.stage === "cancelled" || left === 0;
	const paymentCode = qr?.payment_code || "";
	// 2026-12-10: quán đã nhận chuyển khoản nhưng cần nhân viên kiểm tra -> ẩn QR, dừng chờ, không coi là "đã thanh toán".
	const checking = order?.stage === "checking";
	const waiting = !!qr && !expired && !checking && !paidRef.current;

	// Tải sẵn ảnh QR khi có mã thanh toán và đơn đang chờ chuyển khoản (một lần mỗi mã; rate limit server 10 / 10 phút / phiên).
	const canPreload = !!paymentCode && !expired && !checking;
	const sessionExpiredRef = useRef(onSessionExpired);
	sessionExpiredRef.current = onSessionExpired;
	useEffect(() => {
		if (!canPreload) return;
		let cancelled = false;
		setQrFile(null);
		setQrFileState("loading");
		downloadPaymentQr(token, invoiceName)
			.then((file) => {
				if (cancelled) return;
				setQrFile(file);
				setQrFileState("ready");
			})
			.catch((err) => {
				if (cancelled) return;
				if (err instanceof OrderApiError && err.sessionExpired) sessionExpiredRef.current();
				setQrFileState("error");
			});
		return () => {
			cancelled = true;
		};
	}, [canPreload, paymentCode, token, invoiceName]);

	// Object URL của ảnh đã tải (dùng cho <a download> và ảnh to dự phòng); thu hồi khi đổi / rời màn.
	useEffect(() => {
		if (!qrFile) {
			setQrFileUrl("");
			return;
		}
		const url = URL.createObjectURL(qrFile);
		setQrFileUrl(url);
		return () => URL.revokeObjectURL(url);
	}, [qrFile]);

	// Đếm ngược (mốc = thời điểm nhận + expires_in của server). Dừng khi hết hạn.
	useEffect(() => {
		if (!waiting) return;
		const t = window.setInterval(() => {
			setLeft(Math.max(0, Math.round((deadline.current - Date.now()) / 1000)));
		}, 1000);
		return () => window.clearInterval(t);
	}, [waiting]);

	// Kiểm tra đã thanh toán: 1 chuỗi poll (không chồng request), dừng khi tab ẩn / hết hạn / đã trả,
	// giãn nhịp khi lỗi. Lỗi phiên -> về đăng nhập (throw để usePolling tính backoff cho lỗi khác).
	usePolling(
		async (signal) => {
			try {
				const o = await orderApi.getOrder(token, invoiceName, signal);
				if (signal.aborted) return;
				setOrder(o);
				setError("");
				if (o.stage !== "awaiting_payment" && o.stage !== "expired" && o.stage !== "cancelled" && o.stage !== "checking" && !paidRef.current) {
					paidRef.current = true;
					setPaidOrder(o);
				}
			} catch (err) {
				if (signal.aborted || (err instanceof OrderApiError && err.aborted)) return;
				fail(err);
				throw err;
			}
		},
		waiting,
		POLL_MS,
		{ immediate: false }
	);

	// Màn thành công: tự chuyển sang "Đơn của tôi" sau PAID_HOLD_MS (hoặc khi khách bấm nút).
	const paidSent = useRef(false);
	const finishPaid = useCallback(() => {
		if (!paidOrder || paidSent.current) return;
		paidSent.current = true;
		onPaid(paidOrder);
	}, [paidOrder, onPaid]);
	const finishRef = useRef(finishPaid);
	finishRef.current = finishPaid;
	useEffect(() => {
		if (!paidOrder) return;
		const t = window.setTimeout(() => finishRef.current(), PAID_HOLD_MS);
		return () => window.clearTimeout(t);
	}, [paidOrder]);

	const copy = async (key: string, text: string) => {
		try {
			await navigator.clipboard.writeText(text);
			setCopied(key);
			window.setTimeout(() => setCopied((k) => (k === key ? "" : k)), 2000);
		} catch {
			/* trình duyệt chặn clipboard: khách tự chọn chữ */
		}
	};

	// Lưu ảnh QR — ĐỒNG BỘ trong cú chạm (không await trước share). Thứ tự: bảng chia sẻ iOS / Android (navigator.share files, "Lưu hình ảnh")
	// -> thẻ <a download> (máy tính / Android không share file) -> ảnh to + hướng dẫn nhấn giữ. Người dùng tự đóng bảng chia sẻ (AbortError): im lặng.
	const SAVE_FAIL_MSG = "Không lưu được ảnh, hãy nhấn giữ ảnh QR rồi chọn Lưu ảnh.";
	const showBigQr = (msg = "Nhấn giữ ảnh QR → chọn \"Lưu ảnh\", rồi mở app ngân hàng → Quét QR → chọn ảnh vừa lưu.") => {
		setBigQr(true);
		setSaveMsg(msg);
	};
	const saveQr = () => {
		setSaveMsg("");
		if (!qrFile) {
			if (qrFileState === "loading") {
				setSaveMsg("Đang chuẩn bị ảnh QR, vui lòng bấm lại sau giây lát.");
				return;
			}
			showBigQr(SAVE_FAIL_MSG);
			return;
		}
		const nav = navigator as Navigator & { canShare?: (d: ShareData) => boolean };
		let canShareFiles = false;
		try {
			canShareFiles = !!(nav.share && nav.canShare && nav.canShare({ files: [qrFile] }));
		} catch {
			canShareFiles = false;
		}
		if (canShareFiles) {
			nav
				.share({ files: [qrFile], title: `QR ${invoiceName}` })
				.then(() => setSaveMsg("Mở app ngân hàng → Quét QR → chọn ảnh vừa lưu."))
				.catch((err: unknown) => {
					if ((err as Error)?.name === "AbortError") return; // khách tự đóng bảng chia sẻ
					showBigQr(SAVE_FAIL_MSG);
				});
			return;
		}
		if (qrFileUrl && "download" in HTMLAnchorElement.prototype) {
			try {
				const a = document.createElement("a");
				a.href = qrFileUrl;
				a.download = qrFile.name;
				document.body.appendChild(a);
				a.click();
				a.remove();
				setSaveMsg("Đã tải ảnh QR. Mở app ngân hàng → Quét QR → chọn ảnh vừa tải. Nếu không thấy ảnh, bấm \"Hiện ảnh to\".");
				return;
			} catch {
				/* rơi xuống dự phòng cuối */
			}
		}
		showBigQr();
	};

	if (paidOrder) {
		return (
			<main className="qo-pay qo-pay--done">
				<div className="qo-success" role="status" aria-live="assertive">
					<span className="qo-success__mark" aria-hidden="true">
						<IconCheck size={40} strokeWidth={2.5} />
					</span>
					<h1 className="qo-success__title">Thanh toán thành công</h1>
					<p className="qo-success__sub">
						Đơn {paidOrder.invoice_name} · {paidOrder.customer_name}. Quán đang chuẩn bị món.
					</p>
					<button type="button" className="qo-btn qo-btn--primary qo-btn--lg" onClick={finishPaid}>
						Xem đơn của tôi
					</button>
				</div>
			</main>
		);
	}

	const ratio = left !== null && total.current > 0 ? left / total.current : 1;

	return (
		<main className="qo-pay">
			<button type="button" className="qo-back" onClick={onBack}>
				<IconChevronLeft size={20} />
				Về menu
			</button>
			<h1 className="qo-pay__title">Chuyển khoản để hoàn tất</h1>
			{order ? (
				<p className="qo-pay__sub">
					Đơn {order.invoice_name} · {orderTypeLabel(order.order_type)} · {order.customer_name}
				</p>
			) : null}

			{error ? (
				<div className="qo-alert qo-alert--error" role="alert">
					{error}
				</div>
			) : null}

			{checking ? (
				<div className="qo-pay__expired" role="alert">
					<strong>Đang kiểm tra thanh toán</strong>
					<span>{order?.stage_message || "Quán đã nhận chuyển khoản nhưng cần kiểm tra lại. Vui lòng không chuyển thêm và gọi nhân viên tại quầy."}</span>
				</div>
			) : expired ? (
				<div className="qo-pay__expired" role="status">
					<strong>Đơn đã hủy hoặc hết hạn thanh toán.</strong>
					<span>Nếu bạn đã chuyển khoản, vui lòng báo nhân viên tại quầy kèm mã đơn. Nếu chưa, hãy đặt lại.</span>
					<button type="button" className="qo-btn qo-btn--primary" onClick={onBack}>
						Đặt lại
					</button>
				</div>
			) : qr ? (
				<div className="qo-pay__card">
					<div className="qo-pay__amount-label">Số tiền</div>
					<div className="qo-pay__amount">{money(qr.amount, order?.currency || "VND")}</div>
					{qr.qr_url ? (
						<div className="qo-pay__qrbox">
							{!qrLoaded ? <span className="qo-skel qo-pay__qrskel" aria-hidden="true" /> : null}
							<img
								className={`qo-pay__qr${qrLoaded ? " is-on" : ""}`}
								src={qr.qr_url}
								alt="Mã QR chuyển khoản"
								referrerPolicy="no-referrer"
								onLoad={() => setQrLoaded(true)}
								onError={() => setQrLoaded(true)}
							/>
						</div>
					) : null}
					<button type="button" className="qo-btn qo-btn--primary qo-pay__save" onClick={saveQr}>
						{qrFileState === "loading" ? "Đang chuẩn bị ảnh QR…" : "Lưu ảnh QR"}
					</button>
					{saveMsg ? (
						<p className="qo-fine qo-pay__save-msg" role="status">
							{saveMsg}
						</p>
					) : null}
					<p className="qo-fine">
						Nếu máy không lưu được: nhấn giữ ảnh QR → "Lưu ảnh".{" "}
						<button type="button" className="qo-linkbtn" onClick={() => showBigQr()}>
							Hiện ảnh to
						</button>
					</p>
					{bigQr ? (
						<div className="qo-pay__big" role="dialog" aria-modal="true" aria-label="Ảnh mã QR" onClick={() => setBigQr(false)}>
							<div className="qo-pay__big-card" onClick={(e) => e.stopPropagation()}>
								<img src={qrFileUrl || qr.qr_url} alt="Mã QR chuyển khoản" referrerPolicy="no-referrer" />
								<p>Nhấn giữ ảnh → chọn "Lưu ảnh" (hoặc "Thêm vào Ảnh").</p>
								<button type="button" className="qo-btn qo-btn--ghost" onClick={() => setBigQr(false)}>
									Đóng
								</button>
							</div>
						</div>
					) : null}
					<div className="qo-pay__code">
						<span className="qo-pay__code-label">Nội dung chuyển khoản</span>
						<code className="qo-pay__code-value">{qr.payment_code}</code>
						<button
							type="button"
							className={`qo-btn qo-btn--ghost qo-btn--sm qo-pay__copy${copied === "content" ? " is-done" : ""}`}
							onClick={() => copy("content", qr.payment_code)}
							aria-label="Chép nội dung chuyển khoản"
						>
							{copied === "content" ? <IconCheck size={16} /> : <IconCopy size={16} />}
							{copied === "content" ? "Đã chép" : "Chép"}
						</button>
					</div>
					<p className="qo-fine">
						Quét bằng app ngân hàng. Giữ nguyên số tiền và nội dung để đơn được xác nhận tự động.
						{qr.pay_window_minutes ? ` Mã QR hết hạn sau khoảng ${qr.pay_window_minutes} phút kể từ lúc đặt đơn.` : ""}
					</p>
					<div className="qo-pay__wait" aria-live="polite">
						<span className="qo-pulse" aria-hidden="true" />
						<span>Đang chờ thanh toán…</span>
						<strong className="qo-pay__clock">còn {left !== null ? clock(left) : "--:--"}</strong>
					</div>
					<div className="qo-pay__bar" aria-hidden="true">
						<span style={{ transform: `scaleX(${ratio})` }} />
					</div>
				</div>
			) : !error ? (
				<div className="qo-pay__card" aria-busy="true" aria-label="Đang tạo mã QR…">
					<span className="qo-skel qo-skel--line qo-skel--short" />
					<span className="qo-skel qo-skel--amount" />
					<span className="qo-skel qo-pay__qrskel qo-pay__qrskel--static" />
					<span className="qo-skel qo-skel--input" />
				</div>
			) : null}
		</main>
	);
}
