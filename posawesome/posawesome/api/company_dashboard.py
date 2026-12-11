# Copyright (c) 2026, POS Awesome and contributors
# For license information, please see license.txt

"""Company-wide overview for the POS sidebar's Dashboard page.

BSP Admin / System Manager get every metric company-wide, with optional
Warehouse + date-range filtering -- unless they have Warehouse User
Permissions, in which case metrics and the warehouse filter are limited to
those showrooms. Everyone else gets the same metrics scoped to their own
data (own invoices/warehouses/employee/showroom account, per doctype -- see
each _collect_* helper), with date-range filtering only.
"""

import frappe
from frappe.utils import add_days, cint, flt, getdate, now_datetime, today

from posawesome.posawesome.api.fund_transfer import _list_filters as _fund_transfer_filters
from posawesome.posawesome.utils.warehouse_doc_permissions import (
    get_expanded_permitted_warehouses,
    get_warehouse_doc_status_counts,
    is_privileged_invoice_viewer,
)


# Stale-while-revalidate TTL for overview payloads (15 minutes).
DASHBOARD_CACHE_TTL = 900


def _apply_warehouse_scope(filters, doctype, warehouse_field, is_admin):
    """Append warehouse User Permission scope when the user is restricted.

    Privileged roles stay feature-complete (is_admin) but still cannot see
    outside their Warehouse User Permissions when those rows exist.
    Never materializes document names into ``name IN (…)``.
    """
    permitted = get_expanded_permitted_warehouses()
    if permitted is not None:
        if isinstance(filters, dict):
            filters[warehouse_field] = ["in", list(permitted) or [""]]
        else:
            filters.append([doctype, warehouse_field, "in", list(permitted) or [""]])
        return
    if is_admin:
        return
    # Non-privileged with no warehouse list: own docs only (indexed).
    if isinstance(filters, dict):
        filters["owner"] = frappe.session.user
    else:
        filters.append([doctype, "owner", "=", frappe.session.user])


def _dashboard_cache_key(company, start_date, end_date, warehouse, is_admin, user=None):
    """Stable Redis key. Admin/company-wide shares one key; own-scope is per user."""
    scope = "admin" if is_admin else "own"
    who = "shared" if is_admin else (user or frappe.session.user or "guest")
    wh = warehouse or "all"
    company = company or "none"
    return f"posawesome:company_dashboard:{company}:{start_date}:{end_date}:{wh}:{scope}:{who}"


def _read_dashboard_cache(key):
    try:
        return frappe.cache.get_value(key, expires=True)
    except Exception:
        frappe.log_error(title="Company Dashboard cache read failed")
        return None


def _write_dashboard_cache(key, payload):
    try:
        frappe.cache.set_value(key, payload, expires_in_sec=DASHBOARD_CACHE_TTL)
    except Exception:
        frappe.log_error(title="Company Dashboard cache write failed")


def _resolve_company(pos_profile):
    if pos_profile:
        company = frappe.db.get_value("POS Profile", pos_profile, "company")
        if company:
            return company
    return frappe.defaults.get_user_default("Company") or frappe.defaults.get_global_default(
        "Company"
    )


def _company_warehouses(company):
    if not company:
        return []
    return frappe.get_all(
        "Warehouse",
        filters={"company": company, "is_group": 0, "disabled": 0},
        pluck="name",
        limit_page_length=0,
    )


