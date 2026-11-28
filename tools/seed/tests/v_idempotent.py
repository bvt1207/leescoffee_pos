"""Kiểm sau apply: dry-run lại stage 3 -> mọi bước created = 0, updated = 0 (không cờ --reset-staff-passwords)."""
from seed.run import main
from seed.tests._util import check


def run():
    res = main(mode="dry-run", stage="3")
    check(res["ok"], f"dry-run lỗi ở {res.get('failed_step')}")
    changed = {s: c for s, c in res["counts"].items() if c["created"] or c["updated"]}
    check(not changed, f"còn thay đổi: {changed}")
    print("PASS v_idempotent")
    return "PASS"
