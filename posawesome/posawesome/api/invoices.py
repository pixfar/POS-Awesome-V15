# Copyright (c) 2020, Youssef Restom and contributors
# For license information, please see license.txt

"""Public invoice API facade backed by `invoice_processing` modules."""

import frappe
import time
from frappe.utils import cint, flt
from posawesome.posawesome.utils.invoice_warehouse import get_stock_item_flags
from erpnext.selling.doctype.sales_order.sales_order import make_sales_invoice
from posawesome.posawesome.api.invoice_processing.utils import (
    _get_return_validity_settings,
    _build_invoice_remarks,
    _set_return_valid_upto,
    _validate_return_window,
    get_latest_rate,
    get_price_list_currency,
    get_available_currencies,
)
from posawesome.posawesome.api.invoice_processing.stock import (
    _strip_client_freebies_from_payload,
    _validate_stock_on_invoice,
    _apply_item_name_overrides,
    _deduplicate_free_items,
    _merge_duplicate_taxes,
    _auto_set_return_batches,
    _collect_stock_errors,
    _should_block,
)
from posawesome.posawesome.api.invoice_processing.creation import (
    update_invoice,
    submit_invoice,
    submit_in_background_job,
    repair_invoice_submission,
    validate_cart_items,
)
from posawesome.posawesome.api.invoice_processing.returns import (
    search_invoices_for_return,
    validate_return_items,
    get_invoice_for_return,
    prorate_return_additional_discount,
)
from posawesome.posawesome.api.invoice_processing.fulfillment import (
    get_delivery_statuses,
    get_sales_invoice_for_delivery,
    sales_invoice_names_for_delivery_status,
)
from posawesome.posawesome.api.invoice_processing.payment import _create_change_payment_entries
from posawesome.posawesome.api.payment_processing.creation import refund_payments_for_return
from posawesome.posawesome.api.invoice_processing.data import get_last_invoice_rates
from posawesome.posawesome.utils.warehouse_doc_permissions import is_system_manager
from posawesome.posawesome.api.utils import log_perf_event
from posawesome.posawesome.utils.warehouse_doc_permissions import apply_list_warehouse_scope
from posawesome.posawesome.utils.weight import get_total_weight_by_parent


def _total_paid_from_outstanding(row):
	"""Amount settled against an invoice.

	`paid_amount` on Sales/Purchase Invoice is only filled for POS/immediate
	pay at submit. Invoices settled later via Payment Entry keep paid_amount
	at 0 while outstanding_amount is updated correctly. Total Paid for the
	list is therefore grand_total - outstanding (0 for Draft/Cancelled).
	"""
	status = row.get("status")
	if status in ("Draft", "Cancelled"):
		return 0.0
	docstatus = row.get("docstatus")
	if docstatus is not None and cint(docstatus) in (0, 2):
		return 0.0
	return flt(row.get("grand_total")) - flt(row.get("outstanding_amount"))


@frappe.whitelist()
def get_draft_invoices(
    pos_opening_shift=None,
    doctype="Sales Invoice",
    limit_page_length=0,
    company=None,
    pos_profile=None,
    cashier=None,
    is_supervisor=0,
):
    started_at = time.perf_counter()
    try:
        limit_page_length = int(limit_page_length or 0)
    except (TypeError, ValueError):
        limit_page_length = 0
    if limit_page_length < 0:
        limit_page_length = 0

    supervisor_scope = int(is_supervisor or 0)
    filters = {
        "docstatus": 0,
    }
    if supervisor_scope and company:
        filters["company"] = company
        if pos_profile:
            filters["pos_profile"] = pos_profile
        if cashier:
            filters["owner"] = cashier
    else:
        filters["posa_pos_opening_shift"] = pos_opening_shift
    if frappe.db.has_column(doctype, "posa_is_printed"):
        filters["posa_is_printed"] = 0

    invoices_list = frappe.get_list(
        doctype,
        filters=filters,
        fields=[
            "name",
            "customer",
            "customer_name",
            "posting_date",
            "posting_time",
            "grand_total",
            "currency",
            "pos_profile",
            "owner",
            "modified_by",
            "creation",
        ],
        limit_page_length=limit_page_length,
        order_by="creation desc",
    )
    for invoice in invoices_list:
        invoice["doctype"] = doctype
    log_perf_event(
        "get_draft_invoices",
        started_at,
        doctype=doctype,
        rows=len(invoices_list),
    )
    return invoices_list


