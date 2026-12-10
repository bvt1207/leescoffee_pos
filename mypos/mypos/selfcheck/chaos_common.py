"""Hạ tầng dùng chung cho bộ test "phá" hệ thống (selfcheck/chaos_*.py, 2026-12-09).

Không phải test: chỉ helper (giống stock_fixture.py, sepay_sign.py). Chỉ chạy trên site dev / quán thử.
- Quán thử: test_shop.zz_test_shop (tiền tố ZZTEST-), user tạm "zz.test.chaos.<key>@example.com" (test_shop "list" thấy được).
- Không gọi SePay thật: webhook giả ký HMAC bằng secret của Branch quán thử (sepay_sign.webhook_environ).
- Dọn trong finally: hủy phiếu đóng ca + Merge Log + Sales Invoice gộp (+ GL / SLE / PLE của chúng), drop quán thử, xóa user tạm.

Kết quả mỗi case: Ctx.ok(case, cond, extra) -> in PASS / FAIL; Ctx.note(...) -> in INFO (hành vi ghi nhận, không chấm).
"""

import json
import threading
import time
import traceback

import frappe
from frappe.utils import flt, now_datetime, nowdate

USER_PREFIX = "zz.test.chaos"
DEADLOCK = getattr(frappe, "QueryDeadlockError", None) or getattr(frappe.exceptions, "QueryDeadlockError", ())


