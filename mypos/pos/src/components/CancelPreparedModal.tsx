import { useEffect, useState } from "react";
import { api } from "../lib/api";
import { shortOrderNo } from "../lib/format";
import { formatMoney } from "../store/cart";
import type { RecreateRequest } from "../store/recreate";
import type { CancelOptions, CancelPreparedResult } from "../types";

const REASON_OTHER = "Khác";

/**
 * Hủy đơn "Đã làm" (2026-12-25, docs/rules/cancel_prepared.md): chọn lý do + kho rồi sang giỏ tạo lại (đơn cũ chưa bị hủy).
 * Quản lý có thêm "Hủy không tạo lại" (khách không lấy gì nữa) với bước xác nhận đã hoàn tiền. Server kiểm lại mọi thứ.
 */
export default function CancelPreparedModal({
	invoiceName,
	onDone,
	onRecreate,
	onClose,
}: {
	invoiceName: string;
	onDone: (result: CancelPreparedResult) => void;
	/** Điền giỏ; lỗi -> ném để hộp hiện. */
	onRecreate: (request: RecreateRequest) => Promise<void>;
	onClose: () => void;
}) {
	const [opts, setOpts] = useState<CancelOptions | null>(null);
	const [error, setError] = useState("");
	const [keepOut, setKeepOut] = useState<Record<string, boolean>>({});
	const [reason, setReason] = useState("");
	const [note, setNote] = useState("");
	const [refunded, setRefunded] = useState(false);
	const [busy, setBusy] = useState(false);
	// Bước xác nhận của "Hủy không tạo lại" (chỉ quản lý).
	const [cancelOnly, setCancelOnly] = useState(false);

	useEffect(() => {
		let alive = true;
		api
			.getCancelOptions(invoiceName)
			.then((o) => alive && setOpts(o))
			.catch((err: Error) => alive && setError(err.message));
		return () => {
			alive = false;
		};
	}, [invoiceName]);

	const prepared = opts?.lines.filter((l) => l.kind === "prepared") ?? [];
	const counter = opts?.lines.filter((l) => l.kind === "counter") ?? [];
	const reasonOk = !!opts && !!reason && (reason !== REASON_OTHER || !!note.trim());
	const lines = counter.map((l) => ({ row: l.row, restock: keepOut[l.row] ? (0 as const) : (1 as const) }));

	const run = async (action: () => Promise<void>) => {
		if (busy) return;
		setBusy(true);
		setError("");
		try {
			await action();
		} catch (err) {
			setError((err as Error).message);
			setBusy(false);
		}
	};
	const goRecreate = () => run(() => onRecreate({ from: invoiceName, reason, note: note.trim(), lines }));
	const submitCancel = () =>
		run(async () => {
			onDone(await api.cancelPreparedOrder({ invoice_name: invoiceName, reason, note: note.trim(), lines, refund_confirmed: 1 }));
		});

	const lineName = (l: CancelOptions["lines"][number]) => (
		<div className="pos-return__info">
			<div className="pos-return__name">
				{l.qty}× {l.item_name}
				{l.size ? ` · ${l.size}` : ""}
				{l.is_free_item ? <span className="pos-tag"> Tặng</span> : null}
			</div>
		</div>
	);

	return (
		<div className="pos-modal-backdrop" onClick={busy ? undefined : onClose}>
			<div
				className="pos-modal pos-modal--return"
				role="dialog"
				aria-modal="true"
				aria-labelledby="pos-cancel-prepared-title"
				onClick={(e) => e.stopPropagation()}
			>
				<div className="pos-modal__header">
					<h3 id="pos-cancel-prepared-title">
						{cancelOnly ? "Hủy không tạo lại đơn" : "Hủy đơn đã làm"} {shortOrderNo(invoiceName)}
					</h3>
					<button type="button" className="pos-modal__close" aria-label="Đóng" onClick={onClose} disabled={busy}>
						×
					</button>
				</div>
				<div className="pos-confirm">
					{cancelOnly && opts ? (
						<>
							<p>
								Lý do: {reason}
								{note.trim() ? ` — ${note.trim()}` : ""}. Không tạo đơn thay.
							</p>
							<label className={`pos-reason__option${refunded ? " is-active" : ""}`}>
								<input type="checkbox" checked={refunded} onChange={(e) => setRefunded(e.target.checked)} />
								<span>
									Đã hoàn {formatMoney(opts.amount, opts.currency)} cho khách
									{opts.bank_amount > 0 ? ` (chuyển khoản ${formatMoney(opts.bank_amount, opts.currency)})` : " (tiền mặt)"}
								</span>
							</label>
							{error ? <div className="pos-alert pos-alert--error">{error}</div> : null}
							<div className="pos-confirm__actions">
								<button type="button" className="pos-btn" onClick={() => setCancelOnly(false)} disabled={busy}>
									Quay lại
								</button>
								<button type="button" className="pos-btn pos-btn--danger-solid" disabled={!refunded || busy} onClick={submitCancel}>
									{busy ? "Đang hủy…" : "Hủy đơn"}
								</button>
							</div>
						</>
					) : (
						<>
							{!opts && !error ? <p className="pos-muted">Đang tải…</p> : null}
							{opts ? (
								<>
									{prepared.length ? (
										<section className="pos-cancel-group">
											<h4 className="pos-cancel-group__title pos-cancel-group__title--waste">Ghi hao hụt (đã pha)</h4>
											<ul className="pos-return__lines">
												{prepared.map((l) => (
													<li key={l.row} className="pos-return__line">
														{lineName(l)}
														<span className="pos-tag pos-tag--warn">Đã pha - không hoàn kho</span>
													</li>
												))}
											</ul>
										</section>
									) : null}
									{counter.length ? (
										<section className="pos-cancel-group">
											<h4 className="pos-cancel-group__title">Hoàn kho</h4>
											<ul className="pos-return__lines">
												{counter.map((l) => (
													<li key={l.row} className="pos-return__line">
														{lineName(l)}
														<div className="pos-segmented" role="group" aria-label={`Kho: ${l.item_name}`}>
															<button
																type="button"
																className={keepOut[l.row] ? "" : "is-active"}
																aria-pressed={!keepOut[l.row]}
																onClick={() => setKeepOut((p) => ({ ...p, [l.row]: false }))}
															>
																Hoàn kho
															</button>
															<button
																type="button"
																className={keepOut[l.row] ? "is-active" : ""}
																aria-pressed={!!keepOut[l.row]}
																onClick={() => setKeepOut((p) => ({ ...p, [l.row]: true }))}
															>
																Không hoàn
															</button>
														</div>
													</li>
												))}
											</ul>
											<div className="pos-muted">Chọn "Không hoàn" khi hàng đã mở hoặc hỏng.</div>
										</section>
									) : null}

									<fieldset className="pos-reason">
										<legend className="pos-reason__legend">Lý do hủy (bắt buộc)</legend>
										{opts.reasons.map((r) => (
											<label key={r} className={`pos-reason__option${reason === r ? " is-active" : ""}`}>
												<input
													type="radio"
													name="cancel-prepared-reason"
													value={r}
													checked={reason === r}
													onChange={() => setReason(r)}
												/>
												<span>{r}</span>
											</label>
										))}
									</fieldset>
									<textarea
										className="pos-input pos-textarea"
										rows={2}
										maxLength={500}
										placeholder={reason === REASON_OTHER ? "Ghi chú lý do (bắt buộc)" : "Ghi chú (không bắt buộc)"}
										aria-label="Ghi chú hủy"
										value={note}
										onChange={(e) => setNote(e.target.value)}
									/>
								</>
							) : null}
							{error ? <div className="pos-alert pos-alert--error">{error}</div> : null}
							<div className="pos-confirm__actions">
								<button type="button" className="pos-btn" onClick={onClose} disabled={busy}>
									Giữ đơn
								</button>
								{opts?.can_cancel_only ? (
									<button
										type="button"
										className="pos-btn pos-btn--danger"
										disabled={!reasonOk || busy}
										onClick={() => {
											setError("");
											setCancelOnly(true);
										}}
									>
										Hủy không tạo lại
									</button>
								) : null}
								<button type="button" className="pos-btn pos-btn--primary" disabled={!reasonOk || busy} onClick={goRecreate}>
									{busy ? "Đang mở giỏ…" : "Tiếp tục tạo lại đơn"}
								</button>
							</div>
						</>
					)}
				</div>
			</div>
		</div>
	);
}