@frappe.whitelist()
def get_sales_invoices_list(
    pos_profile,
    page_start=0,
    page_length=100,
    mine_only=0,
    status=None,
    from_date=None,
    to_date=None,
    item_code=None,
    item_group=None,
    customer=None,
    warehouse=None,
    do_number=None,
    remarks=None,
    search=None,
    delivery_status=None,
):
    """Paginated, filterable list of submitted sales invoices for the Invoice List page."""
    profile = (
        frappe.get_cached_doc("POS Profile", pos_profile)
        if isinstance(pos_profile, str)
        else pos_profile
    )
    doctype = (
        "POS Invoice"
        if profile.get("create_pos_invoice_instead_of_sales_invoice")
        else "Sales Invoice"
    )

    # No docstatus filter here on purpose — the list should show invoices of
    # any status (Draft, submitted, Cancelled), matching the Status dropdown's
    # own options (which already includes "Draft" and "Cancelled").
    filters = [
        [doctype, "company", "=", profile.get("company")],
    ]
    # Warehouse-restricted users only see invoices for their permitted
    # warehouse(s). Uses an indexed warehouse filter — never materialize
    # thousands of invoice names into ``name IN (…)``.
    apply_list_warehouse_scope(
        filters,
        doctype,
        "set_warehouse",
        mine_only=int(mine_only or 0),
    )
    if status:
        # "Unpaid" KPI / filter should also catch discounted unpaid invoices.
        if status == "Unpaid":
            filters.append(
                [doctype, "status", "in", ["Unpaid", "Unpaid and Discounted"]]
            )
        elif status == "Overdue":
            filters.append(
                [doctype, "status", "in", ["Overdue", "Overdue and Discounted"]]
            )
        else:
            filters.append([doctype, "status", "=", status])
    if from_date:
        filters.append([doctype, "posting_date", ">=", from_date])
    if to_date:
        filters.append([doctype, "posting_date", "<=", to_date])
    if customer:
        filters.append([doctype, "customer", "=", customer])
    if warehouse:
        filters.append([doctype, "set_warehouse", "=", warehouse])
    if delivery_status and doctype == "Sales Invoice":
        delivered_names = sales_invoice_names_for_delivery_status(
            profile.get("company"), delivery_status
        )
        filters.append([doctype, "name", "in", delivered_names or ["__none__"]])

    has_do_number = frappe.db.has_column(doctype, "custom_do_number")
    if do_number and has_do_number:
        filters.append([doctype, "custom_do_number", "like", f"%{do_number}%"])

    has_remarks = frappe.db.has_column(doctype, "remarks")
    if remarks and has_remarks:
        filters.append([doctype, "remarks", "like", f"%{remarks}%"])

    item_doctype = f"{doctype} Item"
    if item_code:
        filters.append([item_doctype, "item_code", "=", item_code])
    if item_group:
        filters.append([item_doctype, "item_group", "=", item_group])

    or_filters = None
    if search:
        like = f"%{search}%"
        or_filters = [
            [doctype, "name", "like", like],
            [doctype, "customer_name", "like", like],
            [doctype, "customer", "like", like],
        ]
        if has_do_number:
            or_filters.append([doctype, "custom_do_number", "like", like])
        if has_remarks:
            or_filters.append([doctype, "remarks", "like", like])

    page_start = max(0, int(page_start or 0))
    page_length = max(1, min(int(page_length or 100), 200))

    fields = [
        f"`tab{doctype}`.name as name",
        f"`tab{doctype}`.customer as customer",
        f"`tab{doctype}`.customer_name as customer_name",
        f"`tab{doctype}`.posting_date as posting_date",
        f"`tab{doctype}`.posting_time as posting_time",
        f"`tab{doctype}`.grand_total as grand_total",
        f"`tab{doctype}`.discount_amount as discount_amount",
        f"`tab{doctype}`.paid_amount as paid_amount",
        f"`tab{doctype}`.outstanding_amount as outstanding_amount",
        f"`tab{doctype}`.status as status",
        f"`tab{doctype}`.currency as currency",
        f"`tab{doctype}`.is_return as is_return",
        f"`tab{doctype}`.owner as owner",
        f"`tab{doctype}`.creation as creation",
    ]
    if doctype == "Sales Invoice":
        fields.append(f"`tab{doctype}`.update_stock as update_stock")
    if has_do_number:
        fields.append(f"`tab{doctype}`.custom_do_number as custom_do_number")
    if has_remarks:
        fields.append(f"`tab{doctype}`.remarks as remarks")

    rows = frappe.get_list(
        doctype,
        filters=filters,
        or_filters=or_filters,
        fields=fields,
        order_by=f"`tab{doctype}`.creation desc",
        limit_start=page_start,
        limit_page_length=page_length,
        distinct=True,
        ignore_permissions=True,
    )
    for row in rows:
        row["doctype"] = doctype
        row["delivery_status"] = None
        # paid_amount on the invoice is only set for POS/immediate pay; PE
        # settlements leave it at 0. Derive Total Paid from outstanding.
        row["paid_amount"] = _total_paid_from_outstanding(row)

    if doctype == "Sales Invoice":
        eligible_rows = [
            row
            for row in rows
            if row["status"] not in ("Draft", "Cancelled") and not row["is_return"]
        ]
        # update_stock=1 invoices already moved stock directly at submission —
        # Sales Invoice Item.delivered_qty is only ever touched by a Delivery
        # Note made *against* the invoice (matched via si_detail), so it stays
        # 0 here and must not be read as "Not Delivered".
        deferred_names = [row["name"] for row in eligible_rows if not cint(row.get("update_stock"))]
        delivery_statuses = get_delivery_statuses(deferred_names)
        for row in eligible_rows:
            if cint(row.get("update_stock")):
                row["delivery_status"] = "Delivered"
            else:
                row["delivery_status"] = delivery_statuses.get(row["name"])

    weight_by_parent = get_total_weight_by_parent(item_doctype, [row["name"] for row in rows])
    for row in rows:
        row["total_weight"] = weight_by_parent.get(row["name"], 0.0)

    from posawesome.posawesome.utils.list_query import count_distinct

    total = count_distinct(doctype, filters=filters, or_filters=or_filters)

    from frappe.query_builder import DocType
    from frappe.query_builder.functions import Count

    status_filters = [f for f in filters if not (f[0] == doctype and f[1] == "status")]
    status_counts = {
        row.status: row.count
        for row in frappe.get_list(
            doctype,
            filters=status_filters,
            or_filters=or_filters,
            fields=[
                f"`tab{doctype}`.status as status",
                Count(DocType(doctype).name).distinct().as_("count"),
            ],
            group_by=f"`tab{doctype}`.status",
            ignore_permissions=True,
            limit_page_length=0,
        )
    }

    return {
        "invoices": rows,
        "total": total,
        "has_more": (page_start + page_length) < total,
        "status_counts": status_counts,
    }