class Ctx:
	def __init__(self, group):
		self.group = group
		self.results = []
		self.users = {}
		self.shops = {}
		self.closings = []
		self.extra_cleanup = []  # [(doctype, name)] xóa trước khi drop quán thử

	# ------------------------------------------------------------------ chấm điểm
	def ok(self, case, cond, extra=""):
		self.results.append((case, bool(cond)))
		print(f"{'PASS' if cond else 'FAIL'} {case}" + (f" {extra}" if extra else ""))
		return bool(cond)

	def note(self, case, text):
		print(f"INFO {case} {text}")

	def summary(self):
		fails = [c for c, r in self.results if not r]
		print(f"KẾT QUẢ {self.group}: {'PASS' if not fails else 'FAIL'} ({len(self.results) - len(fails)}/{len(self.results)})"
			+ (f" — lỗi: {' | '.join(fails)}" if fails else ""))
		return {"ok": not fails, "results": self.results}

	# ------------------------------------------------------------------ dữ liệu thử
	def shop(self, key, open_shift=False, stock=None, flags=None):
		from mypos.selfcheck.test_shop import zz_test_shop

		s = zz_test_shop("create", open_shift=open_shift, quiet=True)
		if not s.get("ok"):
			raise RuntimeError(f"SKIP: {s.get('reason')}")
		self.shops[key] = s
		if stock or flags:
			from mypos.selfcheck.stock_fixture import zz_stock_fixture

			s["fixture"] = zz_stock_fixture(s, stock=stock, flags=flags)
		from frappe.utils.password import get_decrypted_password

		s["secret"] = get_decrypted_password("Branch", s["branch"], "sepay_webhook_secret", raise_exception=False)
		return s

	def mkuser(self, key, roles, shop_keys=(), user_type="System User", default=1):
		email = f"{USER_PREFIX}.{key.lower()}@example.com"
		self.delete_user(email)
		u = frappe.get_doc({"doctype": "User", "email": email, "first_name": f"ZZTEST CHAOS {key}", "send_welcome_email": 0,
			"enabled": 1, "user_type": user_type, "roles": [{"role": r} for r in roles]})
		u.flags.no_welcome_mail = True
		u.insert(ignore_permissions=True)
		self.users[key] = email
		for i, sk in enumerate(shop_keys):
			prof = frappe.get_doc("POS Profile", self.shops[sk]["pos_profile"])
			prof.append("applicable_for_users", {"user": email, "default": default if i == 0 else 0})
			prof.flags.mypos_allow_shared_branch = True
			prof.save(ignore_permissions=True)
		frappe.db.commit()
		return email

	def uid(self, key):
		return self.users.get(key, key)

	def delete_user(self, email):
		for _attempt in range(3):
			try:
				frappe.db.commit()
				for dt, field in (("Contact", "email_id"), ("Notification Log", "for_user")):
					for n in frappe.get_all(dt, filters={field: email}, pluck="name"):
						frappe.delete_doc(dt, n, force=1, ignore_permissions=True)
				for pu in frappe.get_all("POS Profile User", filters={"user": email}, fields=["name"]):
					frappe.db.delete("POS Profile User", {"name": pu.name})
				if frappe.db.exists("User", email):
					frappe.clear_cache(user=email)
					frappe.delete_doc("User", email, force=1, ignore_permissions=True)
				frappe.db.commit()
				return
			except DEADLOCK:
				frappe.db.rollback()
				time.sleep(1)
			except Exception as e:  # noqa: BLE001
				frappe.db.rollback()
				print(f"WARN: không xóa được user {email}: {type(e).__name__}: {str(e)[:150]}")
				return

	# ------------------------------------------------------------------ gọi dưới user
	def as_user(self, key, fn, *args, **kw):
		"""-> (kết quả | None, lỗi | None). Thành công -> commit; lỗi -> rollback."""
		frappe.set_user(self.uid(key))
		try:
			res = fn(*args, **kw)
			frappe.db.commit()
			return res, None
		except Exception as e:  # noqa: BLE001
			e.chaos_tb = frappe.get_traceback()
			frappe.db.rollback()
			frappe.clear_messages()
			return None, e
		finally:
			frappe.set_user("Administrator")

	def call_api(self, key, cmd, args=None, http_method="POST"):
		"""Gọi như HTTP thật: frappe.handler.execute_cmd (kiểm whitelist / allow_guest / methods + làm sạch form_dict của Guest).

		-> (kết quả | None, lỗi | None). Lỗi -> rollback."""
		from werkzeug.test import EnvironBuilder
		from werkzeug.wrappers import Request

		from frappe.handler import execute_cmd

		old_req, old_fd = getattr(frappe.local, "request", None), frappe.local.form_dict
		old_resp = frappe.local.response
		frappe.local.request = Request(EnvironBuilder(method=http_method, path=f"/api/method/{cmd}").get_environ())
		frappe.local.request_ip = "127.0.0.9"
		# set_user reset form_dict -> đặt user TRƯỚC.
		frappe.set_user("Guest" if key == "Guest" else self.uid(key))
		frappe.local.form_dict = frappe._dict({k: (frappe.as_json(v, indent=None) if isinstance(v, (list, dict)) else v)
			for k, v in (args or {}).items()})
		frappe.local.response = frappe._dict()
		try:
			res = execute_cmd(cmd)
			frappe.db.commit()
			return res, None
		except Exception as e:  # noqa: BLE001
			e.chaos_tb = frappe.get_traceback()
			frappe.db.rollback()
			frappe.clear_messages()
			return None, e
		finally:
			frappe.set_user("Administrator")
			frappe.local.request = old_req
			frappe.local.form_dict = old_fd
			frappe.local.response = old_resp

	# ------------------------------------------------------------------ nghiệp vụ
	def open_shift(self, key, shop_key, start=None):
		s = self.shops[shop_key]

		def _f():
			doc = frappe.get_doc({"doctype": "POS Opening Entry", "pos_profile": s["pos_profile"], "company": s["company"],
				"user": self.uid(key), "period_start_date": start or now_datetime(), "posting_date": nowdate(),
				"balance_details": [{"mode_of_payment": m, "opening_amount": 0} for m in (s["mop_cash"], s["mop_bank"])]})
			doc.insert()
			doc.submit()
			return doc.name

		return self.as_user(key, _f)

	def draft(self, key, shop_key, items=None, order_type="Take Away", **kw):
		from mypos.mypos.api import pos_api as P

		s = self.shops[shop_key]
		items = items or [{"item_code": s["item"], "qty": 1, "options": []}]
		kw.setdefault("price_list", s["price_list"])
		kw.setdefault("branch_name", s["branch"])
		return self.as_user(key, P.create_draft_order, items, order_type, **kw)

	def pay_cash(self, key, name):
		from mypos.mypos.api import pos_api as P

		return self.as_user(key, P.pay_cash, name)

	def sell(self, key, shop_key, done=True, **kw):
		"""Tạo + thu tiền mặt (+ đẩy pha chế tới Đã hoàn thành nếu done). Lỗi -> raise."""
		from mypos.mypos.api import pos_api as P

		res, err = self.draft(key, shop_key, **kw)
		if err:
			raise err
		name = res["invoice_name"]
		_r, err = self.pay_cash(key, name)
		if err:
			raise err
		if done:
			self.finish_kitchen(name)
		return name

	def finish_kitchen(self, name):
		"""Đưa đơn đã thanh toán tới "Đã hoàn thành" (dưới Administrator = quản lý, đúng từng bước)."""
		from mypos.mypos.api import pos_api as P

		for status in ("Đã làm", "Đã hoàn thành"):
			cur = frappe.db.get_value("POS Invoice", name, "custom_kitchen_status") or "Chưa làm"
			if cur not in P.KITCHEN_FLOW or P.KITCHEN_FLOW.index(cur) >= P.KITCHEN_FLOW.index(status):
				continue
			try:
				P.set_kitchen_status(name, status)
				frappe.db.commit()
			except Exception as e:  # noqa: BLE001
				frappe.db.rollback()
				frappe.clear_messages()
				print(f"  (finish_kitchen {name} -> {status}: {type(e).__name__}: {str(e)[:120]})")
				return

	def close(self, key, opening):
		from erpnext.accounts.doctype.pos_closing_entry.pos_closing_entry import make_closing_entry_from_opening

		def _f():
			ce = make_closing_entry_from_opening(frappe.get_doc("POS Opening Entry", opening))
			ce.insert()
			ce.submit()
			return ce.name

		res, err = self.as_user(key, _f)
		if res:
			self.closings.append(res)
		return res, err

	def qr_for(self, shop_key):
		s = self.shops[shop_key]
		if s.get("qr_token"):
			return s["qr_token"]
		doc = frappe.get_doc({"doctype": "MYPOS Order QR", "branch": s["branch"], "enabled": 1})
		for f, v in (("title", f"{s['tag']} QR"), ("qr_name", f"{s['tag']} QR")):
			if doc.meta.has_field(f):
				doc.set(f, v)
		doc.insert(ignore_permissions=True)
		frappe.db.commit()
		s["qr_name"], s["qr_token"] = doc.name, doc.token
		return doc.token

	def guest_login(self, shop_key, mobile, name="ZZTEST CHAOS Khach"):
		from mypos.mypos.api import customer_order_api as Q

		frappe.set_user("Guest")
		frappe.local.request_ip = f"10.9.{hash(mobile) % 250}.{hash(name) % 250}"
		try:
			res = Q.login(self.qr_for(shop_key), mobile, name)
			frappe.db.commit()
			return res["session_token"]
		finally:
			frappe.set_user("Administrator")

	def guest(self, fn, *args, ip=None, **kw):
		frappe.set_user("Guest")
		frappe.local.request_ip = ip or "10.8.0.1"
		try:
			res = fn(*args, **kw)
			frappe.db.commit()
			return res, None
		except Exception as e:  # noqa: BLE001
			e.chaos_tb = frappe.get_traceback()
			frappe.db.rollback()
			frappe.clear_messages()
			return None, e
		finally:
			frappe.set_user("Administrator")

	def clear_rate_limits(self):
		try:
			for k in frappe.cache.get_keys("mypos_rl:"):
				frappe.cache.delete_value(k.decode() if isinstance(k, bytes) else k, make_keys=False)
		except Exception:  # noqa: BLE001
			pass

	# ------------------------------------------------------------------ webhook SePay giả
	def webhook(self, payload=None, secret=None, **kw):
		"""Gọi sepay.sepay_webhook() dưới Guest với request ký HMAC (sepay_sign). -> (kết quả, lỗi)."""
		from werkzeug.wrappers import Request

		from mypos.mypos.doctype.sepay import sepay as S
		from mypos.selfcheck.sepay_sign import webhook_environ

		old_req, old_fd = getattr(frappe.local, "request", None), frappe.local.form_dict
		frappe.local.request = Request(webhook_environ(payload, secret, **kw))
		frappe.local.request_ip = "127.0.0.8"
		frappe.set_user("Guest")
		try:
			res = S.sepay_webhook()
			frappe.db.commit()
			return res, None
		except Exception as e:  # noqa: BLE001
			e.chaos_tb = frappe.get_traceback()
			frappe.db.rollback()
			frappe.clear_messages()
			return None, e
		finally:
			frappe.set_user("Administrator")
			frappe.local.request = old_req
			frappe.local.form_dict = old_fd

	def qr_draft(self, key, shop_key, items=None):
		"""Đơn nháp tại quầy + sinh VietQR (payment_code). -> (tên, payment_code, số tiền)."""
		from mypos.mypos.api import pos_api as P

		res, err = self.draft(key, shop_key, items=items)
		if err:
			raise err
		name = res["invoice_name"]
		qr, err = self.as_user(key, P.generate_qr, name)
		if err:
			raise err
		r = frappe.db.get_value("POS Invoice", name, ["rounded_total", "grand_total"], as_dict=True)
		return name, qr["payment_code"], flt(r.rounded_total or r.grand_total)

	# ------------------------------------------------------------------ song song
	def parallel(self, jobs, timeout=90):
		"""jobs: [(nhãn, user_key | "Guest", hàm(ctx) không tham số)] chạy đồng thời, mỗi job một kết nối DB riêng, cùng xuất phát
		(Barrier). Mỗi job tự commit khi xong. -> {nhãn: ("ok", kết quả) | ("err", lỗi) | ("setup", lỗi)}."""
		site, sites_path = frappe.local.site, frappe.local.sites_path
		frappe.db.commit()
		barrier = threading.Barrier(len(jobs))
		out = {}

		def worker(label, key, fn):
			try:
				frappe.init(site=site, sites_path=sites_path)
				frappe.connect()
				frappe.set_user("Guest" if key == "Guest" else self.uid(key))
				frappe.local.request_ip = "127.0.0.7"
			except Exception as e:  # noqa: BLE001
				out[label] = ("setup", e)
				try:
					barrier.abort()
				except Exception:  # noqa: BLE001
					pass
				return
			try:
				try:
					barrier.wait(30)
				except threading.BrokenBarrierError:
					pass
				res = fn()
				frappe.db.commit()
				out[label] = ("ok", res)
			except Exception as e:  # noqa: BLE001
				e.chaos_tb = traceback.format_exc()
				try:
					frappe.db.rollback()
				except Exception:  # noqa: BLE001
					pass
				out[label] = ("err", e)
			finally:
				try:
					frappe.destroy()
				except Exception:  # noqa: BLE001
					pass

		threads = [threading.Thread(target=worker, args=job) for job in jobs]
		for t in threads:
			t.start()
		for t in threads:
			t.join(timeout)
		frappe.db.rollback()  # snapshot mới cho kết nối chính
		return out

	# ------------------------------------------------------------------ toàn vẹn
	def integrity(self, label, shop_keys, allow_drafts=()):
		"""Sau mỗi nhóm: không nháp rác, thanh toán = tổng, ≤ 1 ca mở / profile, GL cân, sổ kho khớp số bán (đơn đã gộp)."""
		profiles = [self.shops[k]["pos_profile"] for k in shop_keys if k in self.shops]
		if not profiles:
			return
		drafts = [n for n in frappe.get_all("POS Invoice", filters={"pos_profile": ["in", profiles], "docstatus": 0}, pluck="name")
			if n not in allow_drafts]
		self.ok(f"{label} toàn vẹn: không còn đơn nháp rác", not drafts, str(drafts[:10]))
		bad_pay = []
		for inv in frappe.get_all("POS Invoice", filters={"pos_profile": ["in", profiles], "docstatus": 1},
				fields=["name", "rounded_total", "grand_total", "paid_amount", "change_amount", "is_return"]):
			paid = flt(sum(flt(p) for p in frappe.get_all("Sales Invoice Payment",
				filters={"parent": inv.name, "parenttype": "POS Invoice"}, pluck="amount")))
			due = flt(inv.rounded_total or inv.grand_total)
			if abs(paid - due) > 0.5 and not (inv.change_amount and paid > due):
				bad_pay.append(f"{inv.name}: trả {paid} ≠ phải {due}")
		self.ok(f"{label} toàn vẹn: tổng thanh toán = tổng đơn", not bad_pay, str(bad_pay[:5]))
		multi = frappe.db.sql("""select pos_profile, count(*) c from `tabPOS Opening Entry`
			where docstatus = 1 and status = 'Open' and pos_profile in %s group by pos_profile having c > 1""", (profiles,))
		self.ok(f"{label} toàn vẹn: mỗi profile tối đa 1 ca mở", not multi, str(multi))
		sis = set()
		for ce in self.closings:
			for lg in frappe.get_all("POS Invoice Merge Log", filters={"pos_closing_entry": ce},
					fields=["consolidated_invoice", "consolidated_credit_note"]):
				sis.update(x for x in (lg.consolidated_invoice, lg.consolidated_credit_note) if x)
		unbalanced = []
		for si in sis:
			d, c = frappe.db.sql("""select coalesce(sum(debit),0), coalesce(sum(credit),0) from `tabGL Entry`
				where voucher_type='Sales Invoice' and voucher_no=%s and is_cancelled=0""", si)[0]
			if abs(flt(d) - flt(c)) > 0.01:
				unbalanced.append(f"{si}: nợ {d} có {c}")
		self.ok(f"{label} toàn vẹn: GL Entry cân ({len(sis)} hóa đơn gộp)", not unbalanced, str(unbalanced))
		stock_bad = []
		for si in sis:
			for it in frappe.get_all("Sales Invoice Item", filters={"parent": si}, fields=["item_code", "stock_qty", "qty"]):
				if not frappe.db.get_value("Item", it.item_code, "is_stock_item"):
					continue
				sle = flt(frappe.db.sql("""select coalesce(sum(actual_qty),0) from `tabStock Ledger Entry` where voucher_type='Sales Invoice'
					and voucher_no=%s and item_code=%s and is_cancelled=0""", (si, it.item_code))[0][0])
				sold = flt(sum(flt(x.stock_qty or x.qty) for x in frappe.get_all("Sales Invoice Item",
					filters={"parent": si, "item_code": it.item_code}, fields=["stock_qty", "qty"])))
				if abs(sle + sold) > 0.001:
					stock_bad.append(f"{si}/{it.item_code}: sổ kho {sle} vs bán {sold}")
		self.ok(f"{label} toàn vẹn: Stock Ledger khớp số bán (món tồn kho)", not stock_bad, str(sorted(set(stock_bad))[:5]))

	# ------------------------------------------------------------------ dọn
	def cleanup(self, tags=None):
		"""tags: dọn thêm quán thử ZZTEST-* còn sót từ lần chạy trước (dựng lại self.shops tối thiểu)."""
		for t in tags or []:
			self.shops.setdefault(t, {"tag": t, "pos_profile": t})
		from mypos.selfcheck.stock_fixture import zz_stock_fixture
		from mypos.selfcheck.test_shop import zz_test_shop

		frappe.set_user("Administrator")
		try:
			frappe.db.rollback()
		except Exception:  # noqa: BLE001
			pass
		# Mọi phiếu đóng ca của profile thử (kể cả phiếu tạo ngoài self.closings).
		profiles = [s["pos_profile"] for s in self.shops.values()]
		# ERPNext không cho hủy phiếu đóng ca khi profile đang có ca Open -> đánh dấu ca Open của profile THỬ là đã hủy trước.
		def retire_open_shifts():
			# Hủy phiếu đóng ca làm ERPNext mở lại ca của nó -> gọi trước MỖI lần hủy.
			if not profiles:
				return
			for op in frappe.get_all("POS Opening Entry", filters={"pos_profile": ["in", profiles], "status": "Open", "docstatus": 1},
					pluck="name"):
				frappe.db.set_value("POS Opening Entry", op, {"docstatus": 2, "status": "Cancelled"}, update_modified=False)
				frappe.db.set_value("POS Opening Entry Detail", {"parent": op}, "docstatus", 2, update_modified=False)
			frappe.db.commit()

		retire_open_shifts()
		ces = set(self.closings)
		if profiles:
			ces |= set(frappe.get_all("POS Closing Entry", filters={"pos_profile": ["in", profiles]}, pluck="name"))
		ces = sorted(ces, key=lambda n: str(frappe.db.get_value("POS Closing Entry", n, "creation") or ""), reverse=True)
		for ce_name in ces:
			for _attempt in range(3):
				try:
					retire_open_shifts()
					logs = frappe.get_all("POS Invoice Merge Log", filters={"pos_closing_entry": ce_name},
						fields=["name", "consolidated_invoice", "consolidated_credit_note"])
					c = frappe.get_doc("POS Closing Entry", ce_name)
					if c.docstatus == 1:
						c.flags.ignore_permissions = True
						c.cancel()
					for lg in logs:
						sis = [si for si in (lg.consolidated_invoice, lg.consolidated_credit_note) if si and frappe.db.exists("Sales Invoice", si)]
						for si in sis:
							if frappe.db.get_value("Sales Invoice", si, "docstatus") == 1:
								frappe.get_doc("Sales Invoice", si).cancel()
							for ledger in ("GL Entry", "Payment Ledger Entry", "Stock Ledger Entry"):
								frappe.db.delete(ledger, {"voucher_type": "Sales Invoice", "voucher_no": si})
						if frappe.db.exists("POS Invoice Merge Log", lg.name):
							if frappe.db.get_value("POS Invoice Merge Log", lg.name, "docstatus") == 1:
								frappe.get_doc("POS Invoice Merge Log", lg.name).cancel()
							frappe.delete_doc("POS Invoice Merge Log", lg.name, force=1, ignore_permissions=True)
						for si in sis:
							frappe.delete_doc("Sales Invoice", si, force=1, ignore_permissions=True)
					frappe.delete_doc("POS Closing Entry", ce_name, force=1, ignore_permissions=True)
					frappe.db.commit()
					break
				except DEADLOCK:
					frappe.db.rollback()
					time.sleep(1)
				except Exception as ex:  # noqa: BLE001
					frappe.db.rollback()
					print(f"WARN chưa dọn được phiếu đóng ca {ce_name}: {str(ex)[:200]}")
					break
		for dt, name in self.extra_cleanup:
			try:
				if frappe.db.exists(dt, name):
					frappe.delete_doc(dt, name, force=1, ignore_permissions=True)
					frappe.db.commit()
			except Exception as ex:  # noqa: BLE001
				frappe.db.rollback()
				print(f"WARN không xóa được {dt} {name}: {str(ex)[:150]}")
		for s in self.shops.values():
			try:
				zz_test_shop("drop", s["tag"], quiet=False)
				if s.get("fixture"):
					zz_stock_fixture(s, "drop")
			except Exception as ex:  # noqa: BLE001
				print(f"WARN drop {s['tag']}: {str(ex)[:200]}")
		for email in list(self.users.values()):
			self.delete_user(email)
		# Khách tạo qua /order (login) có tên ZZTEST CHAOS ...
		for n in frappe.get_all("Customer", filters={"customer_name": ["like", "ZZTEST CHAOS%"]}, pluck="name"):
			try:
				for lpe in frappe.get_all("Loyalty Point Entry", filters={"customer": n}, pluck="name"):
					frappe.delete_doc("Loyalty Point Entry", lpe, force=1, ignore_permissions=True)
				frappe.delete_doc("Customer", n, force=1, ignore_permissions=True)
				frappe.db.commit()
			except Exception as ex:  # noqa: BLE001
				frappe.db.rollback()
				print(f"WARN không xóa được Customer {n}: {str(ex)[:150]}")
		self.clear_rate_limits()
		left = frappe.get_all("User", filters={"name": ["like", USER_PREFIX + ".%"]}, pluck="name")
		if left:
			print(f"WARN còn user tạm: {left}")