def _sum_invoice_doctype(doctype, company, start_date, end_date, warehouse, is_admin, is_return=0):
    filters = [
        [doctype, "docstatus", "=", 1],
        [doctype, "is_return", "=", is_return],
        [doctype, "posting_date", ">=", start_date],
        [doctype, "posting_date", "<=", end_date],
    ]
    if company:
        filters.append([doctype, "company", "=", company])
    if warehouse:
        filters.append([doctype, "set_warehouse", "=", warehouse])
    else:
        _apply_warehouse_scope(filters, doctype, "set_warehouse", is_admin)

    rows = frappe.get_list(
        doctype,
        filters=filters,
        fields=[
            {"SUM": "grand_total", "as": "total"},
            {"SUM": "outstanding_amount", "as": "due"},
            {"SUM": "discount_amount", "as": "discount"},
            {"COUNT": "name", "as": "count"},
        ],
        ignore_permissions=True,
    )
    row = rows[0] if rows else {}
    total = flt(row.get("total"))
    due = flt(row.get("due"))
    discount = flt(row.get("discount"))
    # Collection = total - due, not sum(paid_amount). paid_amount is only ever
    # populated for immediate/POS-style payment (is_pos/is_paid = 1 at submit
    # time) -- an invoice settled later via a separate Payment Entry leaves
    # paid_amount at 0 forever even though outstanding_amount correctly drops
    # as that payment gets reconciled. outstanding_amount is the one field
    # Frappe's accounting engine keeps correct regardless of *how* an invoice
    # was paid, so deriving collection from it is what keeps
    # total == collection + due true in every case.
    return {
        "total": total,
        "collection": total - due,
        "due": due,
        "discount": discount,
        "count": cint(row.get("count")),
    }


def _collect_sales(company, start_date, end_date, warehouse, is_admin):
    sales_invoice = _sum_invoice_doctype(
        "Sales Invoice", company, start_date, end_date, warehouse, is_admin
    )
    pos_invoice = _sum_invoice_doctype(
        "POS Invoice", company, start_date, end_date, warehouse, is_admin
    )
    return {
        "total": sales_invoice["total"] + pos_invoice["total"],
        "collection": sales_invoice["collection"] + pos_invoice["collection"],
        "due": sales_invoice["due"] + pos_invoice["due"],
        "discount": sales_invoice["discount"] + pos_invoice["discount"],
        "count": sales_invoice["count"] + pos_invoice["count"],
    }


def _collect_purchase(company, start_date, end_date, warehouse, is_admin):
    return _sum_invoice_doctype(
        "Purchase Invoice", company, start_date, end_date, warehouse, is_admin
    )


def _collect_sales_return(company, start_date, end_date, warehouse, is_admin):
    sales_invoice = _sum_invoice_doctype(
        "Sales Invoice", company, start_date, end_date, warehouse, is_admin, is_return=1
    )
    pos_invoice = _sum_invoice_doctype(
        "POS Invoice", company, start_date, end_date, warehouse, is_admin, is_return=1
    )
    # Return invoices carry negative grand_total (they're credit notes) --
    # abs() so the card reads as "how much was returned", a positive amount,
    # matching how every other total on this dashboard is displayed.
    return {
        "total": abs(sales_invoice["total"] + pos_invoice["total"]),
        "count": sales_invoice["count"] + pos_invoice["count"],
    }


def _collect_purchase_return(company, start_date, end_date, warehouse, is_admin):
    purchase_invoice = _sum_invoice_doctype(
        "Purchase Invoice", company, start_date, end_date, warehouse, is_admin, is_return=1
    )
    return {"total": abs(purchase_invoice["total"]), "count": purchase_invoice["count"]}


def _sum_weight(doctype, item_doctype, company, start_date, end_date, warehouse, is_admin):
    """Sum(item.qty * Item.custom_default_weigt_of_measure) for submitted,
    non-return rows of `doctype` in range -- the per-unit weight lives on the
    Item master, not the invoice row, hence the join."""
    conditions = [
        "main.docstatus = 1",
        "main.is_return = 0",
        "main.posting_date >= %(start_date)s",
        "main.posting_date <= %(end_date)s",
    ]
    values = {"start_date": start_date, "end_date": end_date}
    if company:
        conditions.append("main.company = %(company)s")
        values["company"] = company
    if warehouse:
        conditions.append("main.set_warehouse = %(warehouse)s")
        values["warehouse"] = warehouse
    else:
        permitted = get_expanded_permitted_warehouses()
        if permitted is not None:
            if not permitted:
                return 0.0
            conditions.append("main.set_warehouse in %(permitted_warehouses)s")
            values["permitted_warehouses"] = tuple(permitted)
        elif not is_admin:
            conditions.append("main.owner = %(owner)s")
            values["owner"] = frappe.session.user

    where_clause = " AND ".join(conditions)
    rows = frappe.db.sql(
        f"""
        SELECT SUM(item.qty * IFNULL(weight_item.custom_default_weigt_of_measure, 0)) as total_weight
        FROM `tab{item_doctype}` item
        INNER JOIN `tab{doctype}` main ON main.name = item.parent
        LEFT JOIN `tabItem` weight_item ON weight_item.name = item.item_code
        WHERE {where_clause}
        """,
        values,
        as_dict=True,
    )
    return flt(rows[0].total_weight) if rows else 0.0


