import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import CancelPreparedModal from "../components/CancelPreparedModal";
import OrderTypeChip, { ChannelChip, isQrOrder } from "../components/OrderTypeChip";
import QrModal from "../components/QrModal";
import ReceiptModal from "../components/ReceiptModal";
import ReturnModal from "../components/ReturnModal";
import { api } from "../lib/api";
import { usePosRefresh } from "../lib/changes";
import { addDaysIso, autoCancelInfo, customerLabel, formatOrderTime, orderMatches, shortOrderNo, SITE_TZ, todayIso } from "../lib/format";
import { formatOptions, lineUnitSurcharge } from "../lib/options";
import { usePos } from "../lib/pos-context";
import { formatMoney, useCart } from "../store/cart";
import { useOrderFilter } from "../store/orderFilter";
import { fillCartFrom, type RecreateRequest } from "../store/recreate";
import { useSearch } from "../store/search";
import type { LinkedOrder, OrderDetail, OrderSummary, OrdersSummary, QrInfo } from "../types";

/** "returned" = tab "Đã trả": danh sách CHỨNG TỪ TRẢ (không phải đơn gốc), 0.5.0.
 * "cancelled" = tab "Đã hủy": đơn đã làm bị hủy (2026-12-25), chỉ hiện khi có đơn. */
type Tab = "draft" | "paid" | "returned" | "cancelled";

/** Ca hiện tại: số đơn tối đa mỗi tab (backend kẹp ở ORDERS_MAX_LIMIT = 200). */
const SHIFT_LIMIT = 200;
/** Lịch sử: số đơn mỗi lần tải ("Xem thêm" tải tiếp). */
const HISTORY_PAGE = 100;
/** Chờ người dùng gõ xong ô tìm kiếm trước khi hỏi server (chế độ Lịch sử). */
const SEARCH_DEBOUNCE_MS = 350;
/** Lý do hủy đơn (nháp + đã thanh toán, 2026-12-07) — khớp order_cancel.MANUAL_REASONS ở backend (pos_invoice_hooks/order_cancel.py).
 * "Khác" bắt buộc ghi chú. */
const CANCEL_REASONS = ["Khách đổi ý", "Đặt nhầm", "Khách không lấy", "Nhập sai đơn đã thanh toán", "Khác"] as const;
const REASON_OTHER = "Khác";
/** Thẻ đơn hiện nhãn "Tự hủy sau …" khi còn ít hơn số phút này. */
const AUTO_CANCEL_WARN_MINUTES = 30;

// Món có CTKM: giá gốc (price_list_rate) cao hơn giá bán (rate) do server trả.
const itemPromo = (it: OrderDetail["items"][number]) =>
	(it.discount_percentage ?? 0) > 0 || (it.price_list_rate ?? 0) > it.rate;
const promoTotal = (items: OrderDetail["items"]) =>
	items.reduce(
		(sum, it) => sum + (itemPromo(it) ? ((it.price_list_rate ?? 0) - it.rate) * it.qty : 0),
		0
	);