def err_text(err):
	return f"{type(err).__name__}: {str(err)[:200]}" if err else "KHÔNG lỗi"


def is_denied(err):
	"""Lỗi do chặn quyền / phạm vi (không phải lỗi nghiệp vụ khác)."""
	return isinstance(err, (frappe.PermissionError, frappe.DoesNotExistError))


def chaos_cleanup_leftovers():
	"""Dọn dữ liệu thử chaos còn sót (quán ZZTEST-* có phiếu đóng ca / ca mở, user zz.test.chaos.*, Customer ZZTEST CHAOS*).

	    bench --site <site> execute mypos.selfcheck.chaos_common.chaos_cleanup_leftovers
	"""
	frappe.set_user("Administrator")
	tags = set(frappe.get_all("Branch", filters={"name": ["like", "ZZTEST-%"]}, pluck="name"))
	for dt in ("POS Closing Entry", "POS Opening Entry", "POS Invoice"):
		tags |= set(frappe.get_all(dt, filters={"pos_profile": ["like", "ZZTEST-%"]}, pluck="pos_profile", distinct=True))
	tags = sorted(tags)
	c = Ctx("dọn")
	for email in frappe.get_all("User", filters={"name": ["like", USER_PREFIX + ".%"]}, pluck="name"):
		c.users[email] = email
	c.cleanup(tags)
	# Phiếu ca / đóng ca mồ côi (POS Profile thử đã bị xóa, không hủy được qua ERPNext) và KHÔNG có Merge Log: xóa thẳng.
	for dt in ("POS Closing Entry", "POS Opening Entry"):
		for row in frappe.get_all(dt, filters={"pos_profile": ["like", "ZZTEST-%"]}, fields=["name", "pos_profile"]):
			if frappe.db.exists("POS Profile", row.pos_profile):
				continue
			if dt == "POS Closing Entry":
				for lg in frappe.get_all("POS Invoice Merge Log", filters={"pos_closing_entry": row.name},
						fields=["name", "consolidated_invoice", "consolidated_credit_note"]):
					for si in (lg.consolidated_invoice, lg.consolidated_credit_note):
						if si and frappe.db.exists("Sales Invoice", si):
							for ledger in ("GL Entry", "Payment Ledger Entry", "Stock Ledger Entry"):
								frappe.db.delete(ledger, {"voucher_type": "Sales Invoice", "voucher_no": si})
							frappe.db.set_value("Sales Invoice", si, "docstatus", 2, update_modified=False)
							frappe.delete_doc("Sales Invoice", si, force=1, ignore_permissions=True)
					frappe.db.set_value("POS Invoice Merge Log", lg.name, "docstatus", 2, update_modified=False)
					frappe.delete_doc("POS Invoice Merge Log", lg.name, force=1, ignore_permissions=True)
			frappe.db.set_value(dt, row.name, "docstatus", 2, update_modified=False)
			frappe.delete_doc(dt, row.name, force=1, ignore_permissions=True)
			frappe.db.commit()
			print(f"Đã xóa {dt} mồ côi {row.name}")
	for inv in frappe.get_all("POS Invoice", filters={"pos_profile": ["like", "ZZTEST-%"]}, fields=["name", "pos_profile"]):
		if frappe.db.exists("POS Profile", inv.pos_profile):
			continue
		frappe.db.set_value("POS Invoice", inv.name, "docstatus", 2, update_modified=False)
		frappe.delete_doc("POS Invoice", inv.name, force=1, ignore_permissions=True)
		frappe.db.commit()
		print(f"Đã xóa POS Invoice mồ côi {inv.name}")
	from mypos.selfcheck.test_shop import zz_test_shop

	return zz_test_shop("list")