def _collect_sales_weight(company, start_date, end_date, warehouse, is_admin):
    return _sum_weight(
        "Sales Invoice", "Sales Invoice Item", company, start_date, end_date, warehouse, is_admin
    ) + _sum_weight(
        "POS Invoice", "POS Invoice Item", company, start_date, end_date, warehouse, is_admin
    )


def _collect_purchase_weight(company, start_date, end_date, warehouse, is_admin):
    return _sum_weight(
        "Purchase Invoice", "Purchase Invoice Item", company, start_date, end_date, warehouse, is_admin
    )


def _collect_stock_qty(company, warehouse, is_admin):
    warehouses = _company_warehouses(company)
    if warehouse:
        warehouses = [w for w in warehouses if w == warehouse]
    else:
        permitted = get_expanded_permitted_warehouses()
        if permitted is not None:
            warehouses = [w for w in warehouses if w in permitted]
    if not warehouses:
        return 0.0

    rows = frappe.get_all(
        "Bin",
        filters={"warehouse": ["in", warehouses]},
        fields=[
            {"SUM": "actual_qty", "as": "total_qty"},
            {"SUM": "stock_value", "as": "stock_purchase_value"},
        ],
    )
    
    # For Stock Sells Value, we need Item's standard rate
    sells_value = 0.0
    if warehouses:
        res = frappe.db.sql("""
            SELECT SUM(bin.actual_qty * IFNULL(item.standard_rate, 0)) as sells_value
            FROM `tabBin` bin
            INNER JOIN `tabItem` item ON bin.item_code = item.name
            WHERE bin.warehouse IN %s
        """, (tuple(warehouses),), as_dict=1)
        if res and res[0].sells_value:
            sells_value = flt(res[0].sells_value)

    return {
        "qty": flt(rows[0].total_qty) if rows else 0.0,
        "purchase_value": flt(rows[0].stock_purchase_value) if rows else 0.0,
        "sells_value": sells_value
    }


def _collect_material_transfers(start_date, end_date, warehouse):
    status_counts = get_warehouse_doc_status_counts(
        "Material Transfer",
        "from_warehouse",
        "to_warehouse",
        "transfer_status",
        mine_only=0,
        date_field="transaction_date",
        from_date=start_date,
        to_date=end_date,
        warehouse=warehouse,
        include_cancelled=True,
        include_draft=True,
    )
    return {"status_counts": status_counts, "total": sum(status_counts.values())}


def _collect_requisitions(start_date, end_date, warehouse):
    status_counts = get_warehouse_doc_status_counts(
        "Requisition",
        "source_warehouse",
        "target_warehouse",
        "transfer_status",
        mine_only=0,
        date_field="transaction_date",
        from_date=start_date,
        to_date=end_date,
        warehouse=warehouse,
        include_cancelled=True,
        include_draft=True,
    )
    return {"status_counts": status_counts, "total": sum(status_counts.values())}


