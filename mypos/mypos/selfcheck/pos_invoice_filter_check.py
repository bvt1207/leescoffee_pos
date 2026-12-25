def check_pos_invoice_filters():
	"""Ô lọc "Trạng thái pha chế", "Trả hàng", "Lý do hủy" ở danh sách POS Invoice trên Desk (2026-12-25, docs/rules/pos_invoice_hooks.md §2.1b).

	    bench --site <site> execute mypos.selfcheck.pos_invoice_filter_check.check_pos_invoice_filters

	Chạy như danh sách Desk (frappe.get_list, có quyền) rồi so với SQL viết riêng. Phần trình duyệt (ô chỉ 3 lựa chọn, điều kiện gửi đi) kiểm tay.
	  F1 cấu hình: ô nào còn, "Có tiền về sau khi hủy" ẩn nhưng còn field, giá trị cũ của "Trạng thái pha chế" còn đủ
	  F2 từng lựa chọn của 3 ô = SQL trực tiếp (toàn site + quán thử, đúng tên đơn)
	  F3 kết hợp mọi cặp / bộ ba lựa chọn của 3 ô, có và không có "Hủy sau pha chế"
	  F4 lọc "Chưa làm" không ra phiếu trả hàng
	  F6 "Lý do hủy" dùng chung: hủy nháp / đơn đã thanh toán "Chưa làm" với từng lý do, nhật ký giữ đúng chữ,
	     không cờ "Hủy sau pha chế"; lý do sai luồng bị từ chối, đơn còn nguyên; hủy tự động (QR hết hạn, quá 2 giờ, job) để trống
	  F5 bỏ lọc -> đủ danh sách; quản lý A chỉ thấy đơn quán A
	"""
	import itertools
	import re
	import traceback

	import frappe

	from mypos.mypos.api import pos_api as P
	from mypos.mypos.api import return_api as RA
	from mypos.mypos.doctype.pos_invoice_hooks import order_cancel as OC
	from mypos.mypos.doctype.pos_invoice_hooks import order_waste as W
	from mypos.selfcheck.chaos_common import Ctx, err_text

	c = Ctx("pos_invoice_filters (ô lọc danh sách POS Invoice)")
	DT = "POS Invoice"
	KS, REASON, RETURNED, FLAG = "custom_kitchen_status", "custom_prepared_cancel_reason", "custom_return_state", "custom_prepared_cancel"
	KITCHEN = ("Chưa làm", "Đã làm", "Đã hoàn thành")
	RETURN_STATES = ("Đã trả một phần", "Đã trả toàn bộ")
	REASONS = ("Nhập sai đơn", "Pha nhầm", "Khách đổi ý", "Khách không nhận", "Khác")
	MANUAL = ("Nhập sai đơn", "Khách đổi ý", "Khác")  # hộp thoại hủy nháp / "Chưa làm"
	RETIRED = ("Đặt nhầm", "Nhập sai đơn đã thanh toán", "Khách không lấy")  # đã bỏ 2026-12-25
	PREPARED = ("Pha nhầm", "Khách đổi ý", "Khách không nhận", "Khác")
	# ô -> {lựa chọn: (điều kiện danh sách Desk gửi lên, SQL so sánh)}
	BOXES = {
		"Trạng thái pha chế": {v: ([[KS, "=", v], ["is_return", "=", 0]], f"{KS} = '{v}' and ifnull(is_return, 0) = 0") for v in KITCHEN},
		"Trả hàng": {v: ([[RETURNED, "=", v]], f"{RETURNED} = '{v}'") for v in RETURN_STATES},
		"Lý do hủy": {v: ([[REASON, "=", v]], f"{REASON} = '{v}'") for v in REASONS},
	}
	FLAGGED = ([[FLAG, "=", 1]], f"{FLAG} = 1")

	def sql(*conds):
		where = " and ".join(f"({x})" for x in conds if x) or "1 = 1"
		return set(frappe.db.sql(f"select name from `tabPOS Invoice` where {where}", pluck="name"))  # điều kiện là hằng ở trên + tên quán thử

	def listed(filters, key=None):
		def _f():
			return set(frappe.get_list(DT, filters=[[DT, *f] for f in filters], pluck="name", limit=0))

		if not key:
			return _f()
		res, e = c.as_user(key, _f)
		if e:
			raise e
		return res

	def one(value, fn, *args, **kw):
		"""Gọi API dưới quản lý A; lỗi -> raise."""
		res, e = c.as_user(value, fn, *args, **kw)
		if e:
			raise e
		return res

	frappe.set_user("Administrator")
	try:
		text = open(frappe.get_app_path("mypos", "public", "js", "pos_invoice_list.js"), encoding="utf-8").read()
		in_js = tuple(re.findall(r'"([^"]+)"', re.search(r"KITCHEN_OPTIONS = \[(.*?)\]", text).group(1)))
		c.ok("F1 ô 'Trạng thái pha chế' trong JS: đúng 3 lựa chọn", in_js == KITCHEN, str(in_js))
		meta = frappe.get_meta(DT)
		std = {f.fieldname for f in meta.fields if f.in_standard_filter}
		c.ok("F1 thanh lọc: các ô giữ nguyên còn đủ, không còn 'Có tiền về sau khi hủy', không ô mới",
			std == {"customer", "pos_profile", "company", "status", "qr_source", KS, FLAG, REASON, RETURNED}, str(std))
		opts = lambda f: {x for x in (meta.get_field(f).options or "").split("\n") if x}  # noqa: E731
		c.ok("F1 field giữ đủ giá trị cũ; 'Trả hàng' 2 lựa chọn, 'Lý do hủy' 5 lựa chọn", {*KITCHEN, "Khách không nhận", "Không thực hiện được", "Đã trả hàng"}
			== opts(KS) and opts(RETURNED) == set(RETURN_STATES) and opts(REASON) == set(REASONS))
		desk = open(frappe.get_app_path("mypos", "public", "js", "pos_invoice.js"), encoding="utf-8").read()
		desk = tuple(re.findall(r'"([^"]+)"', re.search(r"CANCEL_REASONS = \[(.*?)\]", desk).group(1)))
		c.ok("F1 hai luồng có danh sách riêng: 3 lý do nháp / 'Chưa làm' (server = Desk), 4 lý do 'Đã làm'; gộp lại đúng 5 lựa chọn của ô lọc",
			tuple(OC.MANUAL_REASONS) == MANUAL == desk and tuple(W.PREPARED_REASONS) == PREPARED and set(MANUAL) | set(PREPARED) == set(REASONS))
		c.ok("F1 'Có tiền về sau khi hủy' ẩn trên form, còn field trong database", all(meta.get_field(f).hidden and frappe.db.has_column(DT, f)
			for f in ("custom_late_payment", "custom_late_payment_ref")))

		A = c.shop("A", flags={"CF": 0})  # CF không pha chế, TS có pha chế
		B = c.shop("B", flags={"CF": 0})
		c.mkuser("CA", ["POS CASHIER"], ["A"])
		c.mkuser("MA", ["POS MANAGER"], ["A"])
		c.mkuser("CB", ["POS CASHIER"], ["B"])
		frappe.get_doc({"doctype": "User Permission", "user": c.uid("MA"), "allow": "POS Profile", "for_value": A["pos_profile"],
			"apply_to_all_doctypes": 1}).insert(ignore_permissions=True)
		frappe.db.commit()
		_n, e = c.open_shift("CA", "A")
		_n2, e2 = c.open_shift("CB", "B")
		c.ok("F0 mở ca hai quán thử", not e and not e2, f"{err_text(e)} {err_text(e2)}")

		tea = lambda s: [{"item_code": s["item_options"], "qty": 1, "options": []}]  # noqa: E731
		water = lambda s, q=2: [{"item_code": s["item"], "qty": q, "options": []}]  # noqa: E731

		def sold(items, *steps):
			name = c.sell("CA", "A", done=False, items=items)
			for s in steps:
				one("MA", P.set_kitchen_status, name, s)
			frappe.db.commit()
			return name

		o = {"todo": sold(tea(A)), "made": sold(tea(A), "Đã làm"), "done": sold(tea(A), "Đã làm", "Đã hoàn thành")}
		o["refused"] = sold(tea(A), "Đã làm")
		one("MA", P.resolve_open_order, o["refused"], "Khách không nhận", "ZZTEST")
		o["failed"] = sold(tea(A))
		one("MA", P.resolve_open_order, o["failed"], "Không thực hiện được", "ZZTEST")
		res, e = c.draft("CA", "A", items=tea(A))
		probe_draft, probe_paid, probe_made = res["invoice_name"], sold(tea(A)), sold(tea(A), "Đã làm")
		rejected = {}
		for r in ("Pha nhầm", "Khách không nhận", *RETIRED, "ZZ bịa", ""):
			rejected[f"nháp + {r}"] = c.as_user("CA", P.cancel_draft_order, probe_draft, 0, r, "ZZTEST")[1]
			rejected[f"Chưa làm + {r}"] = c.as_user("MA", P.cancel_paid_order, probe_paid, r, "ZZTEST")[1]
		for r in ("Nhập sai đơn", *RETIRED, "ZZ bịa", ""):
			rejected[f"Đã làm + {r}"] = c.as_user("MA", P.cancel_prepared_order, probe_made, r, "ZZTEST", None, 1)[1]
			rejected[f"Đã làm (tạo lại) + {r}"] = c.as_user("MA", P.recreate_prepared_order, probe_made, r, "ZZTEST")[1]
		c.ok(f"F6 lý do sai luồng bị từ chối ({len(rejected)} ca)", all(isinstance(x, frappe.ValidationError) and "lý do" in str(x).lower()
			for x in rejected.values()), str({k: err_text(v) for k, v in rejected.items() if not (isinstance(v, frappe.ValidationError)
			and "lý do" in str(v).lower())}))
		states = [frappe.db.get_value(DT, x, ["docstatus", REASON]) for x in (probe_draft, probe_paid, probe_made)]
		c.ok("F6 bị từ chối: đơn còn nguyên, 'Lý do hủy' trống", [s[0] for s in states] == [0, 1, 1] and not any(s[1] for s in states), str(states))

		wrong, by_reason = [], {r: set() for r in REASONS}
		for i, r in enumerate(MANUAL):
			note = "ZZTEST" if r == "Khác" else None
			draft = probe_draft if i == 0 else one("CA", P.create_draft_order, tea(A), "Take Away", mode_of_payment=A["mop_cash"],
				branch_name=A["branch"], price_list=A["price_list"])["invoice_name"]
			paid = probe_paid if i == 0 else sold(tea(A))
			one("CA", P.cancel_draft_order, draft, 0, r, note)
			one("MA", P.cancel_paid_order, paid, r, note)
			for key, name, source in ((f"draft_{i}", draft, OC.SOURCE_MANUAL), (f"paid_{i}", paid, OC.SOURCE_MANUAL_PAID)):
				o[key] = name
				by_reason[r].add(key)
				v = frappe.db.get_value(DT, name, ["docstatus", "custom_cancel_reason", REASON, FLAG, "custom_cancelled_at"], as_dict=True)
				if (v.docstatus, v.custom_cancel_reason, v[REASON], v[FLAG], v.custom_cancelled_at) != (2, OC.cancel_text(source, r, note), r, 0, None):
					wrong.append(f"{key} {r}: {v}")
		c.ok("F6 hủy nháp + 'Chưa làm' với đủ 3 lý do: đúng 'Lý do hủy', nhật ký giữ chữ đã chọn, không cờ 'Hủy sau pha chế'", not wrong, str(wrong[:3]))

		auto = {}
		for key, reason, source in (("auto_qr", OC.REASON_QR_EXPIRED, OC.SOURCE_AUTO_QR), ("auto_pos", OC.reason_pos_stale(), OC.source_auto_pos()),
				("legacy", None, None)):
			res, e = c.draft("CA", "A", items=tea(A))
			o[key] = res["invoice_name"]
			if source:
				OC.cancel_draft(o[key], reason, source)
			else:
				one("CA", P.cancel_draft_order, o[key])  # client cũ không gửi lý do
			auto[key] = frappe.db.get_value(DT, o[key], ["docstatus", REASON, "custom_cancel_reason"])
		frappe.db.commit()
		c.ok("F6 hủy tự động / client cũ không gửi lý do: 'Lý do hủy' trống, nhật ký như trước", all(v[0] == 2 and not v[1] and v[2] for v in auto.values()),
			str(auto))
		o["made2"] = probe_made
		for key, reason in (("waste1", "Pha nhầm"), ("waste2", "Khách không nhận"), ("waste3", "Khách đổi ý"), ("waste4", "Khác")):
			o[key] = sold(tea(A), "Đã làm")
			one("MA", P.cancel_prepared_order, o[key], reason, "ZZTEST", None, 1)
		frappe.db.commit()

		def give_back(name, qty):
			row = frappe.get_doc(DT, name).items[0].name
			ret = one("CA", RA.return_order, name, [{"row": row, "qty": qty}], "ZZTEST trả", frappe.generate_hash(length=24))["return_name"]
			frappe.db.commit()
			return ret

		o["part"] = sold(water(A))
		o["part_ret"] = give_back(o["part"], 1)
		o["full"] = sold(water(A))
		o["full_ret"] = give_back(o["full"], 2)
		o["b_todo"] = c.sell("CB", "B", done=False, items=tea(B))

		returns = {o["part_ret"], o["full_ret"]}
		ks_ret = [frappe.db.get_value(DT, n, KS) for n in returns]
		todo = listed(BOXES["Trạng thái pha chế"]["Chưa làm"][0])
		c.ok("F4 phiếu trả ghi 'Chưa làm' trong database nhưng lọc 'Chưa làm' không ra", ks_ret == ["Chưa làm", "Chưa làm"] and not (returns & todo)
			and o["todo"] in todo and not any(frappe.db.get_value(DT, n, "grand_total") < 0 for n in todo), str(ks_ret))

		in_a = f"pos_profile = {frappe.db.escape(A['pos_profile'])}"
		prof = ["pos_profile", "=", A["pos_profile"]]
		expect = {
			"Trạng thái pha chế": {"Chưa làm": {"todo", "auto_qr", "auto_pos", "legacy"}.union(*by_reason.values()), "Đã làm": {"made", "made2", "waste1", "waste2", "part"}, "Đã hoàn thành": {"done"}},
			"Trả hàng": {"Đã trả một phần": {"part"}, "Đã trả toàn bộ": {"full"}},
			"Lý do hủy": {r: by_reason[r] | {k for k, x in (("waste1", "Pha nhầm"), ("waste2", "Khách không nhận"), ("waste3", "Khách đổi ý"),
				("waste4", "Khác")) if x == r} for r in REASONS},
		}
		expect["Trạng thái pha chế"]["Đã làm"] |= {"waste3", "waste4"}
		for box, choices in BOXES.items():
			for label, (conds, where) in choices.items():
				got, got_a = listed(conds), listed([*conds, prof])
				named = {o[k] for k in expect[box][label]}
				c.ok(f"F2 {box} = {label}: {len(got)} đơn toàn site, {len(got_a)} đơn quán thử, khớp SQL + đúng đơn", got == sql(where)
					and got_a == sql(where, in_a) == named, f"thừa {got_a - named} thiếu {named - got_a}")

		bad, n = [], 0
		for combo in itertools.product(*[[None, *choices.items()] for choices in BOXES.values()], (None, ("Hủy sau pha chế", FLAGGED))):
			picked = [x for x in combo if x]
			if len(picked) < 2:
				continue
			n += 1
			if listed([f for _l, (conds, _w) in picked for f in conds]) != sql(*[w for _l, (_c, w) in picked]):
				bad.append(" + ".join(x[0] for x in picked))
		c.ok(f"F3 mọi tổ hợp 2-4 ô của 3 ô và 'Hủy sau pha chế' ({n} tổ hợp) khớp SQL", not bad, str(bad[:5]))
		c.ok("F3 'Đã làm' + 'Pha nhầm' + 'Hủy sau pha chế' ở quán thử -> đúng một đơn", listed([prof, *BOXES["Trạng thái pha chế"]["Đã làm"][0],
			*BOXES["Lý do hủy"]["Pha nhầm"][0], *FLAGGED[0]]) == {o["waste1"]})
		c.ok("F3 'Khách đổi ý' tách đúng theo 'Chưa làm' / 'Đã làm' / 'Hủy sau pha chế'",
			listed([prof, *BOXES["Lý do hủy"]["Khách đổi ý"][0], *BOXES["Trạng thái pha chế"]["Chưa làm"][0]]) == {o[k] for k in by_reason["Khách đổi ý"]}
			and listed([prof, *BOXES["Lý do hủy"]["Khách đổi ý"][0], *BOXES["Trạng thái pha chế"]["Đã làm"][0]]) == {o["waste3"]}
			== listed([prof, *BOXES["Lý do hủy"]["Khách đổi ý"][0], *FLAGGED[0]]))

		c.ok("F5 bỏ lọc -> đủ danh sách", listed([]) == sql())
		mine = listed([], "MA")
		c.ok("F5 quản lý A bỏ lọc: chỉ và đủ đơn quán A (gồm phiếu trả)", mine == sql(in_a) and o["b_todo"] not in mine and returns <= mine, str(len(mine)))
		wrong = [label for choices in BOXES.values() for label, (conds, where) in choices.items() if listed(conds, "MA") != sql(where, in_a)]
		c.ok("F5 quản lý A, từng lựa chọn: chỉ đơn quán A", not wrong, str(wrong))
	except Exception as e:  # noqa: BLE001
		frappe.db.rollback()
		if str(e).startswith("SKIP"):
			print(e)
		else:
			traceback.print_exc()
			c.ok("FX chạy hết kịch bản", False, err_text(e))
	finally:
		frappe.db.rollback()
		for user in c.users.values():
			for n in frappe.get_all("User Permission", filters={"user": user}, pluck="name"):
				frappe.delete_doc("User Permission", n, force=1, ignore_permissions=True)
		frappe.db.commit()
		c.cleanup()
	return c.summary()