def _single_line_warehouse(items):
    """The one warehouse every stock line shares, or None when they differ."""
    warehouses = {row["warehouse"] for row in items if row.get("warehouse")}
    return warehouses.pop() if len(warehouses) == 1 else None


@frappe.whitelist()
def get_sales_invoice_detail(name, doctype="Sales Invoice"):
    """Full detail (header + items) for the Sales Invoice list's detail page."""
    if doctype not in ("Sales Invoice", "POS Invoice"):
        doctype = "Sales Invoice"

    doc = frappe.get_doc(doctype, name)
    owner_name = frappe.db.get_value("User", doc.owner, "full_name") or doc.owner

    # custom_default_weigt_of_measure (weight per unit) lives on the Item
    # master, not the invoice's own item child row -- one bulk lookup.
    item_codes = {row.item_code for row in doc.items if row.item_code}
    weight_by_item = (
        frappe._dict(
            frappe.get_all(
                "Item",
                filters={"name": ["in", list(item_codes)]},
                fields=["name", "custom_default_weigt_of_measure"],
                as_list=True,
            )
        )
        if item_codes
        else {}
    )
    # Non-stock lines (service/labour charges) never touch a warehouse --
    # older invoices still carry the POS Profile default on them, so hide it.
    stock_flags = get_stock_item_flags(item_codes)

    # Return / delivery breakdown so the detail page can show Return Qty and
    # Not Delivered without users having to reverse-engineer stock.
    from posawesome.posawesome.api.invoice_processing.fulfillment_qty import (
        get_linked_returns,
        get_returned_qty_by_invoice_item,
        remaining_fulfillment_qty,
    )

    returned_by_item = {}
    linked_returns = []
    if not cint(doc.is_return) and doctype == "Sales Invoice":
        returned_by_item = get_returned_qty_by_invoice_item(
            "Sales Invoice", [doc.name]
        ).get(doc.name, {})
        linked_returns = get_linked_returns("Sales Invoice", doc.name)

    total_weight = 0.0
    items = []
    for row in doc.items:
        weight = flt(weight_by_item.get(row.item_code)) * flt(row.qty)
        total_weight += weight
        returned_qty = flt(returned_by_item.get(row.name, 0))
        # update_stock=1 already moved stock at submit — treat as fully delivered.
        delivered_qty = (
            flt(row.qty) if cint(doc.update_stock) else flt(row.delivered_qty)
        )
        not_delivered_qty = (
            0.0
            if cint(doc.is_return)
            else remaining_fulfillment_qty(row.qty, delivered_qty, returned_qty)
        )
        items.append(
            {
                "item_code": row.item_code,
                "item_name": row.item_name,
                "qty": flt(row.qty),
                "returned_qty": returned_qty,
                "delivered_qty": delivered_qty,
                "not_delivered_qty": not_delivered_qty,
                "uom": row.uom,
                "rate": flt(row.rate),
                "amount": flt(row.amount),
                "warehouse": row.get("warehouse") if stock_flags.get(row.item_code, True) else None,
                "is_stock_item": 1 if stock_flags.get(row.item_code, True) else 0,
                "weight": flt(weight),
            }
        )

    # Customer's mobile and *total* current outstanding (all open invoices +
    # Journal Entry dues, same figure as the new Sales Invoice screen) --
    # not just this one invoice's outstanding_amount.
    from posawesome.posawesome.api.customers import get_customer_outstanding

    customer_mobile = frappe.db.get_value("Customer", doc.customer, "mobile_no") or doc.get("contact_mobile")
    customer_outstanding = flt(
        (get_customer_outstanding(doc.customer, company=doc.company) or {}).get("outstanding")
    )

    return {
        "name": doc.name,
        "doctype": doctype,
        "customer": doc.customer,
        "customer_name": doc.customer_name,
        "customer_mobile": customer_mobile,
        "customer_outstanding": customer_outstanding,
        "posting_date": doc.posting_date,
        "creation": doc.creation,
        "posting_time": doc.posting_time,
        "status": doc.status,
        "currency": doc.currency,
        "company": doc.company,
        "pos_profile": doc.get("pos_profile"),
        "warehouse": doc.get("set_warehouse") or _single_line_warehouse(items),
        "territory": doc.get("territory"),
        "custom_do_number": doc.get("custom_do_number"),
        "net_total": flt(doc.net_total),
        "total_qty": flt(doc.total_qty),
        "total_weight": flt(total_weight),
        "discount_amount": flt(doc.get("discount_amount")),
        "additional_discount_percentage": flt(doc.get("additional_discount_percentage")),
        "grand_total": flt(doc.grand_total),
        "paid_amount": _total_paid_from_outstanding(
            {
                "status": doc.status,
                "docstatus": doc.docstatus,
                "grand_total": doc.grand_total,
                "outstanding_amount": doc.outstanding_amount,
            }
        ),
        "outstanding_amount": flt(doc.outstanding_amount),
        "change_amount": flt(doc.get("change_amount")),
        "is_return": doc.is_return,
        "return_against": doc.get("return_against"),
        "remarks": doc.get("remarks"),
        "owner": owner_name,
        "created_by": owner_name,
        "last_modified_by": frappe.db.get_value("User", doc.modified_by, "full_name") or doc.modified_by,
        "modified": doc.modified,
        "payments": [
            {
                "mode_of_payment": row.mode_of_payment,
                "amount": flt(row.amount),
            }
            for row in (doc.get("payments") or [])
        ],
        "taxes": [
            {
                "description": row.description,
                "rate": flt(row.rate),
                "tax_amount": flt(row.tax_amount),
            }
            for row in (doc.get("taxes") or [])
        ],
        "items": items,
        "returns": linked_returns,
    }