def _collect_production_plans(company, start_date, end_date, warehouse):
    """Admin-only -- mirrors production_plans.py's own status_counts block, but
    without its is_system_manager() throw (BSP Admin should see this too)."""
    doctype = "Production Plan"
    filters = [[doctype, "posting_date", ">=", start_date], [doctype, "posting_date", "<=", end_date]]
    if company:
        filters.append([doctype, "company", "=", company])
    if warehouse:
        filters.append([doctype, "for_warehouse", "=", warehouse])

    rows = frappe.get_list(
        doctype,
        filters=filters,
        fields=["workflow_state", {"COUNT": "name", "as": "count"}],
        group_by="workflow_state",
        ignore_permissions=True,
        limit_page_length=0,
    )
    status_counts = {row.workflow_state: row.count for row in rows}
    return {"status_counts": status_counts, "total": sum(status_counts.values())}


def _collect_expenses(company, start_date, end_date, warehouse, is_admin):
    doctype = "Expense Claim"
    filters = {
        "docstatus": 1,
        "posting_date": ["between", [start_date, end_date]],
    }
    if company:
        filters["company"] = company
    if warehouse:
        filters["custom_warehouse"] = warehouse
    else:
        permitted = get_expanded_permitted_warehouses()
        if permitted is not None:
            filters["custom_warehouse"] = ["in", list(permitted) or [""]]
    if not is_admin:
        employee = frappe.db.get_value(
            "Employee", {"user_id": frappe.session.user, "status": "Active"}, "name"
        )
        if not employee:
            return {"total": 0.0, "count": 0}
        filters["employee"] = employee

    rows = frappe.get_all(
        doctype,
        filters=filters,
        fields=[{"SUM": "grand_total", "as": "total"}, {"COUNT": "name", "as": "count"}],
    )
    row = rows[0] if rows else {}
    return {"total": flt(row.get("total")), "count": cint(row.get("count"))}


def _cash_balance_warehouses(company, warehouse, is_admin):
    """Warehouses whose tills feed Opening / Closing Balance on the dashboard."""
    if warehouse:
        return [warehouse]
    warehouses = _company_warehouses(company)
    permitted = get_expanded_permitted_warehouses()
    if permitted is not None:
        warehouses = [name for name in warehouses if name in permitted]
    return warehouses


def _sum_opening_balances(company, warehouses, as_of_date):
    """Sum Daily Cash Summary opening balances for the given warehouses.

    `get_opening_balances(company, None, date)` already returns every mapped
    warehouse; we only keep the ones in scope so a warehouse filter / non-admin
    scope matches the rest of the dashboard.
    """
    if not company or not warehouses:
        return 0.0
    from bsp_engineering.bsp_engineering.report.daily_cash_summary_report.daily_cash_summary_report import (
        get_opening_balances,
    )

    # One warehouse: pass it through so GL + formula paths stay warehouse-scoped.
    # Many warehouses: fetch company-wide once, then sum only the scoped set.
    if len(warehouses) == 1:
        balances = get_opening_balances(company, warehouses[0], as_of_date)
        return flt(balances.get(warehouses[0]))

    balances = get_opening_balances(company, None, as_of_date)
    return sum(flt(balances.get(name)) for name in warehouses)


def _collect_cash_balances(company, start_date, end_date, warehouse, is_admin):
    """Opening = till balance at start of start_date; Closing = till balance
    at end of end_date. Same helpers as Daily Cash Summary / Management Summary.
    """
    warehouses = _cash_balance_warehouses(company, warehouse, is_admin)
    opening = _sum_opening_balances(company, warehouses, start_date)
    # Opening of the day after end_date == closing of end_date.
    closing = _sum_opening_balances(company, warehouses, add_days(getdate(end_date), 1))
    return {"opening_balance": opening, "closing_balance": closing}


