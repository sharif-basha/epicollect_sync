"""Per-project dashboard: charts and number cards for each synced form and branch.

Created once per target and then left alone, so people can rearrange or edit them in the desk.
"""
import html
import json

import frappe

from epicollect_sync import targets


def _name(dt, what):
    return f"{dt[:100]}: {what}"


def _chart(dt, what, **kw):
    name = _name(dt, what)
    if not frappe.db.exists("Dashboard Chart", name):
        frappe.get_doc({"doctype": "Dashboard Chart", "chart_name": name, "document_type": dt, "is_public": 1,
                        "filters_json": json.dumps([[dt, "is_deleted", "=", 0, False]]), **kw}
                       ).insert(ignore_permissions=True)
    return name


def _card(dt, what, **kw):
    name = _name(dt, what)
    if not frappe.db.exists("Number Card", name):
        frappe.get_doc({"doctype": "Number Card", "label": name, "document_type": dt, "is_public": 1,
                        "function": "Count", "type": "Document Type", **kw}).insert(ignore_permissions=True)
    return name


def ensure(p):
    """Create the charts and cards for every target and a Dashboard named after the project."""
    charts, cards = [], []
    for t in targets.project_targets(p.name):
        dt = t.target_doctype
        active = [[dt, "is_deleted", "=", 0, False]]
        cards.append(_card(dt, "Entries", filters_json=json.dumps(active),
                           show_percentage_stats=1, stats_time_interval="Weekly"))
        cards.append(_card(dt, "Last 7 days", filters_json=json.dumps(active), dynamic_filters_json=json.dumps(
            [[dt, "uploaded_at", ">=", "frappe.datetime.add_days(frappe.datetime.now_date(), -7)"]])))
        charts.append(_chart(dt, "Entries per day", chart_type="Count", type="Line", based_on="uploaded_at",
                             timeseries=1, timespan="Last Quarter", time_interval="Daily"))
        if t.kind == "Form" and not t.parent_target:
            charts.append(_chart(dt, "Entries by collector", chart_type="Group By", type="Bar",
                                 group_by_type="Count", group_by_based_on="created_by", number_of_groups=15))
    name = f"Epicollect {p.name}"[:140]
    if frappe.db.exists("Dashboard", name):
        d = frappe.get_doc("Dashboard", name)
    else:
        d = frappe.get_doc({"doctype": "Dashboard", "dashboard_name": name})
    have_charts = {c.chart for c in d.charts}
    have_cards = {c.card for c in d.cards}
    for c in charts:
        if c not in have_charts:
            d.append("charts", {"chart": c, "width": "Full" if c.endswith("per day") else "Half"})
    for c in cards:
        if c not in have_cards:
            d.append("cards", {"card": c})
    d.flags.ignore_permissions = True
    d.save()
    return d.name


# ---------------------------------------------------------------- workspace shortcuts
WORKSPACE = "Epicollect"
BLOCK_PREFIX = "ecsync-"  # content blocks this app manages; everything else on the page is left alone
DASHBOARD_URL = "/app/dashboard-view/Epicollect "


def ensure_workspace():
    """Add a section per project to the Epicollect workspace, with a shortcut to every synced form and branch
    (showing its entry count) and to the project dashboard. Rebuilt from the current projects each time, so
    renamed or removed forms don't leave stale shortcuts; shortcuts and blocks added by people are kept.

    Written directly to the database rather than with Workspace.save(): saving needs the Workspace Manager
    role, which the user who started a sync may not have, and in developer mode it would write this site's
    forms into the app's workspace file."""
    if not frappe.db.exists("Workspace", WORKSPACE):
        return
    projects = frappe.get_all("Epicollect Project", fields=["name", "project_name"], order_by="creation asc")
    sections = [(p, targets.project_targets(p.name)) for p in projects]

    ws = frappe.get_doc("Workspace", WORKSPACE)
    blocks = json.loads(ws.content or "[]")
    # Shortcuts are ours if one of our blocks places them, even if their form or project no longer exists.
    ours = {b.get("data", {}).get("shortcut_name") for b in blocks if str(b.get("id", "")).startswith(BLOCK_PREFIX)}
    for s in ws.shortcuts:
        if s.label in ours:
            frappe.db.delete("Workspace Shortcut", {"name": s.name})
    labels = {s.label for s in ws.shortcuts if s.label not in ours}
    content = [b for b in blocks if not str(b.get("id", "")).startswith(BLOCK_PREFIX)]

    idx = len(ws.shortcuts) + 1
    for pi, (p, ts) in enumerate(sections):
        if not ts:
            continue
        # Frappe stores Data fields HTML-escaped already; unescape first so the heading isn't escaped twice.
        title = frappe.utils.escape_html(html.unescape(p.project_name or p.name))
        content.append({"id": f"{BLOCK_PREFIX}h{pi}", "type": "header",
                        "data": {"text": f'<span class="h4"><b>{title}</b></span>', "col": 12}})
        rows = [{"label": t.target_doctype, "type": "DocType", "link_to": t.target_doctype, "doc_view": "List",
                 "color": "Blue" if t.kind == "Form" else "Cyan", "stats_filter": json.dumps({"is_deleted": 0}),
                 "format": "{} entries"} for t in ts]
        rows.append({"label": f"Dashboard: {p.name}"[:140], "type": "URL", "url": f"{DASHBOARD_URL}{p.name}",
                     "color": "Grey"})
        for r in rows:
            label, n = r["label"], 2
            while label in labels:  # labels identify shortcuts in the page content, so they must be unique
                label, n = f"{r['label']} ({n})", n + 1
            labels.add(label)
            frappe.get_doc({"doctype": "Workspace Shortcut", "parent": WORKSPACE, "parenttype": "Workspace",
                            "parentfield": "shortcuts", "idx": idx, **r, "label": label}).db_insert()
            idx += 1
            content.append({"id": f"{BLOCK_PREFIX}{frappe.generate_hash(length=8)}", "type": "shortcut",
                            "data": {"shortcut_name": label, "col": 3}})
    frappe.db.set_value("Workspace", WORKSPACE, "content", json.dumps(content), update_modified=False)
    frappe.clear_document_cache("Workspace", WORKSPACE)
    frappe.cache.delete_key("bootinfo")