@frappe.whitelist()
def search_items(search_text=None, limit=20):
    """Generic item search used by the Sales Invoice list's item filter."""
    limit = max(1, min(int(limit or 20), 50))
    filters = {"disabled": 0, "has_variants": 0}
    or_filters = None
    if search_text and len(search_text.strip()) >= 2:
        eng_text = search_text.strip()
        ben_text = eng_text
        for e, b in zip(['0', '1', '2', '3', '4', '5', '6', '7', '8', '9'], ['০', '১', '২', '৩', '৪', '৫', '৬', '৭', '৮', '৯']):
            ben_text = ben_text.replace(e, b)
            
        like_eng = f"%{eng_text}%"
        like_ben = f"%{ben_text}%"
        
        or_filters = [
            ["Item", "name", "like", like_eng],
            ["Item", "item_name", "like", like_eng],
        ]
        if like_eng != like_ben:
            or_filters.extend([
                ["Item", "name", "like", like_ben],
                ["Item", "item_name", "like", like_ben],
            ])

    return frappe.get_all(
        "Item",
        filters=filters,
        or_filters=or_filters,
        fields=["name as item_code", "item_name", "item_group"],
        order_by="item_name asc",
        limit_page_length=limit,
    )


@frappe.whitelist()
def get_draft_invoice_doc(invoice_name, doctype="Sales Invoice"):
    started_at = time.perf_counter()
    doc = frappe.get_cached_doc(doctype, invoice_name)
    log_perf_event(
        "get_draft_invoice_doc",
        started_at,
        doctype=doctype,
        invoice=invoice_name,
        items=len(getattr(doc, "items", []) or []),
    )
    return doc