def _collect_deposits(company, start_date, end_date, warehouse, is_admin):
    doctype = "BSP Daily Deposit"
    filters = {
        "docstatus": 1,
        "posting_date": ["between", [start_date, end_date]],
    }
    if warehouse:
        filters["warehouse"] = warehouse
    else:
        permitted = get_expanded_permitted_warehouses()
        if permitted is not None:
            filters["warehouse"] = ["in", list(permitted) or [""]]
        elif company:
            filters["warehouse"] = ["in", _company_warehouses(company) or [""]]
    if not is_admin and "warehouse" not in filters:
        filters["user"] = frappe.session.user

    rows = frappe.get_all(
        doctype,
        filters=filters,
        fields=[{"SUM": "amount", "as": "total"}, {"COUNT": "name", "as": "count"}],
    )
    row = rows[0] if rows else {}
    return {"total": flt(row.get("total")), "count": cint(row.get("count"))}


def _fund_transfer_accounts_for_warehouse(warehouse):
    """Fund Transfers have no warehouse field of their own -- they're tracked
    against a POS Profile's change account (see _list_filters/paid_to below),
    so filtering "by warehouse" means: accounts belonging to POS Profiles
    whose default warehouse is the selected one."""
    accounts = frappe.get_all(
        "POS Profile",
        filters={"warehouse": warehouse, "disabled": 0},
        pluck="account_for_change_amount",
    )
    return [account for account in accounts if account]


def _collect_fund_transfers(company, start_date, end_date, warehouse):
    filters = _fund_transfer_filters()
    if company:
        filters["company"] = company
    filters["posting_date"] = ["between", [start_date, end_date]]
    if warehouse:
        # Only meaningful when the caller (admin) isn't already restricted to
        # their own showroom's account -- _fund_transfer_filters() only sets
        # paid_to for non-privileged users, and warehouse filtering is
        # admin-only on this dashboard, so this never overwrites that.
        filters["paid_to"] = ["in", _fund_transfer_accounts_for_warehouse(warehouse) or [""]]

    rows = frappe.get_all(
        "Payment Entry",
        filters=filters,
        fields=[{"SUM": "paid_amount", "as": "total"}, {"COUNT": "name", "as": "count"}],
    )
    row = rows[0] if rows else {}
    return {"total": flt(row.get("total")), "count": cint(row.get("count"))}


def _sum_top_items(
    doctype, item_doctype, company, start_date, end_date, warehouse, is_admin, limit, order_by="amount"
):
    conditions = [
        "main.docstatus = 1",
        "main.is_return = 0",
        "main.posting_date >= %(start_date)s",
        "main.posting_date <= %(end_date)s",
    ]
    values = {"start_date": start_date, "end_date": end_date, "limit": limit}
    if company:
        conditions.append("main.company = %(company)s")
        values["company"] = company
    if warehouse:
        conditions.append("main.set_warehouse = %(warehouse)s")
        values["warehouse"] = warehouse
    else:
        permitted = get_expanded_permitted_warehouses()
        if permitted is not None:
            if not permitted:
                return []
            conditions.append("main.set_warehouse in %(permitted_warehouses)s")
            values["permitted_warehouses"] = tuple(permitted)
        elif not is_admin:
            conditions.append("main.owner = %(owner)s")
            values["owner"] = frappe.session.user

    where_clause = " AND ".join(conditions)
    return frappe.db.sql(
        f"""
        SELECT item.item_code as item_code, item.item_name as item_name,
               SUM(item.amount) as amount, SUM(item.stock_qty) as qty,
               MAX(item.stock_uom) as uom
        FROM `tab{item_doctype}` item
        INNER JOIN `tab{doctype}` main ON main.name = item.parent
        WHERE {where_clause}
        GROUP BY item.item_code
        ORDER BY {"qty" if order_by == "qty" else "amount"} DESC
        LIMIT %(limit)s
        """,
        values,
        as_dict=True,
    )


