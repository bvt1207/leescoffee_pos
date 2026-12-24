import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import MenuGrid from "../components/MenuGrid";
import ConfirmDifference from "../components/ConfirmDifference";
import CartPanel from "../components/CartPanel";
import CustomerPicker from "../components/CustomerPicker";
import BuzzerPicker from "../components/BuzzerPicker";
import { api } from "../lib/api";
import { shortOrderNo } from "../lib/format";
import { usePosRefresh } from "../lib/changes";
import { SERVE_POLL_MS } from "../lib/serve";
import { useStock } from "../store/stock";
import { missingRequired } from "../lib/options";
import { usePos } from "../lib/pos-context";
import { useCart, cartCount, formatMoney } from "../store/cart";
import { useRecreate } from "../store/recreate";
import { pushToast } from "../store/toasts";
import { useSearch } from "../store/search";
import type { BuzzerOption, CustomerOption, LoyaltyInfo, OrderType, PricingPreview } from "../types";

// Khớp pos_profile_hooks.WALK_IN_MISSING_MSG (server vẫn là chốt chặn thật).
const WALK_IN_MISSING_TEXT = "POS Profile chưa cấu hình Khách vãng lai. Vui lòng nhờ quản lý cấu hình.";

export default function POS() {
	const navigate = useNavigate();
	const { config, loading, error, menus } = usePos();
	const lines = useCart((state) => state.lines);
	const clear = useCart((state) => state.clear);
	const orderNote = useCart((state) => state.orderNote);
	const search = useSearch((state) => state.search);
	const redeemPoints = useCart((state) => state.redeemPoints);
	const setRedeemPoints = useCart((state) => state.setRedeemPoints);

	// Giỏ tạo lại đơn "Đã làm": món, khách, thẻ bàn lấy từ đơn cũ. Đơn cũ chỉ bị hủy khi bấm "Tạo lại đơn #..." (một giao dịch ở server).
	const recreate = useRecreate((state) => state.pending);
	const [orderType, setOrderType] = useState<OrderType>(recreate?.orderType ?? "Take Away");
	const [customer, setCustomer] = useState<CustomerOption | null>(recreate?.customer ?? null);
	const [buzzer, setBuzzer] = useState<BuzzerOption | null>(recreate?.buzzer ?? null);
	const [pickerOpen, setPickerOpen] = useState(false);
	const [modeOfPayment] = useState("");
	const [submitting, setSubmitting] = useState(false);
	const [formError, setFormError] = useState("");
	// Số chênh (tiền mặt) đang chờ thu ngân xác nhận; null = không hỏi.
	const [confirmDiff, setConfirmDiff] = useState<number | null>(null);
	// POS Profile chưa cấu hình Khách vãng lai -> đơn không chọn khách bị server chặn (pos_profile_hooks).
	const walkInMissing = config?.profile.walk_in_configured === false;
	const [loyalty, setLoyalty] = useState<LoyaltyInfo | null>(null);
	const [preview, setPreview] = useState<PricingPreview | null>(null);
	const [previewError, setPreviewError] = useState("");
	const [previewLoading, setPreviewLoading] = useState(false);

	// Tồn khả dụng theo kho của POS Profile (docs/rules/stock.md): tải khi mở, khi phiên bản thay đổi (đơn mới / thanh toán /
	// hủy / nhập xuất kho -> realtime ngay, không socket: poll SERVE_POLL_MS) và lưới an toàn 60 giây.
	const setStock = useStock((state) => state.set);
	const loadStock = async () => {
		const r = await api.getStockAvailability();
		setStock(r.items || {});
	};
	usePosRefresh(loadStock, { enabled: !!config, intervalMs: SERVE_POLL_MS });

	// Price List lấy từ menu đầu tiên có price_list.
	const priceList = useMemo(
		() => menus?.find((m) => m.price_list)?.price_list || null,
		[menus]
	);

	// Mở màn / đổi khách -> bỏ điểm đang chọn; riêng giỏ tạo lại đơn giữ điểm đã điền sẵn từ đơn cũ.
	const pointsCustomer = useRef<string | null | undefined>(recreate ? customer?.name : null);
	useEffect(() => {
		if (pointsCustomer.current === customer?.name) return;
		pointsCustomer.current = customer?.name;
		setRedeemPoints(0);
	}, [customer?.name, setRedeemPoints]);

	// Hạng + điểm của khách (chip). Mức đổi tối đa lấy từ preview (tính sau CTKM).
	useEffect(() => {
		const name = customer?.name;
		if (!name) {
			setLoyalty(null);
			return;
		}
		let cancelled = false;
		api
			.getCustomerLoyalty(name)
			.then((info) => {
				if (!cancelled) setLoyalty(info?.enrolled ? info : null);
			})
			.catch(() => {
				if (!cancelled) setLoyalty(null);
			});
		return () => {
			cancelled = true;
		};
	}, [customer?.name]);

	// Dòng gửi server: mã + số lượng + tùy chọn, đúng thứ tự dòng giỏ (preview ghép theo vị trí).
	// Tùy chọn không đổi giá nhưng server kiểm tra hợp lệ, nên vẫn nằm trong khóa preview.
	const orderItems = useMemo(
		() => lines.map((l) => ({ item_code: l.item_code, qty: l.qty, options: l.options })),
		[lines]
	);
	const pricingKey = lines.length ? JSON.stringify(orderItems) : "";
	const missingLine = lines.find((l) => missingRequired(l.options, l.option_groups).length);

	// Xem trước giá sau CTKM + đổi điểm (trễ 300ms, bỏ kết quả cũ).
	useEffect(() => {
		if (!pricingKey || !priceList) {
			setPreview(null);
			setPreviewError("");
			setPreviewLoading(false);
			return;
		}
		const items = JSON.parse(pricingKey) as typeof orderItems;
		const base = { items, customer: customer?.name, price_list: priceList, recreate_of: recreate?.from };
		let cancelled = false;
		setPreviewLoading(true);
		const timer = window.setTimeout(async () => {
			try {
				// display: 1 -> server lưu kết quả cho màn khách (/pos/customer), không thêm request.
				const res = await api.previewPricing({ ...base, redeem_points: redeemPoints || undefined, display: 1 });
				if (cancelled) return;
				setPreview(res);
				setPreviewError("");
			} catch (err) {
				if (cancelled) return;
				// Điểm đang chọn vượt mức mới (giỏ vừa giảm) -> lấy mức tối đa rồi ép điểm.
				if (redeemPoints > 0) {
					try {
						const res0 = await api.previewPricing(base);
						if (cancelled) return;
						const max0 = res0.max_redeem_points || 0;
						if (max0 < redeemPoints) {
							// Effect chạy lại với số điểm mới.
							setRedeemPoints(max0);
							return;
						}
					} catch {
						/* rơi xuống báo lỗi */
					}
				}
				if (!cancelled) {
					setPreview(null);
					setPreviewError(err instanceof Error ? err.message : String(err));
				}
			} finally {
				if (!cancelled) setPreviewLoading(false);
			}
		}, 300);
		return () => {
			cancelled = true;
			window.clearTimeout(timer);
		};
	}, [pricingKey, customer?.name, redeemPoints, priceList, setRedeemPoints, recreate?.from]);

	// Giỏ về rỗng (xóa hết món) -> màn khách về màn chờ. Server chỉ áp khi màn khách đang hiện giỏ,
	// nên ngay sau "Tạo đơn" (giỏ bị xóa) đơn vừa tạo vẫn hiện cho khách.
	const hadLines = useRef(false);
	useEffect(() => {
		if (pricingKey) {
			hadLines.current = true;
			return;
		}
		if (!hadLines.current) return;
		hadLines.current = false;
		void api.setCustomerDisplay("idle").catch(() => undefined);
	}, [pricingKey]);

	const usableModes = useMemo(
		() => (config?.payment_modes || []).filter((mode) => mode.has_account),
		[config]
	);

	const selectedMode = modeOfPayment || usableModes[0]?.name || "";
	const needBuzzer = orderType === "Dine In" && !buzzer && !recreate?.isQr;
	const canSubmit =
		!submitting &&
		!loading &&
		lines.length > 0 &&
		!!priceList &&
		!needBuzzer &&
		!missingLine &&
		// Tạo lại đơn: phải biết số chênh của đúng giỏ đang hiện.
		(!recreate || (!!preview?.recreate && !previewLoading));

	const chooseDineIn = () => {
		setOrderType("Dine In");
		if (!recreate?.isQr) setPickerOpen(true);
	};

	const chooseTakeAway = () => {
		setOrderType("Take Away");
		setBuzzer(null);
	};

	const resetOrder = () => {
		clear();
		setCustomer(null);
		setBuzzer(null);
	};

	// "Thoát": bỏ giỏ tạo lại, đơn cũ không đổi (chưa có gì được ghi ở server).
	const exitRecreate = () => {
		const from = recreate?.from;
		useRecreate.getState().clear();
		resetOrder();
		if (from) navigate(`/orders?order=${encodeURIComponent(from)}`);
	};

	const submitRecreate = async (difference: number) => {
		if (!recreate || !priceList) return;
		setSubmitting(true);
		setFormError("");
		try {
			const res = await api.recreatePreparedOrder({
				invoice_name: recreate.from,
				reason: recreate.reason,
				note: recreate.note,
				lines: recreate.lines,
				items: orderItems,
				order_type: orderType,
				customer_name: customer?.name,
				price_list: priceList,
				order_note: orderNote.trim() || undefined,
				buzzer: orderType === "Dine In" ? buzzer?.name : undefined,
				redeem_points: redeemPoints > 0 ? redeemPoints : undefined,
				expected_difference: difference,
			});
			useRecreate.getState().clear();
			resetOrder();
			pushToast(`Đã tạo lại đơn ${shortOrderNo(res.recreated_from)} thành ${shortOrderNo(res.invoice_name)}`, { key: "recreated" });
			navigate(`/orders?order=${encodeURIComponent(res.invoice_name)}`);
		} catch (err) {
			setFormError(err instanceof Error ? err.message : String(err));
			void loadStock().catch(() => undefined);
		} finally {
			setConfirmDiff(null);
			setSubmitting(false);
		}
	};

	const createOrder = async () => {
		if (!lines.length) {
			setFormError("Chưa chọn món nào để tạo đơn.");
			return;
		}
		if (!priceList) {
			setFormError("Thiếu Price List của menu.");
			return;
		}
		if (needBuzzer) {
			setFormError("Chọn thẻ bàn cho đơn tại quán.");
			return;
		}
		if (missingLine) {
			setFormError(`Chọn đủ tùy chọn bắt buộc cho món ${missingLine.item_name}.`);
			return;
		}
		if (walkInMissing && !customer) {
			setFormError(WALK_IN_MISSING_TEXT);
			return;
		}

		if (recreate) {
			const difference = preview?.recreate?.difference;
			if (difference === undefined) return;
			setFormError("");
			if (difference) setConfirmDiff(difference);
			else await submitRecreate(0);
			return;
		}

		setSubmitting(true);
		setFormError("");
		try {
			const result = await api.createDraftOrder({
				items: orderItems,
				order_type: orderType,
				customer_name: customer?.name,
				mode_of_payment: selectedMode || undefined,
				price_list: priceList,
				order_note: orderNote.trim() || undefined,
				buzzer: orderType === "Dine In" ? buzzer?.name : undefined,
				redeem_points: redeemPoints > 0 ? redeemPoints : undefined,
			});

			resetOrder();
			navigate(`/orders?draft=${encodeURIComponent(result.invoice_name)}`);
		} catch (err) {
			setFormError(err instanceof Error ? err.message : String(err));
			// Có thể vừa hết hàng (máy khác bán) -> nạp lại số tồn ngay.
			void loadStock().catch(() => undefined);
		} finally {
			setSubmitting(false);
		}
	};

	return (
		<div className="pos-page pos-page--split">
			<div className="pos-page__main">
				{error ? <div className="pos-alert pos-alert--error">{error}</div> : null}
				{loading ? (
					<div className="pos-empty">Đang tải menu…</div>
				) : (
					<MenuGrid search={search} />
				)}
			</div>

			<aside className="pos-page__side">
				<section className="pos-order-setup">
					<div className="pos-segmented pos-segmented--full" role="tablist">
						<button
							type="button"
							className={orderType === "Dine In" ? "is-active" : ""}
							onClick={chooseDineIn}
						>
							Tại quán
						</button>
						<button
							type="button"
							className={orderType === "Take Away" ? "is-active" : ""}
							onClick={chooseTakeAway}
						>
							Mang đi
						</button>
					</div>

					{orderType === "Dine In" && !recreate?.isQr ? (
						<button
							type="button"
							className="pos-buzzer-chosen"
							onClick={() => setPickerOpen(true)}
						>
							{buzzer ? `Thẻ bàn #${buzzer.buzzer_number} · Đổi thẻ` : "Chọn thẻ bàn"}
						</button>
					) : null}

					{recreate?.isQr ? (
						<div className="pos-buzzer-chosen">{customer?.customer_name || "Khách đặt qua QR"} · Đặt qua QR</div>
					) : (
						<CustomerPicker value={customer} onChange={setCustomer} />
					)}
					{walkInMissing && !customer ? (
						<div className="pos-alert pos-alert--warn">
							{WALK_IN_MISSING_TEXT} Có thể chọn khách có sẵn để tạo đơn.
						</div>
					) : null}
					{loyalty ? (
						<div className="pos-loyalty-chip">
							{loyalty.tier_name ? `Hạng ${loyalty.tier_name} · ` : ""}
							{loyalty.loyalty_points ?? 0} điểm
						</div>
					) : null}
				</section>

				<CartPanel
					loyalty={recreate?.isQr ? null : loyalty}
					preview={preview}
					previewError={previewError}
					previewLoading={previewLoading}
				>
					{/* Cảnh báo + Tạo đơn nằm trong chân giỏ: luôn hiện, không cuộn theo danh sách món. */}
					{formError ? <div className="pos-alert pos-alert--error">{formError}</div> : null}
					{missingLine ? (
						<div className="pos-cart__hint pos-cart__hint--error">
							Món {missingLine.item_name} còn tùy chọn bắt buộc chưa chọn.
						</div>
					) : null}
					{needBuzzer && lines.length > 0 ? (
						<div className="pos-alert pos-alert--error">Chọn thẻ bàn cho đơn tại quán.</div>
					) : null}
					{!loading && !priceList ? (
						<div className="pos-alert pos-alert--error">
							Thiếu Price List của menu — không thể tạo đơn.
						</div>
					) : null}

					{preview?.recreate && preview.recreate.difference ? (
						<div className="pos-cart__hint pos-recreate-diff">
							{preview.recreate.difference > 0 ? "Thu thêm " : "Trả lại khách "}
							<strong>{formatMoney(Math.abs(preview.recreate.difference), config?.profile.currency)}</strong> tiền mặt
						</div>
					) : null}

					<div className="pos-create-bar">
						{recreate ? (
							<button type="button" className="pos-btn" disabled={submitting} onClick={exitRecreate}>
								Thoát
							</button>
						) : (
							<span className="pos-create-bar__count">{cartCount(lines)} món</span>
						)}
						<button
							type="button"
							className="pos-btn pos-btn--primary pos-btn--block"
							disabled={!canSubmit}
							onClick={createOrder}
						>
							{submitting ? "Đang tạo…" : recreate ? `Tạo lại đơn ${shortOrderNo(recreate.from)}` : "Tạo đơn"}
						</button>
					</div>
				</CartPanel>
			</aside>

			{confirmDiff !== null && recreate ? (
				<ConfirmDifference
					from={recreate.from}
					difference={confirmDiff}
					currency={config?.profile.currency}
					busy={submitting}
					onConfirm={() => void submitRecreate(confirmDiff)}
					onClose={() => setConfirmDiff(null)}
				/>
			) : null}

			<BuzzerPicker
				open={pickerOpen}
				ownOrder={recreate?.from}
				selected={buzzer?.name || null}
				onClose={() => setPickerOpen(false)}
				onPick={(b) => {
					setBuzzer(b);
					setPickerOpen(false);
				}}
			/>
		</div>
	);
}