@frappe.whitelist()
def delete_invoice(invoice):
    from frappe import _
    from posawesome.posawesome.api.invoice import delete_invoice_submission_ledger_entries_for_invoice

    doctype = "Sales Invoice"
    if frappe.db.exists("POS Invoice", invoice):
        doctype = "POS Invoice"
    elif not frappe.db.exists("Sales Invoice", invoice):
        frappe.throw(_("Invoice {0} does not exist").format(invoice))

    if frappe.db.has_column(doctype, "posa_is_printed") and frappe.get_value(
        doctype, invoice, "posa_is_printed"
    ):
        frappe.throw(_("This invoice {0} cannot be deleted").format(invoice))

    frappe.delete_doc(doctype, invoice, force=1)
    delete_invoice_submission_ledger_entries_for_invoice(doctype, invoice)
    return _("Invoice {0} Deleted").format(invoice)


def _resolve_invoice_doctype(invoice, doctype):
    from frappe import _

    if doctype:
        if not frappe.db.exists(doctype, invoice):
            frappe.throw(_("Invoice {0} does not exist").format(invoice))
        return doctype
    if frappe.db.exists("Sales Invoice", invoice):
        return "Sales Invoice"
    if frappe.db.exists("POS Invoice", invoice):
        return "POS Invoice"
    frappe.throw(_("Invoice {0} does not exist").format(invoice))


@frappe.whitelist()
def cancel_sales_invoice(invoice, doctype=None):
    """Cancel a submitted Sales/POS Invoice. Restricted to System Manager /
    BSP Admin so front-line POS users can't reverse a sale's stock/payment/GL
    effects."""
    from frappe import _

    if not is_system_manager():
        frappe.throw(
            _("Only a System Manager or BSP Admin can cancel this document."),
            frappe.PermissionError,
        )

    doctype = _resolve_invoice_doctype(invoice, doctype)
    doc = frappe.get_doc(doctype, invoice)
    if doc.docstatus != 1:
        frappe.throw(_("Only a submitted document can be cancelled."))

    doc.cancel()
    return {"name": doc.name, "status": doc.status}