def _collect_top_items(company, start_date, end_date, warehouse, is_admin, limit=5, order_by="amount"):
    """Top items ranked by sales amount (order_by="amount") or by quantity
    sold in the item's stock UOM (order_by="qty")."""
    merged = {}
    for doctype, item_doctype in (
        ("Sales Invoice", "Sales Invoice Item"),
        ("POS Invoice", "POS Invoice Item"),
    ):
        # Pull more than `limit` per doctype before merging, since an item
        # split across both doctypes could rank inside the top 5 only after
        # combining -- still capped, not exhaustive, which is fine for a
        # "Top 5" widget.
        rows = _sum_top_items(
            doctype, item_doctype, company, start_date, end_date, warehouse, is_admin, limit=200, order_by=order_by
        )
        for row in rows:
            entry = merged.setdefault(
                row.item_code,
                {"item_code": row.item_code, "item_name": row.item_name, "uom": row.uom, "amount": 0.0, "qty": 0.0},
            )
            entry["amount"] += flt(row.amount)
            entry["qty"] += flt(row.qty)

    key = "qty" if order_by == "qty" else "amount"
    return sorted(merged.values(), key=lambda r: r[key], reverse=True)[:limit]


def _collect_top_warehouses(company, start_date, end_date, is_admin, limit=5):
    """Always ranks across every warehouse the caller can see, regardless of
    the dashboard's Warehouse filter -- a single-warehouse selection would
    make a "best selling warehouse" ranking meaningless."""
    merged = {}
    for doctype in ("Sales Invoice", "POS Invoice"):
        filters = [
            [doctype, "docstatus", "=", 1],
            [doctype, "is_return", "=", 0],
            [doctype, "posting_date", ">=", start_date],
            [doctype, "posting_date", "<=", end_date],
        ]
        if company:
            filters.append([doctype, "company", "=", company])
        permitted = get_expanded_permitted_warehouses()
        if permitted is not None:
            if not permitted:
                continue
            filters.append([doctype, "set_warehouse", "in", list(permitted)])
        elif not is_admin:
            filters.append([doctype, "owner", "=", frappe.session.user])

        rows = frappe.get_list(
            doctype,
            filters=filters,
            fields=[
                "set_warehouse as warehouse",
                {"SUM": "grand_total", "as": "amount"},
                {"COUNT": "name", "as": "count"},
            ],
            group_by="set_warehouse",
            ignore_permissions=True,
            limit_page_length=0,
        )
        for row in rows:
            if not row.warehouse:
                continue
            entry = merged.setdefault(
                row.warehouse, {"warehouse": row.warehouse, "amount": 0.0, "count": 0}
            )
            entry["amount"] += flt(row.amount)
            entry["count"] += cint(row.count)

    top = sorted(merged.values(), key=lambda r: r["amount"], reverse=True)[:limit]
    if top:
        names = frappe.get_all(
            "Warehouse",
            filters={"name": ["in", [row["warehouse"] for row in top]]},
            fields=["name", "warehouse_name"],
        )
        name_map = {row.name: row.warehouse_name for row in names}
        for row in top:
            row["warehouse_name"] = name_map.get(row["warehouse"]) or row["warehouse"]
    return top


@frappe.whitelist()
def get_dashboard_warehouses(pos_profile=None):
    """Warehouse filter options for the dashboard (and list pages).

    Warehouse User Permissions always win — including for BSP Admin /
    System Manager — so a user with two showroom permissions only sees those
    two in the switcher/filter.
    """
    company = _resolve_company(pos_profile)
    if not company:
        return []
    warehouses = frappe.get_all(
        "Warehouse",
        filters={"company": company, "is_group": 0, "disabled": 0},
        fields=["name", "warehouse_name"],
        order_by="warehouse_name asc",
        limit_page_length=500,
    )
    permitted = get_expanded_permitted_warehouses()
    if permitted is not None:
        allowed = set(permitted)
        warehouses = [row for row in warehouses if row.name in allowed]
    return warehouses


