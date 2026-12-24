import { shortOrderNo } from "../lib/format";
import { formatMoney } from "../store/cart";

/** Xác nhận phần chênh tiền mặt trước khi tạo lại đơn (difference > 0: thu thêm, < 0: trả lại khách). */
export default function ConfirmDifference({
	from,
	difference,
	currency,
	busy,
	onConfirm,
	onClose,
}: {
	from: string;
	difference: number;
	currency?: string;
	busy: boolean;
	onConfirm: () => void;
	onClose: () => void;
}) {
	const amount = formatMoney(Math.abs(difference), currency);
	const collect = difference > 0;
	return (
		<div className="pos-modal-backdrop" onClick={busy ? undefined : onClose}>
			<div className="pos-modal" role="dialog" aria-modal="true" aria-labelledby="pos-diff-title" onClick={(e) => e.stopPropagation()}>
				<div className="pos-modal__header">
					<h3 id="pos-diff-title">Tạo lại đơn {shortOrderNo(from)}</h3>
					<button type="button" className="pos-modal__close" aria-label="Đóng" onClick={onClose} disabled={busy}>
						×
					</button>
				</div>
				<div className="pos-confirm">
					<p>
						{collect ? "Thu thêm của khách " : "Trả lại khách "}
						<strong>{amount}</strong> tiền mặt.
					</p>
					<div className="pos-confirm__actions">
						<button type="button" className="pos-btn" onClick={onClose} disabled={busy}>
							Quay lại
						</button>
						<button type="button" className="pos-btn pos-btn--primary" onClick={onConfirm} disabled={busy}>
							{busy ? "Đang tạo…" : collect ? "Đã thu, tạo đơn" : "Đã trả, tạo đơn"}
						</button>
					</div>
				</div>
			</div>
		</div>
	);
}