@frappe.whitelist()
def delete_cancelled_sales_invoice(invoice, doctype=None):
    """Permanently delete a Sales/POS Invoice, but only once it is Cancelled —
    submitted/draft documents must go through cancel_sales_invoice first."""
    from frappe import _
    from posawesome.posawesome.api.invoice import delete_invoice_submission_ledger_entries_for_invoice

    doctype = _resolve_invoice_doctype(invoice, doctype)
    if frappe.db.get_value(doctype, invoice, "docstatus") != 2:
        frappe.throw(_("Only a cancelled document can be deleted."))

    frappe.delete_doc(doctype, invoice)
    delete_invoice_submission_ledger_entries_for_invoice(doctype, invoice)
    return {"name": invoice}


def _apply_return_deduction(row, deduction_percentage):
    """Reduce a return row's rate by deduction_percentage (0-100), e.g. 60 on
    a 100 rate item returns it at 40. Computed off `rate`, not
    `price_list_rate`: make_return_doc copies the original invoice row's
    actual charged rate onto `rate`, and ERPNext's own return validation
    (validate_returned_items) rejects the return outright if its rate ends up
    *higher* than that original rate -- price_list_rate has no such
    guarantee, since it can reflect the item's current/live price list value
    rather than what this specific invoice actually charged, and using it as
    the base risked computing a rate above the original and failing that
    check. Set directly rather than left for the doc's own discount recompute
    at save time, so the result doesn't depend on that recompute picking the
    same base."""
    base_rate = flt(row.get("rate"))
    new_rate = base_rate - (base_rate * flt(deduction_percentage) / 100)
    row.discount_percentage = deduction_percentage
    row.rate = new_rate
    row.amount = flt(row.qty) * new_rate


