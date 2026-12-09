"""Retire version 0.1's Epicollect Entry DocType.

Version 0.1 stored its single form in Epicollect Entry, and sites upgraded from it kept syncing their first form
there. move_to_own_doctype() gives that form a generated DocType like every other form and moves its entries,
fields, comments, attachments, charts and reports over. retire() then deletes Epicollect Entry if it is empty, or
keeps it as a site DocType if rows are left (rows of no project on this site), so they stay readable.

The old table is handled with plain SQL: the DocType's code is no longer part of the app.
"""
import frappe
from frappe.model.rename_doc import rename_doc

from epicollect_sync import dashboards, fields, targets

LEGACY_DT = targets.LEGACY_DT
# (doctype, field holding a doctype name, field holding a document name): records that point at an entry
ENTRY_REFS = [
    ("Comment", "reference_doctype", "reference_name"),
    ("Communication", "reference_doctype", "reference_name"),
    ("Version", "ref_doctype", "docname"),
    ("File", "attached_to_doctype", "attached_to_name"),
    ("ToDo", "reference_type", "reference_name"),
    ("DocShare", "share_doctype", "share_name"),
    ("Tag Link", "document_type", "document_name"),
    ("Activity Log", "reference_doctype", "reference_name"),
]
# Reports and permissions made for Epicollect Entry; moved once all its entries have moved.
DOCTYPE_REFS = [("Report", "ref_doctype"), ("User Permission", "allow")]
COPY_PROPS = ("fieldname", "fieldtype", "label", "options", "precision", "read_only", "hidden", "in_list_view",
              "in_standard_filter", "description", "collapsible", "default", "length", "bold")


def _table_exists():
    return bool(_columns(LEGACY_DT))


def _columns(dt):
    return [c for (c,) in frappe.db.sql("""select column_name from information_schema.columns
        where table_schema = database() and table_name = %s order by ordinal_position""", f"tab{dt}")]


def _left():
    return frappe.db.sql(f"select count(*) from `tab{LEGACY_DT}`")[0][0] if _table_exists() else 0


def legacy_targets():
    return frappe.get_all(targets.TARGET, filters={"target_doctype": LEGACY_DT}, pluck="name")


def run():
    """Move every form still in Epicollect Entry, then retire it. Safe to run more than once."""
    for name in legacy_targets():
        move_to_own_doctype(frappe.get_doc(targets.TARGET, name))
        frappe.db.commit()
    result = retire()
    frappe.db.commit()
    return result


def move_to_own_doctype(t):
    """Give the target its own generated DocType and move its entries there. Returns the new DocType."""
    p = frappe.get_doc(targets.PROJECT, t.project)
    form = targets._ascii_words(t.form_name) or "Form 1"
    dt = targets.create_doctype(targets._doctype_name(f"{targets.prefix(p)} {form}", f"{targets.prefix(p)} Form 1"))
    _copy_fields(dt)
    fields.ensure_nullable(frappe._dict(name=t.name, target_doctype=dt))
    if _table_exists():
        _copy_rows(dt, p.name)

    # Child forms and branches link their entries to this form's entries.
    for child in frappe.get_all(targets.TARGET, filters={"parent_target": t.name}, pluck="target_doctype"):
        frappe.db.set_value("DocField", {"parent": child, "fieldname": "parent_entry"},
                            {"options": dt, "label": dt}, update_modified=False)
        frappe.clear_cache(doctype=child)
    t.db_set({"target_doctype": dt, "title_label": dt}, update_modified=False)
    _move_charts(LEGACY_DT, dt)
    _rename_branches(t, dt)
    if not _left():
        for doctype, field in DOCTYPE_REFS:
            frappe.db.set_value(doctype, {field: LEGACY_DT}, field, dt, update_modified=False)
        frappe.db.sql("""update `tabCustom Field` set options = %s
            where options = %s and fieldtype = 'Link' and dt != %s""", (dt, LEGACY_DT, LEGACY_DT))
    dashboards.ensure(p)
    dashboards.ensure_workspace()
    return dt