def _build_company_dashboard(company, start_date, end_date, warehouse, is_admin):
    """Compute the full overview payload (no cache)."""
    currency = (
        frappe.get_cached_value("Company", company, "default_currency")
        if company
        else None
    ) or frappe.defaults.get_global_default("currency")

    sales = _collect_sales(company, start_date, end_date, warehouse, is_admin)
    purchase = _collect_purchase(company, start_date, end_date, warehouse, is_admin)
    expenses = _collect_expenses(company, start_date, end_date, warehouse, is_admin)
    deposits = _collect_deposits(company, start_date, end_date, warehouse, is_admin)
    cash_balances = _collect_cash_balances(company, start_date, end_date, warehouse, is_admin)

    return {
        "scope": "all" if is_admin else "own",
        "start_date": start_date,
        "end_date": end_date,
        "warehouse": warehouse,
        "currency": currency,
        "opening_balance": cash_balances["opening_balance"],
        "closing_balance": cash_balances["closing_balance"],
        "sales": sales,
        "purchase": purchase,
        "sales_return": _collect_sales_return(company, start_date, end_date, warehouse, is_admin),
        "purchase_return": _collect_purchase_return(company, start_date, end_date, warehouse, is_admin),
        "sales_weight": _collect_sales_weight(company, start_date, end_date, warehouse, is_admin),
        "purchase_weight": _collect_purchase_weight(company, start_date, end_date, warehouse, is_admin),
        "stock": _collect_stock_qty(company, warehouse, is_admin),
        "material_transfers": _collect_material_transfers(start_date, end_date, warehouse),
        "requisitions": _collect_requisitions(start_date, end_date, warehouse),
        "production_plans": (
            _collect_production_plans(company, start_date, end_date, warehouse)
            if is_admin
            else None
        ),
        "expenses": expenses,
        "deposits": deposits,
        "fund_transfers": _collect_fund_transfers(company, start_date, end_date, warehouse),
        "top_items": _collect_top_items(company, start_date, end_date, warehouse, is_admin),
        "top_items_by_qty": _collect_top_items(
            company, start_date, end_date, warehouse, is_admin, order_by="qty"
        ),
        "top_warehouses": _collect_top_warehouses(company, start_date, end_date, is_admin),
        "from_cache": False,
        "cached_at": now_datetime().isoformat(),
    }


@frappe.whitelist()
def get_company_dashboard(
    pos_profile=None,
    start_date=None,
    end_date=None,
    warehouse=None,
    refresh=0,
):
    """Company overview with Redis stale-while-revalidate.

    refresh=0 (default): return Redis cache when present (from_cache=true).
    refresh=1: recompute, overwrite cache, return live (from_cache=false).
    """
    company = _resolve_company(pos_profile)
    is_admin = is_privileged_invoice_viewer()

    start_date = start_date or today()
    end_date = end_date or today()
    # Non-privileged users never pick a warehouse filter. Privileged users
    # may — including when Warehouse User Permissions narrow their list.
    if not is_admin:
        warehouse = None
    elif warehouse:
        permitted = get_expanded_permitted_warehouses()
        if permitted is not None and warehouse not in permitted:
            warehouse = None

    force_refresh = cint(refresh)
    cache_key = _dashboard_cache_key(company, start_date, end_date, warehouse, is_admin)

    if not force_refresh:
        cached = _read_dashboard_cache(cache_key)
        if cached:
            payload = dict(cached)
            payload["from_cache"] = True
            return payload

    payload = _build_company_dashboard(company, start_date, end_date, warehouse, is_admin)
    _write_dashboard_cache(cache_key, dict(payload))
    return payload


def warm_company_dashboard_cache():
    """Scheduler: precompute today's company-wide (admin) dashboard per company.

    Keeps the default /overview open warm so the first paint of the day is a
    Redis hit instead of a cold multi-collector query.
    """
    companies = frappe.get_all(
        "POS Profile",
        filters={"disabled": 0},
        pluck="company",
    )
    day = today()
    warmed = 0
    for company in sorted({c for c in companies if c}):
        try:
            payload = _build_company_dashboard(company, day, day, None, True)
            key = _dashboard_cache_key(company, day, day, None, True)
            _write_dashboard_cache(key, dict(payload))
            warmed += 1
        except Exception:
            frappe.log_error(title=f"Company Dashboard warm failed for {company}")
    return warmed