@frappe.whitelist()
def create_sales_return(invoice, doctype=None, items=None):
    """Create and submit a return against a submitted Sales/POS Invoice using
    ERPNext's own return-mapping logic (make_return_doc), so stock, payments,
    and GL entries are reversed exactly as ERPNext does natively.

    When `items` is omitted, every item is returned at its full remaining
    quantity (today's behavior, unchanged). When provided, it must be a list
    of {"row_name": <original item row name>, "qty": <positive qty>,
    "deduction_percentage": <0-100, optional>} and only those rows/quantities
    are returned — `row_name` is the source item row's own docname (not
    item_code, since an invoice can list the same item on more than one row),
    matched against the `sales_invoice_item`/`pos_invoice_item` reference
    make_return_doc stamps on each output row. `deduction_percentage`, when
    given, is applied as that row's discount_percentage on the return (e.g.
    60 on a 100 rate item returns it at 40) — set directly rather than left
    for ERPNext's own discount recompute, so it can't silently end up 0 if
    the source row's price_list_rate wasn't itself copied onto the return."""
    from frappe import _
    from erpnext.controllers.sales_and_purchase_return import make_return_doc

    doctype = _resolve_invoice_doctype(invoice, doctype)
    source = frappe.get_doc(doctype, invoice)
    if source.docstatus != 1:
        frappe.throw(_("Only a submitted document can be returned."))
    if source.is_return:
        frappe.throw(_("This document is already a return."))

    enable_validity, _default_days = _get_return_validity_settings(source.get("pos_profile"))

    if isinstance(items, str):
        items = frappe.parse_json(items)

    selected_by_row = None
    if items:
        fresh = get_invoice_for_return(invoice, source.get("pos_profile"), doctype)
        remaining_by_row = {row["name"]: flt(row["qty"]) for row in fresh.get("items") or []}

        selected_by_row = {}
        for row in items:
            row_name = row.get("row_name")
            qty = abs(flt(row.get("qty")))
            if not row_name or qty <= 0:
                continue
            max_qty = remaining_by_row.get(row_name)
            if max_qty is None:
                frappe.throw(_("Item row {0} is not returnable.").format(row_name))
            if qty > max_qty + 0.0001:
                frappe.throw(_("Cannot return more than the remaining quantity for {0}.").format(row_name))
            deduction_percentage = flt(row.get("deduction_percentage"))
            if deduction_percentage < 0 or deduction_percentage > 100:
                frappe.throw(_("Deduction Percentage must be between 0 and 100."))
            selected_by_row[row_name] = {"qty": qty, "deduction_percentage": deduction_percentage}

        if not selected_by_row:
            frappe.throw(_("Select at least one item to return."))

    return_doc = make_return_doc(doctype, invoice)

    if selected_by_row is not None:
        ref_field = "pos_invoice_item" if doctype == "POS Invoice" else "sales_invoice_item"
        kept_rows = []
        for row in return_doc.items:
            source_row_name = row.get(ref_field)
            selection = selected_by_row.get(source_row_name)
            if selection:
                row.qty = -selection["qty"]
                if selection["deduction_percentage"]:
                    _apply_return_deduction(row, selection["deduction_percentage"])
                kept_rows.append(row)
        if not kept_rows:
            frappe.throw(_("None of the selected items could be matched to the original invoice."))
        return_doc.set("items", kept_rows)

    if doctype == "Sales Invoice":
        # make_return_doc otherwise just copies the source invoice's own
        # naming_series, so a return would be indistinguishable from a
        # regular sale in the numbering sequence.
        return_doc.naming_series = "ACC-SIN-RET-.YYYY.-"
    # Sales returns often leave set_warehouse blank (no_copy); print formats
    # and stock reports need it. Prefer the source header, else first item.
    if not return_doc.get("set_warehouse"):
        return_doc.set_warehouse = source.get("set_warehouse") or next(
            (row.warehouse for row in (return_doc.items or []) if row.get("warehouse")),
            None,
        )
    prorate_return_additional_discount(source, return_doc)
    _validate_return_window(return_doc, doctype, enable_validity)
    return_doc.insert()
    return_doc.submit()
    # DN restock for sell→deliver→return is handled on Sales Invoice on_submit
    # (bsp_engineering.doc_events.invoice.restock_on_return) so desk returns
    # get the same stock put-back as POS returns.

    refunded_payment_entries = []
    if doctype in ("Sales Invoice", "POS Invoice"):
        try:
            refunded_payment_entries = refund_payments_for_return(source, return_doc, doctype)
        except Exception:
            # A payment refund failing must never take the already-submitted
            # return down with it -- the return itself (stock/item reversal)
            # is what matters most and is already done; log and surface the
            # gap for someone to refund by hand instead of rolling back a
            # legitimate return over an accounting-side follow-up failing.
            frappe.log_error(
                title="Return payment refund failed",
                message=frappe.get_traceback(),
            )

    return {"name": return_doc.name, "refunded_payment_entries": refunded_payment_entries}