export default function Orders() {
	const [params, setParams] = useSearchParams();
	const draftParam = params.get("draft");
	// Deep link tab "Đã trả": /pos/orders?ret=<chứng từ trả> (nút "Chi tiết" ở đơn gốc, tải lại trang vẫn mở đúng).
	const retParam = params.get("ret");
	// Mở sẵn một đơn: /pos/orders?order=<mã> (sau khi tạo lại đơn / Thoát giỏ tạo lại).
	const orderParam = params.get("order");
	const search = useSearch((s) => s.search).trim().toLowerCase();
	const { config, menus } = usePos();
	const navigate = useNavigate();
	const tz = config?.time_zone || SITE_TZ;
	const isManager = !!config?.roles?.manager;

	// Bộ lọc nhớ khi chuyển trang (zustand). Lịch sử chỉ dành cho MANAGER (backend cũng chặn).
	const storedMode = useOrderFilter((s) => s.mode);
	const mode = isManager ? storedMode : "shift";
	const preset = useOrderFilter((s) => s.preset);
	const day = useOrderFilter((s) => s.day);
	const setMode = useOrderFilter((s) => s.setMode);
	const setPreset = useOrderFilter((s) => s.setPreset);
	const setDay = useOrderFilter((s) => s.setDay);

	const [tab, setTab] = useState<Tab>(retParam ? "returned" : orderParam ? "paid" : "draft");
	const [drafts, setDrafts] = useState<OrderSummary[]>([]);
	const [paid, setPaid] = useState<OrderSummary[]>([]);
	const [returns, setReturns] = useState<OrderSummary[]>([]);
	const [cancelled, setCancelled] = useState<OrderSummary[]>([]);
	const [shiftInfo, setShiftInfo] = useState<OrdersSummary | null>(null);
	const [history, setHistory] = useState<OrderSummary[]>([]);
	const [historyInfo, setHistoryInfo] = useState<OrdersSummary | null>(null);
	const [historyLoading, setHistoryLoading] = useState(false);
	const [historySearch, setHistorySearch] = useState(search);
	const [selected, setSelected] = useState<string | null>(draftParam || retParam || orderParam || null);
	const [detail, setDetail] = useState<OrderDetail | null>(null);
	const [qr, setQr] = useState<QrInfo | null>(null);
	const [confirmCancel, setConfirmCancel] = useState(false);
	// Hộp lý do dùng chung: hủy nháp (false) hoặc hủy đơn đã thanh toán (true, chỉ quản lý — server kiểm lại).
	const [cancelPaid, setCancelPaid] = useState(false);
	const [notice, setNotice] = useState("");
	const [cancelReason, setCancelReason] = useState("");
	const [cancelNote, setCancelNote] = useState("");
	const [receipt, setReceipt] = useState<{ order: OrderDetail; forced: boolean } | null>(null);
	// Trả đơn (0.5.0): thu ngân + quản lý (server kiểm role, ca, chi nhánh). Đơn gốc ở "Đã thanh toán" (huy hiệu), chứng từ trả ở tab "Đã trả".
	const [returnOpen, setReturnOpen] = useState(false);
	// Hủy đơn "Đã làm" (thu ngân của ca + quản lý) và hỏi thay giỏ khi tạo lại đơn (yêu cầu đang chờ xác nhận).
	const [cancelPrepared, setCancelPrepared] = useState<string | null>(null);
	const [confirmReplace, setConfirmReplace] = useState<RecreateRequest | null>(null);
	const canReturnRole = !!(config?.roles?.manager || config?.roles?.cashier);
	const [busy, setBusy] = useState(false);
	const [loading, setLoading] = useState(true);
	const [error, setError] = useState("");
	// Đơn đang chờ thanh toán QR — khi xuất hiện trong danh sách đã thanh toán thì mở in bắt buộc.
	const awaitingQr = useRef<string | null>(null);
	// Số thứ tự request Lịch sử: bỏ kết quả về muộn của bộ lọc cũ.
	const historySeq = useRef(0);

	const closeReceipt = useCallback(() => setReceipt(null), []);

	// Sau khi thanh toán: về Ca hiện tại, tab Đã thanh toán, chọn đúng đơn, mở hóa đơn bắt buộc in.
	const openPaid = useCallback(
		async (name: string) => {
			if (awaitingQr.current === name) awaitingQr.current = null;
			const d = await api.getOrderDetail(name);
			setQr(null);
			setMode("shift");
			setTab("paid");
			setSelected(name);
			setDetail(d);
			setReceipt({ order: d, forced: true });
		},
		[setMode]
	);

	const loadDetail = useCallback(async (name: string | null) => {
		if (!name) {
			setDetail(null);
			return;
		}
		try {
			setDetail(await api.getOrderDetail(name));
		} catch {
			setDetail(null);
		}
	}, []);

	// Ca hiện tại: 2 danh sách + bộ đếm/thông tin ca trong MỘT request (get_orders_shift, 2026-11-25; trước: 3 request mỗi 10 giây).
	const loadData = useCallback(async () => {
		try {
			const { drafts: d, paid: p, returns: r, cancelled: c, summary: info } = await api.getOrdersShift(SHIFT_LIMIT);
			setDrafts((d || []).filter((o) => o.docstatus === 0));
			setPaid(p || []);
			setReturns(r || []);
			setCancelled(c || []);
			setShiftInfo(info);
			setError("");

			const waiting = awaitingQr.current;
			if (waiting && (p || []).some((o) => o.name === waiting)) {
				await openPaid(waiting);
			}
		} catch (err) {
			setError(err instanceof Error ? err.message : String(err));
		} finally {
			setLoading(false);
		}
	}, [openPaid]);

	// Tải khi vào Ca hiện tại, khi phiên bản thay đổi của POS Profile đổi (hỏi mỗi 4 giây) + lưới an toàn 60 giây.
	usePosRefresh(loadData, { enabled: mode === "shift" });

	// Khoảng ngày Lịch sử theo múi giờ site.
	const range = useMemo(() => {
		const today = todayIso(tz);
		if (preset === "7d") return { from: addDaysIso(today, -6), to: today };
		if (preset === "day" && day) return { from: day, to: day };
		const yesterday = addDaysIso(today, -1);
		return { from: yesterday, to: yesterday };
	}, [preset, day, tz]);

	useEffect(() => {
		const timer = window.setTimeout(() => setHistorySearch(search), SEARCH_DEBOUNCE_MS);
		return () => window.clearTimeout(timer);
	}, [search]);

	// Lịch sử: tab "Đã thanh toán" (đơn bán) hoặc "Đã trả" (chứng từ trả).
	const historyKind = tab === "returned" || tab === "cancelled" ? tab : "paid";
	// Lịch sử: tải theo bộ lọc (không poll — dữ liệu ngày cũ không đổi). start > 0 = "Xem thêm".
	const loadHistory = useCallback(
		async (start: number) => {
			const seq = ++historySeq.current;
			setHistoryLoading(true);
			const query = {
				scope: "history" as const,
				from_date: range.from,
				to_date: range.to,
				search: historySearch,
			};
			try {
				const [rows, info] = await Promise.all([
					api.getOrders({ ...query, status: historyKind, limit: HISTORY_PAGE, start }),
					start === 0 ? api.getOrdersSummary(query) : Promise.resolve(null),
				]);
				if (seq !== historySeq.current) return;
				setHistory((prev) => {
					if (start === 0) return rows || [];
					const seen = new Set(prev.map((o) => o.name));
					return [...prev, ...(rows || []).filter((o) => !seen.has(o.name))];
				});
				if (info) setHistoryInfo(info);
				setError("");
			} catch (err) {
				if (seq === historySeq.current) setError(err instanceof Error ? err.message : String(err));
			} finally {
				if (seq === historySeq.current) setHistoryLoading(false);
			}
		},
		[range.from, range.to, historySearch, historyKind]
	);

	useEffect(() => {
		if (mode === "history") loadHistory(0);
	}, [mode, loadHistory]);

	// Chi tiết đơn đang chọn: tải khi chọn, khi phiên bản đổi + lưới an toàn (trước: mỗi 10 giây).
	useEffect(() => {
		if (!selected) setDetail(null);
	}, [selected]);
	usePosRefresh(() => loadDetail(selected), { enabled: !!selected, key: selected || "" });

	useEffect(() => {
		if (draftParam) {
			setMode("shift");
			setSelected(draftParam);
			setTab("draft");
		}
	}, [draftParam, setMode]);

	useEffect(() => {
		if (retParam) {
			setTab("returned");
			setSelected(retParam);
		}
	}, [retParam]);

	// Chọn một đơn: chứng từ trả -> giữ ?ret=<mã> trên URL (tải lại vẫn mở đúng), đơn khác -> bỏ ?ret.
	const select = useCallback(
		(name: string, isReturn = false) => {
			setSelected(name);
			const next = new URLSearchParams(params);
			if (isReturn) next.set("ret", name);
			else next.delete("ret");
			next.delete("draft");
			next.delete("order");
			if (next.toString() !== params.toString()) setParams(next, { replace: true });
		},
		[params, setParams]
	);

	// Mở một chứng từ trả ở tab "Đã trả" (sau khi trả xong, hoặc nút "Chi tiết" ở đơn gốc).
	const openReturn = useCallback(
		(name: string) => {
			setTab("returned");
			select(name, true);
		},
		[select]
	);

	// Đơn liên kết (đơn cũ <-> đơn tạo lại): mở đúng tab theo docstatus.
	const openLinked = (order: LinkedOrder) => {
		setTab(order.docstatus === 2 ? "cancelled" : order.docstatus === 0 ? "draft" : "paid");
		select(order.name);
	};

	const shiftRows = tab === "draft" ? drafts : tab === "returned" ? returns : tab === "cancelled" ? cancelled : paid;
	const list = useMemo(
		() => (mode === "history" ? history : shiftRows.filter((o) => orderMatches(o, search))),
		[mode, history, shiftRows, search]
	);

	// Bộ đếm tab: COUNT của server; khi đang tìm thì đếm theo danh sách đã lọc.
	const draftCount = search
		? drafts.filter((o) => orderMatches(o, search)).length
		: shiftInfo?.counts.draft ?? drafts.length;
	const paidCount = search
		? paid.filter((o) => orderMatches(o, search)).length
		: shiftInfo?.counts.paid ?? paid.length;
	const returnedCount = search
		? returns.filter((o) => orderMatches(o, search)).length
		: shiftInfo?.counts.returned ?? returns.length;
	const cancelledCount = search
		? cancelled.filter((o) => orderMatches(o, search)).length
		: shiftInfo?.counts.cancelled ?? cancelled.length;
	const historyTotal = historyInfo?.counts[historyKind] ?? 0;
	const noShift = mode === "shift" && shiftInfo !== null && !shiftInfo.shift;

	const run = async (action: () => Promise<void>) => {
		setBusy(true);
		setError("");
		try {
			await action();
		} catch (err) {
			setError(err instanceof Error ? err.message : String(err));
		} finally {
			setBusy(false);
		}
	};

	const refresh = async (name: string) => {
		await loadData();
		await loadDetail(name);
	};

	const payCash = () =>
		run(async () => {
			if (!detail) return;
			const name = detail.name;
			await api.payCash(name);
			await loadData();
			await openPaid(name);
		});

	// Đóng mã QR (2026-12-15): ẩn modal ngay, server chuyển "Đang chờ" -> "Đã đóng" và tắt QR trên màn khách (/pos/customer).
	// Mở lại = "Thanh toán QR" (cùng mã). Tiền chuyển khoản về sau khi đóng vẫn tự xác nhận nếu đủ (awaitingQr giữ để tự mở hóa đơn).
	const closeQr = () => {
		const name = qr?.invoice_name;
		setQr(null);
		if (!name) return;
		api
			.closeQr(name)
			.then(() => refresh(name))
			.catch((err: Error) => setError(err.message));
	};

	const genQr = () =>
		run(async () => {
			if (!detail) return;
			awaitingQr.current = detail.name;
			setQr(await api.generateQr(detail.name));
			await refresh(detail.name);
		});


	const openCancel = (paid = false) => {
		setCancelReason("");
		setCancelNote("");
		setCancelPaid(paid);
		setConfirmCancel(true);
	};
	const canCancel = !!cancelReason && (cancelReason !== REASON_OTHER || cancelNote.trim().length > 0);

	const cancelOrder = () =>
		run(async () => {
			if (!detail || !canCancel) return;
			setNotice("");
			if (cancelPaid) {
				const res = await api.cancelPaidOrder(detail.name, cancelReason, cancelNote.trim());
				setNotice(res.message);
			} else {
				// Đơn "Cần xử lý" (đã nhận chuyển khoản): hủy sau khi đã hoàn tay — server yêu cầu xác nhận (force) như đơn chờ QR.
				const waiting =
					detail.payment_status === "Đang chờ" || detail.payment_status === "Đã đóng" || !!detail.payment_review?.pending;
				await api.cancelDraftOrder(detail.name, waiting ? 1 : 0, cancelReason, cancelNote.trim());
			}
			if (awaitingQr.current === detail.name) awaitingQr.current = null;
			setConfirmCancel(false);
			setSelected(null);
			setDetail(null);
			await loadData();
		});

	// Trả đơn xong: tự chuyển sang tab "Đã trả", chọn đúng chứng từ vừa tạo, mở phiếu trả BẮT BUỘC in
	// (cùng cơ chế hóa đơn sau khi thanh toán: không đóng được cho tới khi bấm In; sau đó mới có "Bỏ qua in" + xác nhận).
	const onReturned = (returnName: string) =>
		run(async () => {
			setReturnOpen(false);
			openReturn(returnName);
			const d = await api.getOrderDetail(returnName);
			setDetail(d);
			setReceipt({ order: d, forced: true });
			if (mode === "history") await loadHistory(0);
			else await loadData();
		});

	// Sau mỗi lần in (afterprint): phiếu trả -> ghi "Đã in" ở server (lần đầu và in lại), tải lại danh sách + chi tiết.
	const onPrinted = useCallback(
		(order: OrderDetail) => {
			if (!order.is_return) return;
			void api
				.markReturnPrinted(order.name)
				.then(async () => {
					if (mode === "history") await loadHistory(0);
					else await loadData();
					await loadDetail(order.name);
				})
				.catch((err: Error) => setError(err.message));
		},
		[mode, loadHistory, loadData, loadDetail]
	);

	// Quản lý "Hủy không tạo lại" xong: mở đơn ở tab "Đã hủy".
	const onCancelledPrepared = (name: string) =>
		run(async () => {
			setCancelPrepared(null);
			setTab("cancelled");
			select(name);
			if (mode === "history") await loadHistory(0);
			else await loadData();
			await loadDetail(name);
		});

	// "Tiếp tục tạo lại đơn": điền giỏ rồi sang màn Bán món; đơn cũ CHƯA bị hủy. Giỏ đang có món thì hỏi trước khi thay.
	const recreate = async (request: RecreateRequest, replace = false) => {
		if (!replace && useCart.getState().lines.length) {
			setCancelPrepared(null);
			setConfirmReplace(request);
			return;
		}
		const data = await api.getRecreateData(request.from, request.lines);
		await fillCartFrom(data, request, menus);
		navigate("/");
	};

	const isDraft = detail?.docstatus === 0;
	const isCancelled = detail?.docstatus === 2;
	const reviewPending = !!detail?.payment_review?.pending;

	// "Đã đóng": thu ngân đã đóng QR nhưng khách có thể đã quét trước đó -> hủy vẫn phải xác nhận.
	const waitingQr = detail?.payment_status === "Đang chờ" || detail?.payment_status === "Đã đóng";
	// Draft kênh khác QR tự hủy sau pos_draft_auto_cancel_minutes (job backend); QR có hạn riêng.
	const autoCancelMinutes = config?.pos_draft_auto_cancel_minutes ?? 0;
	const autoCancelOf = (o: { docstatus: number; order_channel?: string; creation: string }) =>
		o.docstatus === 0 && !isQrOrder(o.order_channel) ? autoCancelInfo(o.creation, autoCancelMinutes, tz) : null;
	const detailAutoCancel = detail ? autoCancelOf(detail) : null;

		return (
		<div className="pos-orders-page">
			{error ? <div className="pos-alert pos-alert--error">{error}</div> : null}
			{notice ? <div className="pos-alert">{notice}</div> : null}

			<div className="pos-orders-bar">
				{isManager ? (
					<div className="pos-segmented pos-orders-mode" role="group" aria-label="Chế độ xem đơn">
						<button
							type="button"
							className={mode === "shift" ? "is-active" : ""}
							aria-pressed={mode === "shift"}
							onClick={() => setMode("shift")}
						>
							Ca hiện tại
						</button>
						<button
							type="button"
							className={mode === "history" ? "is-active" : ""}
							aria-pressed={mode === "history"}
							onClick={() => setMode("history")}
						>
							Lịch sử
						</button>
					</div>
				) : null}

				{mode === "shift" ? (
					<div className="pos-tabs" role="tablist">
						<button type="button" className={`pos-tab ${tab === "draft" ? "is-active" : ""}`} onClick={() => setTab("draft")}>
							Chờ thanh toán <span className="pos-tab__count">{draftCount}</span>
						</button>
						<button type="button" className={`pos-tab ${tab === "paid" ? "is-active" : ""}`} onClick={() => setTab("paid")}>
							Đã thanh toán <span className="pos-tab__count">{paidCount}</span>
						</button>
						<button
							type="button"
							className={`pos-tab ${tab === "returned" ? "is-active" : ""}`}
							onClick={() => setTab("returned")}
						>
							Đã trả <span className="pos-tab__count">{returnedCount}</span>
						</button>
						{cancelledCount > 0 || tab === "cancelled" ? (
							<button
								type="button"
								className={`pos-tab ${tab === "cancelled" ? "is-active" : ""}`}
								onClick={() => setTab("cancelled")}
							>
								Đã hủy <span className="pos-tab__count">{cancelledCount}</span>
							</button>
						) : null}
					</div>
				) : (
					<div className="pos-orders-filter" role="group" aria-label="Khoảng ngày">
						<div className="pos-tabs" role="tablist" aria-label="Loại chứng từ">
							<button
								type="button"
								className={`pos-tab ${historyKind === "paid" ? "is-active" : ""}`}
								onClick={() => setTab("paid")}
							>
								Đã thanh toán <span className="pos-tab__count">{historyInfo?.counts.paid ?? 0}</span>
							</button>
							<button
								type="button"
								className={`pos-tab ${historyKind === "returned" ? "is-active" : ""}`}
								onClick={() => setTab("returned")}
							>
								Đã trả <span className="pos-tab__count">{historyInfo?.counts.returned ?? 0}</span>
							</button>
							{(historyInfo?.counts.cancelled ?? 0) > 0 || historyKind === "cancelled" ? (
								<button
									type="button"
									className={`pos-tab ${historyKind === "cancelled" ? "is-active" : ""}`}
									onClick={() => setTab("cancelled")}
								>
									Đã hủy <span className="pos-tab__count">{historyInfo?.counts.cancelled ?? 0}</span>
								</button>
							) : null}
						</div>
						<button
							type="button"
							className={`pos-tab ${preset === "yesterday" ? "is-active" : ""}`}
							onClick={() => setPreset("yesterday")}
						>
							Hôm qua
						</button>
						<button
							type="button"
							className={`pos-tab ${preset === "7d" ? "is-active" : ""}`}
							onClick={() => setPreset("7d")}
						>
							7 ngày
						</button>
						<label className={`pos-tab pos-orders-filter__day ${preset === "day" ? "is-active" : ""}`}>
							<span>Chọn ngày</span>
							<input
								type="date"
								className="pos-orders-filter__date"
								value={preset === "day" ? day : ""}
								max={todayIso(tz)}
								onChange={(event) => {
									if (event.target.value) setDay(event.target.value);
								}}
							/>
						</label>
						<span className="pos-orders-filter__count">
							{historyLoading && !historyInfo ? "Đang tải…" : `${historyTotal} đơn`}
						</span>
					</div>
				)}
			</div>

			{mode === "shift" && shiftInfo ? (
				<div className="pos-orders-shift">
					{shiftInfo.shift
						? `Ca mở lúc ${formatOrderTime(shiftInfo.shift.period_start_date, tz)}`
						: "Chưa mở ca bán hàng. Mở ca trên Desk (POS Opening Entry, nhập tiền đầu ca) trước khi tạo đơn."}
				</div>
			) : null}

			{mode === "shift" && isManager && (shiftInfo?.old_drafts ?? 0) > 0 ? (
				<div className="pos-alert pos-alert--warn">
					Còn {shiftInfo?.old_drafts} đơn chờ thanh toán của ca trước (không hiện ở Ca hiện tại). Xử lý trong Desk:
					POS Invoice, lọc Draft.
				</div>
			) : null}

			<div className="pos-orders-layout">
				<section className="pos-orders-list">
					{(mode === "shift" ? loading : historyLoading) && !list.length ? (
						<div className="pos-empty">Đang tải đơn hàng…</div>
					) : list.length ? (
						<div className="pos-order-grid">
							{list.map((o) =>
								o.return_against ? (
									// Thẻ chứng từ trả (tab "Đã trả"): dòng 1 đơn gốc + tiền hoàn (âm), dòng 2 số chứng từ + giờ. Người trả / lý do: xem chi tiết.
									<button
										type="button"
										key={o.name}
										className={`pos-order-card pos-order-card--return ${selected === o.name ? "is-active" : ""}`}
										onClick={() => select(o.name, true)}
									>
										<div className="pos-order-card__top">
											<strong>Trả cho {shortOrderNo(o.return_against)}</strong>
											<span className="pos-order-card__price pos-order-card__price--return">
												{formatMoney(o.amount, o.currency)}
											</span>
										</div>
										<div className="pos-order-card__meta">
											<span className="pos-order-card__no" title={o.name}>
												{shortOrderNo(o.name)}
											</span>
											<span className="pos-order-card__time">{formatOrderTime(o.custom_return_at || o.creation, tz)}</span>
										</div>
									</button>
								) : (
								<button
									type="button"
									key={o.name}
									className={`pos-order-card ${selected === o.name ? "is-active" : ""}`}
									onClick={() => {
										// Chọn đơn Draft tại quầy -> màn khách (/pos/customer) hiện đơn đó. Chỉ gọi khi đổi đơn.
										if (selected !== o.name && o.docstatus === 0 && o.order_channel !== "QR") {
											void api.setCustomerDisplay("order", o.name).catch(() => undefined);
										}
										select(o.name);
									}}
								>
									<div className="pos-order-card__top">
										<strong>{customerLabel(o)}</strong>
										<span className="pos-order-card__price">{formatMoney(o.amount, o.currency)}</span>
									</div>
									<div className="pos-order-card__meta">
										<span className="pos-order-card__no" title={o.name}>
											{shortOrderNo(o.name)}
										</span>
										<OrderTypeChip type={o.order_type} />
										<ChannelChip channel={o.order_channel} />
										{o.buzzer_number ? <span className="pos-tag">Bàn #{o.buzzer_number}</span> : null}
										{o.payment_status === "Đang chờ" ? <span className="pos-tag pos-tag--warn">Chờ QR</span> : null}
										{o.payment_status === "Đã đóng" ? <span className="pos-tag">QR đã đóng</span> : null}
										{o.payment_review?.pending ? (
											<span
												className="pos-tag pos-tag--warn"
												title={`${o.payment_review.label}: đã nhận ${formatMoney(o.payment_review.received, o.currency)} / cần ${formatMoney(o.payment_review.expected, o.currency)}`}
											>
												Cần xử lý
											</span>
										) : null}
										{o.custom_kitchen_status ? <span className="pos-status__badge">{o.custom_kitchen_status}</span> : null}
										{o.status === "Consolidated" ? <span className="pos-tag">Đã đóng ca</span> : null}
										{o.custom_return_state ? (
											<span className="pos-tag pos-tag--return" title={`Đã hoàn ${formatMoney(o.custom_returned_amount ?? 0, o.currency)}`}>
												{o.custom_return_state}
											</span>
										) : null}
										{(() => {
											const ac = autoCancelOf(o);
											if (!ac || ac.remaining > AUTO_CANCEL_WARN_MINUTES) return null;
											return (
												<span className="pos-tag pos-tag--warn" title={`Tự hủy lúc ${ac.at} nếu chưa thanh toán`}>
													{ac.remaining > 0 ? `Tự hủy sau ${ac.remaining} phút` : "Sắp tự hủy"}
												</span>
											);
										})()}
										<span className="pos-order-card__time">{formatOrderTime(o.creation, tz)}</span>
									</div>
								</button>
								)
							)}
						</div>
					) : (
						<div className="pos-empty">
							{search
								? "Không tìm thấy đơn phù hợp."
								: mode === "history"
									? historyKind === "returned"
										? "Không có chứng từ trả trong khoảng ngày này."
										: historyKind === "cancelled"
											? "Không có đơn đã làm bị hủy trong khoảng ngày này."
										: "Không có đơn đã thanh toán trong khoảng ngày này."
									: noShift
										? "Chưa mở ca bán hàng."
										: tab === "draft"
											? "Không có đơn nào chờ thanh toán trong ca."
											: tab === "returned"
												? "Chưa có chứng từ trả trong ca."
												: tab === "cancelled"
													? "Chưa có đơn đã làm bị hủy trong ca."
												: "Chưa có đơn đã thanh toán trong ca."}
						</div>
					)}
					{mode === "history" && history.length < historyTotal ? (
						<button
							type="button"
							className="pos-btn pos-orders-more"
							disabled={historyLoading}
							onClick={() => loadHistory(history.length)}
						>
							{historyLoading ? "Đang tải…" : `Xem thêm (${history.length}/${historyTotal})`}
						</button>
					) : null}
				</section>

				<aside className="pos-order-detail">
					{detail && detail.is_return ? (
						// Chi tiết CHỨNG TỪ TRẢ (tab "Đã trả", 0.5.0)
						<>
							<div className="pos-order-detail__head">
								<div className="pos-order-detail__head-main">
									<div className="pos-order-detail__name" title={detail.name}>
										Phiếu trả {shortOrderNo(detail.name)}
									</div>
									{/* Giờ trả chỉ hiện ở đây (một lần). Mỗi phần không tự ngắt giữa chừng, dài thì cắt "…". */}
									<div className="pos-order-detail__sub pos-order-detail__sub--return">
										<span>{formatOrderTime(detail.return_at || detail.creation, tz)}</span>
										<span className="pos-ellipsis">{customerLabel(detail)}</span>
									</div>
								</div>
							</div>

							<div className="pos-order-detail__items">
								{detail.items.map((it, i) => (
									<div key={`${it.item_code}-${i}`} className="pos-detail__row pos-detail__row--item">
										<div className="pos-detail__item-main">
											<span>
												{it.item_name}
												{it.size ? ` · ${it.size}` : ""}
											</span>
											{formatOptions(it.options) ? <small className="pos-detail__opts">{formatOptions(it.options)}</small> : null}
										</div>
										<span>x{Math.abs(it.qty)}</span>
										<strong>{formatMoney(Math.abs(it.amount), detail.currency)}</strong>
									</div>
								))}
							</div>

							<div className="pos-order-detail__total pos-order-detail__total--return">
								<span>Hoàn tiền mặt</span>
								<strong>−{formatMoney(Math.abs(detail.amount), detail.currency)}</strong>
							</div>

							<div className="pos-return-info">
								<div>
									<span>Trả cho đơn</span>
									{detail.return_against ? (
										<button
											type="button"
											className="pos-link"
											onClick={() => {
												setTab("paid");
												select(detail.return_against as string);
											}}
										>
											{shortOrderNo(detail.return_against)}
										</button>
									) : null}
								</div>
								<div>
									<span>Lý do</span>
									<strong>{detail.return_reason || "—"}</strong>
								</div>
								<div>
									<span>Người thực hiện</span>
									<strong title={detail.return_by}>{detail.return_by_name || detail.return_by}</strong>
								</div>
							</div>

							<div className="pos-order-detail__actions">
								{/* Như hóa đơn thường: một nút "In" (cờ đã in vẫn ghi ở server sau mỗi lần in, không hiện nhãn). */}
								<button type="button" className="pos-btn" disabled={busy} onClick={() => setReceipt({ order: detail, forced: false })}>
									In
								</button>
							</div>
						</>
					) : detail ? (
						<>
							<div className="pos-order-detail__head">
								<div className="pos-order-detail__head-main">
									<div className="pos-order-detail__name" title={customerLabel(detail)}>{customerLabel(detail)}</div>
									<div className="pos-order-detail__sub">
										{detail.name} · {formatOrderTime(detail.creation, tz)} · <OrderTypeChip type={detail.order_type} /> <ChannelChip channel={detail.order_channel} />
										{detail.order_type === "Dine In" && !isQrOrder(detail.order_channel)
											? ` · Bàn #${detail.buzzer_number || "—"}`
											: ""}
									</div>
								</div>
								<span className={`pos-tag pos-tag--nowrap ${isDraft ? "pos-tag--warn" : isCancelled || detail.return_state ? "pos-tag--return" : "pos-tag--ok"}`}>
									{isDraft
										? "Chờ thanh toán"
										: isCancelled
											? "Đã hủy"
										: detail.status === "Consolidated"
											? "Đã đóng ca"
											: detail.return_state
												? detail.return_state
												: detail.status === "Paid"
													? "Đã thanh toán"
													: detail.status || "Đã thanh toán"}
								</span>
							</div>

							<div className="pos-order-detail__items">
								{detail.items.map((it, i) => (
									<div key={`${it.item_code}-${i}`} className="pos-detail__row pos-detail__row--item">
										<div className="pos-detail__item-main">
											<span>{it.item_name}</span>
											{formatOptions(it.options, true) ? (
												<small className="pos-detail__opts">{formatOptions(it.options, true)}</small>
											) : null}
											{(it.returned_qty ?? 0) > 0 ? (
												<small className="pos-detail__returned">Đã trả {it.returned_qty}</small>
											) : null}
										</div>
										<span>x{it.qty}</span>
										<strong>
											{itemPromo(it) ? (
												<span className="pos-price-old">
													{formatMoney(((it.price_list_rate ?? 0) + lineUnitSurcharge(it.options)) * it.qty, detail.currency)}
												</span>
											) : null}
											{/* Giá dòng gồm phụ thu topping (server lưu ở dòng Actual, cộng sau CTKM). */}
											{formatMoney(it.amount + lineUnitSurcharge(it.options) * it.qty, detail.currency)}
											{(it.discount_percentage ?? 0) > 0 ? (
												<span className="pos-promo-chip">−{it.discount_percentage}%</span>
											) : null}
										</strong>
									</div>
								))}
							</div>

							{promoTotal(detail.items) > 0 ? (
								<div className="pos-detail__row pos-detail__row--promo">
									<span>Khuyến mãi</span>
									<span>−{formatMoney(promoTotal(detail.items), detail.currency)}</span>
								</div>
							) : null}
							{(detail.total_surcharge ?? 0) > 0 ? (
								<div className="pos-detail__row">
									<span>Gồm phụ thu topping</span>
									<span>{formatMoney(detail.total_surcharge ?? 0, detail.currency)}</span>
								</div>
							) : null}
							{(detail.transaction_discount ?? 0) > 0 ? (
								<div className="pos-detail__row pos-detail__row--promo">
									<span>
										Giảm hóa đơn{detail.transaction_discount_label ? ` (${detail.transaction_discount_label})` : ""}
									</span>
									<span>−{formatMoney(detail.transaction_discount ?? 0, detail.currency)}</span>
								</div>
							) : null}
							{(detail.loyalty_discount ?? 0) > 0 ? (
								<div className="pos-detail__row pos-detail__row--promo">
									<span>
										Đổi điểm{detail.redeemed_points ? ` (${detail.redeemed_points} điểm)` : ""}
									</span>
									<span>−{formatMoney(detail.loyalty_discount ?? 0, detail.currency)}</span>
								</div>
							) : null}

							<div className="pos-order-detail__total">
								<span>Tổng cộng</span>
								<strong>{formatMoney(detail.grand_total, detail.currency)}</strong>
							</div>

							{(detail.change_amount ?? 0) > 0 ? (
								<div className="pos-detail__row">
									<span>Đã trả lại tiền mặt</span>
									<span>{formatMoney(detail.change_amount ?? 0, detail.currency)}</span>
								</div>
							) : null}

							{detail.returns && detail.returns.length ? (
								<div className="pos-order-detail__returns">
									<div className="pos-detail__row pos-detail__row--promo">
										<span>Đã hoàn tiền mặt</span>
										<span>−{formatMoney(detail.returned_amount ?? 0, detail.currency)}</span>
									</div>
									{/* Mỗi chứng từ trả một dòng gọn, cả dòng bấm được -> tab "Đã trả", chọn đúng chứng từ. */}
									{detail.returns.map((r) => (
										<button
											type="button"
											key={r.name}
											className="pos-return-entry"
											title={r.name}
											aria-label={`Xem chứng từ trả ${shortOrderNo(r.name)}`}
											onClick={() => openReturn(r.name)}
										>
											<span className="pos-return-entry__no">{shortOrderNo(r.name)}</span>
											<strong className="pos-return-entry__amount">−{formatMoney(r.amount, detail.currency)}</strong>
											<span className="pos-return-entry__chevron" aria-hidden="true">
												›
											</span>
										</button>
									))}
								</div>
							) : null}

							{detail.order_note ? (
								<div className="pos-order-detail__note">
									<strong>Ghi chú:</strong> {detail.order_note}
								</div>
							) : null}

							{detail.custom_kitchen_status ? (
								<div className="pos-order-detail__kitchen">Bếp: {detail.custom_kitchen_status}</div>
							) : null}

							{(
								[
									["Đơn tạo lại:", detail.recreated_to],
									["Tạo lại từ đơn", detail.recreated_from],
								] as const
							).map(([label, order]) =>
								order ? (
									<button
										type="button"
										key={label}
										className="pos-return-entry pos-return-entry--link"
										title={order.name}
										onClick={() => openLinked(order)}
									>
										<span>
											{label} <span className="pos-return-entry__no">{shortOrderNo(order.name)}</span>
										</span>
										<span className="pos-return-entry__chevron" aria-hidden="true">
											›
										</span>
									</button>
								) : null
							)}

							{isCancelled && detail.cancelled_at ? (
								<div className="pos-return-info">
									<div>
										<span>Lý do hủy</span>
										<strong>
											{detail.prepared_cancel_reason}
											{detail.cancel_note ? ` — ${detail.cancel_note}` : ""}
										</strong>
									</div>
									<div>
										<span>Người hủy</span>
										<strong title={detail.cancelled_by_name}>{detail.cancelled_by_name}</strong>
									</div>
									<div>
										<span>Thời gian hủy</span>
										<strong>{formatOrderTime(detail.cancelled_at, tz)}</strong>
									</div>
									{detail.waste_entry ? (
										<div>
											<span>Phiếu hao hụt</span>
											<strong>{detail.waste_entry}</strong>
										</div>
									) : null}
								</div>
							) : null}

							{detail.payment_review ? (
								<div className="pos-order-detail__review" role={detail.payment_review.pending ? "alert" : undefined}>
									<strong>{detail.payment_review.label}</strong>
									{": đã nhận chuyển khoản "}
									<strong>{formatMoney(detail.payment_review.received, detail.currency)}</strong>
									{" / cần "}
									{formatMoney(detail.payment_review.expected, detail.currency)}
									{detail.payment_review.kind === "closed_shift"
										? " (ca của người tạo đơn đã đóng)"
										: detail.payment_review.kind !== "amount_mismatch"
											? ""
											: Math.abs(detail.payment_review.diff) < 0.01
												? ` (đủ qua ${detail.payment_review.count} lần chuyển)`
												: ` (${detail.payment_review.diff < 0 ? "thiếu" : "dư"} ${formatMoney(Math.abs(detail.payment_review.diff), detail.currency)})`}
									{"."}
									{detail.payment_review.pending ? (
										<div className="pos-order-detail__review-done">
											<strong>Cần xử lý</strong>
											{" — xử lý tay ngoài hệ thống (liên hệ khách, hoàn tiền nếu cần"}
											{detail.docstatus === 0 ? ", rồi hủy đơn). Không thu tiền mặt cho đơn này." : ")."}
										</div>
									) : null}
								</div>
							) : null}

							{isDraft && detailAutoCancel ? (
								<div className="pos-order-detail__auto">
									{detailAutoCancel.remaining > 0
										? `Tự hủy lúc ${detailAutoCancel.at} nếu chưa thanh toán`
										: "Đơn đã quá hạn, sẽ tự hủy trong vài phút nếu chưa thanh toán"}
								</div>
							) : null}

							<div className="pos-order-detail__actions">
								{isDraft ? (
									<>
										<button
											type="button"
											className="pos-btn pos-btn--primary"
											disabled={busy || reviewPending}
											title={reviewPending ? "Đơn đã nhận chuyển khoản (Cần xử lý): không thu tiền mặt" : undefined}
											onClick={payCash}
										>
											Thu tiền mặt
										</button>
										<button type="button" className="pos-btn" disabled={busy} onClick={genQr}>
											Thanh toán QR
										</button>
										<button
											type="button"
											className="pos-btn pos-btn--danger"
											disabled={busy || detail.can_cancel_draft === false}
											title={detail.can_cancel_draft === false ? detail.cancel_block_reason : undefined}
											onClick={() => openCancel(false)}
										>
											Hủy đơn
										</button>
									</>
								) : null}
								{!isDraft && !isCancelled ? (
									<button
										type="button"
										className="pos-btn"
										disabled={busy}
										onClick={() => setReceipt({ order: detail, forced: false })}
									>
										In
									</button>
								) : null}
								{!isDraft && !isCancelled && canReturnRole && !detail.return_hidden ? (
									// "Đã hoàn thành" / "Đã làm" có món pha chế: server chặn, ẩn hẳn nút. Còn lại không đủ điều kiện: nút khóa + lý do bên dưới (server tính can_return / return_block_reason).
									<button
										type="button"
										className="pos-btn pos-btn--danger"
										disabled={busy || !detail.can_return}
										title={detail.can_return ? undefined : detail.return_block_reason}
										onClick={() => setReturnOpen(true)}
									>
										Trả đơn
									</button>
								) : null}
								{detail.can_cancel_prepared ? (
									// Đơn "Đã làm": món đã pha ghi hao hụt, bắt buộc lý do (docs/rules/cancel_prepared.md).
									<button
										type="button"
										className="pos-btn pos-btn--danger"
										disabled={busy}
										onClick={() => setCancelPrepared(detail.name)}
									>
										Hủy đơn
									</button>
								) : null}
								{!isDraft && detail.can_cancel_paid ? (
									// Chỉ hiện khi server cho (quản lý, bếp "Chưa làm", đơn của ca đang mở; quản trị bỏ qua điều kiện).
									<button type="button" className="pos-btn pos-btn--danger" disabled={busy} onClick={() => openCancel(true)}>
										Hủy đơn đã thanh toán
									</button>
								) : null}
							</div>
							{isDraft && detail.can_cancel_draft === false && detail.cancel_block_reason ? (
								<div className="pos-order-detail__auto">Không hủy được: {detail.cancel_block_reason}</div>
							) : null}
							{!isDraft && !isCancelled && canReturnRole && !detail.return_hidden && !detail.can_return && detail.return_block_reason ? (
								<div className="pos-order-detail__auto">Không trả được: {detail.return_block_reason}</div>
							) : null}
							{detail.cancel_prepared_block_reason ? (
								<div className="pos-order-detail__auto">Không hủy được: {detail.cancel_prepared_block_reason}</div>
							) : null}
						</>
					) : (
						<div className="pos-empty">Chọn một đơn để xem chi tiết.</div>
					)}
				</aside>
			</div>

			{confirmCancel && detail ? (
				<div className="pos-modal-backdrop" onClick={() => setConfirmCancel(false)}>
					<div className="pos-modal" role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()}>
						<div className="pos-modal__header">
							<h3>{cancelPaid ? "Hủy đơn đã thanh toán" : "Hủy đơn"} {detail.name}?</h3>
							<button type="button" className="pos-modal__close" aria-label="Đóng" onClick={() => setConfirmCancel(false)}>
								×
							</button>
						</div>
						<div className="pos-confirm">
							<p>
								Đơn sẽ bị hủy và lưu lại để đối soát.
								{detail.order_type === "Dine In" ? " Thẻ bàn sẽ được trả về." : ""}
								{cancelPaid ? " Đơn đã thu tiền: hoàn tiền cho khách (chuyển khoản thì làm tay ngoài hệ thống)." : ""}
							</p>
							<fieldset className="pos-reason">
								<legend className="pos-reason__legend">Lý do hủy</legend>
								{CANCEL_REASONS.map((r) => (
									<label key={r} className={`pos-reason__option${cancelReason === r ? " is-active" : ""}`}>
										<input
											type="radio"
											name="cancel-reason"
											value={r}
											checked={cancelReason === r}
											onChange={() => setCancelReason(r)}
										/>
										<span>{r}</span>
									</label>
								))}
							</fieldset>
							{cancelReason === REASON_OTHER ? (
								<textarea
									className="pos-input pos-textarea"
									rows={2}
									placeholder="Ghi chú lý do (bắt buộc)"
									aria-label="Ghi chú lý do hủy"
									value={cancelNote}
									onChange={(event) => setCancelNote(event.target.value)}
									autoFocus
								/>
							) : null}
							{error ? <div className="pos-alert pos-alert--error">{error}</div> : null}
							{reviewPending && !cancelPaid ? (
								<div className="pos-alert pos-alert--error">
									Đơn đã nhận chuyển khoản {formatMoney(detail.payment_review?.received ?? 0, detail.currency)}. Chỉ hủy sau khi
									đã hoàn tiền cho khách ngoài hệ thống.
								</div>
							) : waitingQr && !cancelPaid ? (
								<div className="pos-alert pos-alert--error">
									Đơn đang chờ thanh toán QR. Hãy chắc chắn khách chưa chuyển tiền.
								</div>
							) : null}
							<div className="pos-confirm__actions">
								<button type="button" className="pos-btn" onClick={() => setConfirmCancel(false)}>
									Giữ đơn
								</button>
								<button type="button" className="pos-btn pos-btn--danger-solid" disabled={busy || !canCancel} onClick={cancelOrder}>
									{busy ? "Đang hủy…" : "Hủy đơn"}
								</button>
							</div>
						</div>
					</div>
				</div>
			) : null}

			{cancelPrepared ? (
				<CancelPreparedModal
					invoiceName={cancelPrepared}
					onDone={(res) => onCancelledPrepared(res.invoice_name)}
					onRecreate={recreate}
					onClose={() => setCancelPrepared(null)}
				/>
			) : null}

			{confirmReplace ? (
				<div className="pos-modal-backdrop" onClick={() => setConfirmReplace(null)}>
					<div className="pos-modal" role="dialog" aria-modal="true" onClick={(e) => e.stopPropagation()}>
						<div className="pos-modal__header">
							<h3>Thay giỏ hàng?</h3>
							<button type="button" className="pos-modal__close" aria-label="Đóng" onClick={() => setConfirmReplace(null)}>
								×
							</button>
						</div>
						<div className="pos-confirm">
							<p>
								Giỏ đang có món. Thay bằng các món của đơn {shortOrderNo(confirmReplace.from)}? Món đang chọn sẽ bị xóa khỏi giỏ.
							</p>
							<div className="pos-confirm__actions">
								<button type="button" className="pos-btn" onClick={() => setConfirmReplace(null)}>
									Giữ giỏ hiện tại
								</button>
								<button type="button" className="pos-btn pos-btn--primary" disabled={busy} onClick={() => void run(() => recreate(confirmReplace, true)).then(() => setConfirmReplace(null))}>
									Thay giỏ
								</button>
							</div>
						</div>
					</div>
				</div>
			) : null}

			{returnOpen && detail ? (
				<ReturnModal
					invoiceName={detail.name}
					onDone={(res) => onReturned(res.return_name)}
					onClose={() => setReturnOpen(false)}
				/>
			) : null}

			<QrModal qr={qr} onClose={closeQr} />
			<ReceiptModal
				key={receipt ? `${receipt.order.name}-${receipt.forced}` : "none"}
				order={receipt?.order ?? null}
				forced={receipt?.forced}
				onPrinted={receipt ? () => onPrinted(receipt.order) : undefined}
				onClose={closeReceipt}
			/>
		</div>
	);
}