import { create } from "zustand";
import { api } from "../lib/api";
import { normalizeOptions } from "../lib/options";
import type { BuzzerOption, CustomerOption, MenuItem, MenuGroup, OrderType, RecreateData } from "../types";
import { useCart } from "./cart";
import { stockLimit, useStock } from "./stock";
import { pushToast } from "./toasts";

/**
 * Tạo lại đơn "Đã làm" (2026-12-25, docs/rules/cancel_prepared.md §5): hộp hủy ở màn Đơn hàng điền giỏ rồi sang màn Bán món.
 * Đơn cũ CHƯA bị hủy; server hủy + tạo đơn mới trong một giao dịch khi bấm "Tạo lại đơn #...". Chỉ ở bộ nhớ: Thoát / F5 -> bỏ hết.
 */
type Pending = {
	from: string;
	reason: string;
	note: string;
	lines: Array<{ row: string; restock: 0 | 1 }>;
	orderType: OrderType;
	customer: CustomerOption | null;
	buzzer: BuzzerOption | null;
	/** Đơn khách tự đặt qua mã QR: giữ nguyên khách, không thẻ bàn, không đổi điểm. */
	isQr: boolean;
};

export type RecreateRequest = Pick<Pending, "from" | "reason" | "note" | "lines">;

type RecreateState = {
	pending: Pending | null;
	set: (pending: Pending) => void;
	/** Kết thúc (thành công hoặc Thoát): bỏ liên kết và phần tồn cộng thêm. Không đụng giỏ. */
	clear: () => void;
};

export const useRecreate = create<RecreateState>((set) => ({
	pending: null,
	set: (pending) => set({ pending }),
	clear: () => {
		useStock.getState().setBonus({});
		set({ pending: null });
	},
}));

function findInMenus(menus: MenuGroup[], itemCode: string): { item: MenuItem; label: string; rate: number } | null {
	for (const menu of menus) {
		for (const item of menu.items || []) {
			const size = (item.sizes || []).find((s) => s.item_code === itemCode);
			if (size && size.rate != null) return { item, label: size.label, rate: size.rate };
		}
	}
	return null;
}

/** Thay giỏ hiện tại bằng món của đơn cũ. Món không điền được: báo bằng toast (giỏ có thể trống, thu ngân tự chọn món). */
export async function fillCartFrom(data: RecreateData, request: RecreateRequest, menus: MenuGroup[]): Promise<void> {
	// Nạp tồn trước khi điền, nếu không giỏ bị kẹp theo số cũ.
	const stock = await api.getStockAvailability();
	useStock.getState().set(stock.items || {});
	useStock.getState().setBonus(data.stock_bonus || {});

	const cart = useCart.getState();
	const skipped = data.skipped.map((s) => `${s.item_name} (${s.reason})`);
	cart.clear();
	for (const line of data.lines) {
		const hit = findInMenus(menus, line.item_code);
		if (!hit) {
			skipped.push(`${line.item_name} (ngừng bán)`);
			continue;
		}
		const taken = useCart
			.getState()
			.lines.filter((l) => l.item_code === line.item_code)
			.reduce((sum, l) => sum + l.qty, 0);
		const limit = stockLimit(line.item_code);
		const qty = limit === null ? line.qty : Math.min(line.qty, Math.max(0, limit - taken));
		if (qty < line.qty) skipped.push(`${line.item_name} (chỉ còn ${qty}/${line.qty})`);
		if (qty <= 0) continue;

		const groups = hit.item.option_groups || [];
		// Đơn cũ (trước khi có mã nhóm) chỉ có tên nhóm: khớp theo tên.
		const wanted = line.options.map((o) => ({
			group: groups.find((g) => g.name === o.group)?.name ?? groups.find((g) => g.title === o.group_title)?.name ?? o.group,
			value: o.value,
		}));
		const options = normalizeOptions(wanted, groups);
		const lost = wanted.filter((w) => !options.some((o) => o.group === w.group && o.value === w.value));
		if (lost.length) skipped.push(`${line.item_name}: tùy chọn ${lost.map((o) => o.value).join(", ")} (ngừng bán)`);
		cart.addVariant({
			item_code: line.item_code,
			item_name: hit.item.name || hit.item.item_name || line.item_name,
			item_type: "",
			price: hit.rate,
			size: hit.label || null,
			option_groups: groups,
			options,
			qty,
		});
	}
	cart.setOrderNote(data.order_note);
	cart.setRedeemPoints(data.redeemed_points);
	useRecreate.getState().set({
		...request,
		orderType: data.order_type,
		customer: data.customer,
		buzzer: data.buzzer ? ({ ...data.buzzer, status: "", available: false } as BuzzerOption) : null,
		isQr: data.order_channel === "QR",
	});
	if (skipped.length) pushToast(`Không điền được: ${skipped.join("; ")}`, { key: "recreate-skipped", ms: 8000, dismissible: true });
}