@frappe.whitelist()
def create_sales_delivery(invoice, doctype=None, items=None):
    """Create and submit a Delivery Note against a submitted Sales Invoice
    whose stock hasn't been (fully) moved yet, using ERPNext's own
    `make_delivery_note` mapper so references, taxes, and party details match
    what the standard desk "Create > Delivery Note" action would produce.

    POS Invoice is not supported: it has no `update_stock` toggle and always
    deducts stock at submit, so it has nothing to defer to a Delivery Note.

    When `items` is omitted, every remaining item is delivered in full
    (make_delivery_note's own default). When provided, it must be a list of
    {"row_name": <source Sales Invoice Item row name>, "qty": <positive qty>}
    and only those rows/quantities are delivered — see create_sales_return's
    docstring for why `row_name` (the source row's own docname) is used
    instead of item_code."""
    from frappe import _
    from erpnext.accounts.doctype.sales_invoice.sales_invoice import make_delivery_note

    if doctype and doctype != "Sales Invoice":
        frappe.throw(_("Only a Sales Invoice can be delivered."))

    source = frappe.get_doc("Sales Invoice", invoice)
    if source.docstatus != 1:
        frappe.throw(_("Only a submitted invoice can be delivered."))
    if source.is_return:
        frappe.throw(_("This document is a return and cannot be delivered."))
    if cint(source.update_stock):
        frappe.throw(_("This invoice already moved stock directly and has nothing left to deliver."))

    if isinstance(items, str):
        items = frappe.parse_json(items)

    from posawesome.posawesome.api.invoice_processing.fulfillment_qty import (
        get_returned_qty_by_invoice_item,
        remaining_fulfillment_qty,
    )

    returned = get_returned_qty_by_invoice_item(
        "Sales Invoice", [source.name]
    ).get(source.name, {})
    remaining_by_row = {
        row.name: remaining_fulfillment_qty(
            row.qty, row.delivered_qty, returned.get(row.name, 0)
        )
        for row in source.items
    }

    selected_qty_by_row = None
    if items:
        selected_qty_by_row = {}
        for row in items:
            row_name = row.get("row_name")
            qty = abs(flt(row.get("qty")))
            if not row_name or qty <= 0:
                continue
            max_qty = remaining_by_row.get(row_name)
            if max_qty is None:
                frappe.throw(_("Item row {0} is not deliverable.").format(row_name))
            if qty > max_qty + 0.0001:
                frappe.throw(_("Cannot deliver more than the remaining quantity for {0}.").format(row_name))
            selected_qty_by_row[row_name] = qty

        if not selected_qty_by_row:
            frappe.throw(_("Select at least one item to deliver."))
    else:
        # make_delivery_note ignores returns; trim to remaining after returns.
        selected_qty_by_row = {
            row_name: qty
            for row_name, qty in remaining_by_row.items()
            if qty > 0.0001
        }
        if not selected_qty_by_row:
            frappe.throw(_("Nothing left to deliver after returns."))

    delivery_doc = make_delivery_note(invoice)

    if selected_qty_by_row is not None:
        kept_rows = []
        for row in delivery_doc.items:
            source_row_name = row.get("si_detail")
            if source_row_name in selected_qty_by_row:
                new_qty = selected_qty_by_row[source_row_name]
                row.qty = new_qty
                row.stock_qty = new_qty * flt(row.conversion_factor or 1)
                row.amount = new_qty * flt(row.rate)
                row.base_amount = new_qty * flt(row.base_rate or row.rate)
                kept_rows.append(row)
        if not kept_rows:
            frappe.throw(_("None of the selected items could be matched to the original invoice."))
        delivery_doc.set("items", kept_rows)

    delivery_doc.insert()
    delivery_doc.submit()
    return {"name": delivery_doc.name}


@frappe.whitelist()
def fetch_exchange_rate_pair(from_currency, to_currency):
    """Return exchange rate payload expected by POS multi-currency UI."""

    if not from_currency or not to_currency:
        frappe.throw("from_currency and to_currency are required")

    if from_currency == to_currency:
        from frappe.utils import nowdate

        return {
            "exchange_rate": 1,
            "date": nowdate(),
        }

    exchange_rate, rate_date = get_latest_rate(from_currency, to_currency)
    return {
        "exchange_rate": exchange_rate,
        "date": rate_date,
    }


@frappe.whitelist()
def create_sales_invoice_from_order(sales_order):
    """Backward-compatible facade for legacy frontend method path."""

    if not sales_order:
        frappe.throw("sales_order is required")

    if not frappe.db.exists("Sales Order", sales_order):
        frappe.throw(f"Sales Order {sales_order} does not exist")

    invoice_doc = make_sales_invoice(sales_order)
    invoice_doc.flags.ignore_permissions = True
    invoice_doc.run_method("set_missing_values")
    invoice_doc.run_method("calculate_taxes_and_totals")
    return invoice_doc


@frappe.whitelist()
def delete_sales_invoice(sales_invoice):
    """Backward-compatible facade for legacy frontend method path."""

    if not sales_invoice:
        frappe.throw("sales_invoice is required")

    if frappe.db.exists("Sales Invoice", sales_invoice):
        frappe.delete_doc("Sales Invoice", sales_invoice, force=1)
    return True


@frappe.whitelist()
def update_invoice_from_order(data):
    """Backward-compatible facade used by order-to-invoice flow."""

    return update_invoice(data)
