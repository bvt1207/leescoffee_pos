"""Bước 21 (Giai đoạn 3): tùy chọn món mẫu (MYPOS Option Group) theo config.OPTION_GROUPS, nhận diện theo title.

Đã có nhóm cùng title: so cờ / giá trị / áp dụng, khác -> thay bằng cấu hình (bảng con thay toàn bộ). Nhiều nhóm cùng title -> lỗi.
rows (test): danh sách cấu hình cùng dạng config.OPTION_GROUPS.
"""
import frappe

from seed import config
from seed.common import SeedError, require

TITLE = "Tùy chọn món (MYPOS Option Group)"


def _want(g):
    values = [{"label": lb, "is_default": d, "extra_price": float(p), "sort_order": (i + 1) * 10, "enabled": 1}
              for i, (lb, d, p) in enumerate(g["values"])]
    targets = []
    for ttype, ref, exclude in g["targets"]:
        t = {"target_type": ttype, "exclude": exclude, "include_children": 1, "item_group": None, "item": None}
        t["item_group" if ttype == "Item Group" else "item"] = ref
        targets.append(t)
    head = {"selection_type": g["selection_type"], "required": g["required"], "enabled": 1,
            "sort_order": g["sort_order"], "legacy_field": g["legacy_field"]}
    return head, values, targets


def _norm_rows(rows, keys):
    return [tuple((k, (float(r.get(k) or 0) if k == "extra_price" else (r.get(k) or (0 if k in (
        "is_default", "exclude", "include_children", "enabled", "sort_order") else None)))) for k in keys) for r in rows]


def load(ctx, rep, rows=None):
    groups = config.OPTION_GROUPS if rows is None else rows
    vkeys = ("label", "is_default", "extra_price", "sort_order", "enabled")
    tkeys = ("target_type", "item_group", "item", "include_children", "exclude")
    for g in groups:
        head, values, targets = _want(g)
        for t in targets:
            require(ctx, t["target_type"], t["item_group"] or t["item"], f"Option '{g['title']}'")
        found = frappe.get_all("MYPOS Option Group", filters={"title": g["title"]}, pluck="name")
        if len(found) > 1:
            raise SeedError(f"Có {len(found)} MYPOS Option Group cùng title '{g['title']}': {found} -> xóa bớt tay")
        labels = [v["label"] + (f" +{v['extra_price']:,.0f}" if v["extra_price"] else "") for v in values]
        detail = (f"{g['selection_type']}, {'bắt buộc' if g['required'] else 'không bắt buộc'}, "
                  f"giá trị: {', '.join(labels)}")
        if not found:
            if ctx.apply:
                frappe.get_doc({"doctype": "MYPOS Option Group", "title": g["title"], **head,
                                "values": values, "targets": targets}).insert()
            rep.add("created", g["title"], detail)
            continue
        doc = frappe.get_doc("MYPOS Option Group", found[0])
        diff = [k for k, v in head.items() if (doc.get(k) if doc.get(k) is not None else 0) != v]
        if _norm_rows(doc.values, vkeys) != _norm_rows(values, vkeys):
            diff.append("values")
        if _norm_rows(doc.targets, tkeys) != _norm_rows(targets, tkeys):
            diff.append("targets")
        if not diff:
            rep.add("skipped", f"{g['title']} ({doc.name})")
            continue
        if ctx.apply:
            doc.update(head)
            doc.set("values", values)
            doc.set("targets", targets)
            doc.save()
        rep.add("updated", f"{g['title']} ({doc.name})", ", ".join(diff))