def _copy_fields(dt):
    """Every field of Epicollect Entry that the new DocType lacks, in the same order: the question fields and
    their typed columns (same names, so the target's field maps still apply), and any field added by hand."""
    have = {df.fieldname for df in frappe.get_meta(dt, cached=False).fields}
    new, prev = [], "answers_section"
    for df in frappe.get_meta(LEGACY_DT, cached=False).fields:
        if df.fieldname in have:
            continue
        new.append({**{k: df.get(k) for k in COPY_PROPS if df.get(k) not in (None, "", 0)}, "insert_after": prev})
        prev = df.fieldname
    if new:
        fields._create(dt, new)
    frappe.clear_cache(doctype=dt)


def _copy_rows(dt, project):
    old = set(_columns(LEGACY_DT))
    cols = ", ".join(f"`{c}`" for c in _columns(dt) if c in old and c != "project")
    where, args = "", [project]
    if "project" in old:  # a table from 0.1 has no project column: all its rows are this project's
        where, args = "where ifnull(`project`, '') in ('', %s)", [project, project]
    frappe.db.sql(f"insert into `tab{dt}` ({cols}, `project`) select {cols}, %s from `tab{LEGACY_DT}` {where}",
                  args)
    for ref_dt, dt_field, name_field in ENTRY_REFS:
        if frappe.db.table_exists(ref_dt):
            frappe.db.sql(f"""update `tab{ref_dt}` set `{dt_field}` = %s where `{dt_field}` = %s
                and `{name_field}` in (select name from `tab{dt}`)""", (dt, LEGACY_DT))
    frappe.db.sql(f"delete from `tab{LEGACY_DT}` where name in (select name from `tab{dt}`)")


def _rename_branches(t, dt):
    """Branch DocTypes were named after their form's DocType ("Epicollect Entry Livestock"); rename them to
    follow the new one. Frappe renames the table and updates links to them."""
    for b in frappe.get_all(targets.TARGET, filters={"parent_target": t.name, "kind": "Branch"},
                            fields=["name", "target_doctype"]):
        old = b.target_doctype
        if not old.startswith(LEGACY_DT + " ") or not frappe.db.get_value("DocType", old, "custom"):
            continue
        new = targets._doctype_name(dt + old[len(LEGACY_DT):], dt + " Branch")
        rename_doc("DocType", old, new, force=True, ignore_permissions=True, show_alert=False)
        frappe.db.set_value(targets.TARGET, b.name, {"target_doctype": new, "title_label": new},
                            update_modified=False)
        _move_charts(old, new)


def _move_charts(old, dt):
    """Charts and number cards on the old DocType now count the new one. Those the app made are renamed to
    match, so they keep their place (and any edits) on the project dashboard."""
    old_prefix = f"{old}: "
    for doctype, title_field in (("Dashboard Chart", "chart_name"), ("Number Card", "label")):
        for r in frappe.get_all(doctype, filters={"document_type": ["in", [old, dt]]},
                                fields=["name", "document_type", "filters_json", "dynamic_filters_json"]):
            if r.document_type == dt and not r.name.startswith(old_prefix):
                continue
            vals = {"document_type": dt}
            for k in ("filters_json", "dynamic_filters_json"):
                if r.get(k):
                    vals[k] = r[k].replace(frappe.as_json(old), frappe.as_json(dt))
            frappe.db.set_value(doctype, r.name, vals, update_modified=False)
            new = dashboards._name(dt, r.name[len(old_prefix):]) if r.name.startswith(old_prefix) else None
            if new and not frappe.db.exists(doctype, new):
                rename_doc(doctype, r.name, new, force=True, ignore_permissions=True, show_alert=False)
                frappe.db.set_value(doctype, new, title_field, new, update_modified=False)


def retire():
    """Delete Epicollect Entry once no form syncs into it and it is empty. With rows left, keep it as a site
    DocType: they stay readable, and Frappe doesn't remove it as orphaned once the app no longer ships it."""
    if not frappe.db.exists("DocType", LEGACY_DT):
        return "absent"
    if legacy_targets() or _left():
        frappe.db.set_value("DocType", LEGACY_DT, "custom", 1, update_modified=False)
        frappe.clear_cache(doctype=LEGACY_DT)
        return "kept"
    frappe.db.delete("Custom Field", {"dt": LEGACY_DT})
    frappe.db.delete("Property Setter", {"doc_type": LEGACY_DT})
    frappe.delete_doc("DocType", LEGACY_DT, force=True, ignore_permissions=True, ignore_missing=True)
    if _table_exists():
        frappe.db.sql_ddl(f"drop table `tab{LEGACY_DT}`")
    return "deleted"
