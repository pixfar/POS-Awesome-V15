# Copyright (c) 2021, Youssef Restom and contributors
# For license information, please see license.txt

"""Compatibility facade for payment-entry APIs.

This module intentionally re-exports functions from `payment_processing/*`
to preserve stable dotted paths used by existing clients and hooks.
"""

import json
import frappe
from frappe import _
from frappe.utils import flt, cint, fmt_money, nowdate, getdate
from erpnext.accounts.party import get_party_account
from erpnext.accounts.utils import get_account_currency
from erpnext.setup.utils import get_exchange_rate
from posawesome.posawesome.api.payment_processing.creation import create_payment_entry
from posawesome.posawesome.utils.warehouse_doc_permissions import (
    is_system_manager,
    is_privileged_invoice_viewer,
    ensure_can_create,
)
from posawesome.posawesome.api.payment_processing.utils import (
    get_bank_cash_account,
    set_paid_amount_and_received_amount,
)
from posawesome.posawesome.api.payment_processing.data import (
    get_outstanding_invoices,
    get_unallocated_payments,
    get_available_pos_profiles,
    get_unreconciled_entries,
    _get_unreconciled_journal_dues,
    _get_unreconciled_journal_dues_for_company,
)
from posawesome.posawesome.api.payment_processing.reconciliation import auto_reconcile_customer_invoices
from posawesome.posawesome.api.payment_processing.processor import process_pos_payment
from posawesome.posawesome.api.payment_processing.journal_entry import create_direct_journal_entry


def _default_company():
    return (
        frappe.defaults.get_user_default("Company")
        or frappe.defaults.get_global_default("Company")
        or ""
    )


def _invoice_sort_key(inv):
    due = inv.get("due_date") or inv.get("posting_date")
    return (
        getdate(due) if due else getdate(nowdate()),
        inv.get("voucher_no") or inv.get("name") or "",
    )


def _resolve_invoices_for_allocation(
    party,
    party_type,
    company,
    selected_invoices,
    auto_allocate,
):
    if selected_invoices:
        return sorted(selected_invoices, key=_invoice_sort_key)

    if not auto_allocate:
        return []

    rows = get_outstanding_invoices(
        party=party,
        party_type=party_type,
        company=company,
        include_all_currencies=True,
    )
    return sorted(rows or [], key=_invoice_sort_key)


def _party_amount_available(pe, party_type):
    payment_type = pe.payment_type
    if payment_type == "Receive":
        return flt(pe.paid_amount), pe.paid_to_account_currency
    return flt(pe.received_amount), pe.paid_from_account_currency


def _allocate_payment_references(pe, party, party_type, company, invoices, posting_date, remaining_inv=None):
    """Allocate payment entry against invoices using ERPNext party-currency amounts."""
    if not invoices:
        pe.total_allocated_amount = 0
        party_amount, _party_currency = _party_amount_available(pe, party_type)
        pe.unallocated_amount = flt(party_amount)
        return 0

    if remaining_inv is None:
        remaining_inv = {}

    party_account = get_party_account(party_type, party, company)
    party_account_currency = get_account_currency(party_account)
    company_currency = frappe.get_cached_value("Company", company, "default_currency")
    precision = flt(frappe.db.get_default("currency_precision") or 2)
    payment_type = pe.payment_type

    bank_amount = (
        flt(pe.received_amount) if payment_type == "Receive" else flt(pe.paid_amount)
    )
    bank_currency = (
        pe.paid_to_account_currency if payment_type == "Receive"
        else pe.paid_from_account_currency
    )

    if bank_currency == party_account_currency:
        remaining_party = flt(bank_amount, precision)
    elif bank_currency == company_currency:
        comp_to_party = flt(
            get_exchange_rate(company_currency, party_account_currency, posting_date)
        )
        remaining_party = flt(bank_amount * comp_to_party, precision)
    else:
        bank_to_party = flt(
            get_exchange_rate(bank_currency, party_account_currency, posting_date)
        )
        remaining_party = flt(bank_amount * bank_to_party, precision)

    prepared = []
    for inv in invoices:
        voucher_type = inv.get("voucher_type") or (
            "Purchase Invoice" if party_type == "Supplier" else "Sales Invoice"
        )
        inv_no = inv.get("voucher_no") or inv.get("name")
        if not inv_no:
            continue

        # A Journal Entry due (see _get_unreconciled_journal_dues) isn't an
        # invoice -- it has no outstanding_amount/grand_total/conversion_rate
        # fields to read a doc for, so its row already carries everything
        # needed (as derived at query time) instead of being looked up here.
        is_journal_due = voucher_type == "Journal Entry"
        inv_doc = None
        if is_journal_due:
            if inv_no not in remaining_inv:
                remaining_inv[inv_no] = flt(inv.get("outstanding_amount"))
            inv_currency = inv.get("currency") or party_account_currency
            inv_conv_rate = flt(inv.get("conversion_rate")) or 1
            inv_due_date = inv.get("due_date") or inv.get("posting_date")
        else:
            inv_doc = frappe.get_cached_doc(voucher_type, inv_no)
            if inv_no not in remaining_inv:
                remaining_inv[inv_no] = flt(inv_doc.outstanding_amount)
            inv_currency = inv_doc.currency
            inv_conv_rate = flt(inv_doc.conversion_rate) or 1
            inv_due_date = inv_doc.due_date

        if not remaining_inv[inv_no]:
            continue

        if inv_currency == party_account_currency:
            inv_outstanding_party = flt(remaining_inv[inv_no])
            inv_total_party = (
                inv_outstanding_party
                if is_journal_due
                else flt(inv_doc.grand_total or inv_doc.rounded_total or inv_outstanding_party)
            )
        elif party_account_currency == company_currency:
            inv_outstanding_party = flt(
                remaining_inv[inv_no] * inv_conv_rate, precision
            )
            inv_total_party = (
                inv_outstanding_party
                if is_journal_due
                else flt(
                    inv_doc.base_rounded_total
                    or inv_doc.base_grand_total
                    or inv_outstanding_party
                )
            )
        else:
            inv_to_party = flt(
                get_exchange_rate(inv_currency, party_account_currency, posting_date)
            )
            inv_outstanding_party = flt(
                remaining_inv[inv_no] * inv_to_party, precision
            )
            inv_total_party = (
                inv_outstanding_party
                if is_journal_due
                else flt(
                    (inv_doc.base_rounded_total or inv_doc.base_grand_total)
                    * inv_to_party,
                    precision,
                )
            )

        if not inv_outstanding_party:
            continue

        prepared.append(
            {
                "voucher_type": voucher_type,
                "inv_no": inv_no,
                "inv_currency": inv_currency,
                "inv_conv_rate": inv_conv_rate,
                "inv_due_date": inv_due_date,
                "inv_outstanding_party": inv_outstanding_party,
                "inv_total_party": inv_total_party,
            }
        )

    # Allocate returns / debit notes first so their credit increases the
    # remaining budget available for positive invoices (net payment).
    prepared.sort(key=lambda row: (0 if row["inv_outstanding_party"] < 0 else 1))

    total_allocated = 0
    for row in prepared:
        inv_outstanding_party = row["inv_outstanding_party"]
        if inv_outstanding_party < 0:
            allocation = inv_outstanding_party
        else:
            if remaining_party <= 0:
                break
            allocation = min(remaining_party, inv_outstanding_party)
            if allocation <= 0:
                continue

        pe.append(
            "references",
            {
                "reference_doctype": row["voucher_type"],
                "reference_name": row["inv_no"],
                "due_date": row["inv_due_date"],
                "total_amount": row["inv_total_party"],
                "outstanding_amount": inv_outstanding_party,
                "allocated_amount": allocation,
            },
        )
        remaining_party -= allocation
        total_allocated = flt(total_allocated + allocation, precision)

        inv_no = row["inv_no"]
        inv_currency = row["inv_currency"]
        inv_conv_rate = row["inv_conv_rate"]
        if inv_currency == party_account_currency:
            remaining_inv[inv_no] -= allocation
        elif party_account_currency == company_currency:
            remaining_inv[inv_no] -= flt(allocation / inv_conv_rate, precision) if inv_conv_rate else allocation
        else:
            inv_to_party = flt(
                get_exchange_rate(inv_currency, party_account_currency, posting_date)
            ) or 1
            remaining_inv[inv_no] -= flt(allocation / inv_to_party, precision)

    party_amount, _party_currency = _party_amount_available(pe, party_type)
    pe.total_allocated_amount = total_allocated
    pe.unallocated_amount = flt(party_amount - total_allocated, precision)
    return total_allocated


@frappe.whitelist()
def get_all_outstanding_invoices(
    company=None,
    party_type="Customer",
    page_start=0,
    page_length=10,
):
    """Return outstanding invoices for a company without filtering by party.

    Includes both invoice-based dues and dues posted directly via Journal
    Entry (e.g. opening balances from data migration) -- see
    _get_unreconciled_journal_dues_for_company. Invoice and JE rows come from
    two separate queries with no shared ordering key, so they're merged and
    paginated here in Python rather than at the SQL level; MAX_ROWS caps the
    invoice fetch to keep that bounded on a company with a very large number
    of outstanding invoices.
    """
    company = company or _default_company()
    if not company:
        return {"invoices": [], "total": 0, "has_more": False}

    party_type = party_type or "Customer"
    page_start = max(0, int(page_start or 0))
    page_length = max(1, min(int(page_length or 10), 100))

    doctype = "Purchase Invoice" if party_type == "Supplier" else "Sales Invoice"
    party_field = "supplier" if party_type == "Supplier" else "customer"
    name_field = "supplier_name" if party_type == "Supplier" else "customer_name"

    MAX_ROWS = 2000
    # Include returns / debit-credit notes (negative outstanding) so the
    # browse-all list matches AR/AP Summary net figures.
    filters = {"company": company, "docstatus": 1, "outstanding_amount": ("!=", 0)}

    # ignore_permissions: matches get_party_outstanding / party invoice list.
    # Non-admins are owner-scoped on SI/PI at the desk; payment browse must
    # still show every open invoice for the company.
    invoices = frappe.get_all(
        doctype,
        filters=filters,
        fields=[
            "name",
            "posting_date",
            "due_date",
            "outstanding_amount",
            "grand_total",
            "currency",
            f"`tab{doctype}`.`{party_field}` as party",
            f"`tab{doctype}`.`{name_field}` as party_name",
        ],
        order_by="posting_date asc, name asc",
        limit_page_length=MAX_ROWS,
        ignore_permissions=True,
    )

    rows = [
        {
            "voucher_no": inv.name,
            "voucher_type": doctype,
            "outstanding_amount": flt(inv.outstanding_amount),
            "invoice_amount": flt(inv.grand_total),
            "due_date": str(inv.due_date) if inv.due_date else "",
            "posting_date": str(inv.posting_date) if inv.posting_date else "",
            "currency": inv.currency or "",
            "party": inv.party or "",
            "party_name": inv.party_name or inv.party or "",
        }
        for inv in invoices
    ]
    rows.extend(_get_unreconciled_journal_dues_for_company(company, party_type))
    rows.sort(key=lambda r: (r["posting_date"] or "", r["voucher_no"] or ""))

    total = len(rows)
    page = rows[page_start : page_start + page_length]

    return {
        "invoices": page,
        "total": total,
        "has_more": (page_start + page_length) < total,
    }


@frappe.whitelist()
def get_payment_history(
    party,
    party_type="Customer",
    company=None,
    page_start=0,
    page_length=10,
):
    """Paginated payment entry history for a party."""
    if not party:
        return {"payments": [], "total": 0, "has_more": False}

    company = company or _default_company()
    page_start = max(0, int(page_start or 0))
    page_length = max(1, min(int(page_length or 10), 100))

    filters = {
        "party_type": party_type,
        "party": party,
        "docstatus": 1,
    }
    if company:
        filters["company"] = company

    total = frappe.db.count("Payment Entry", filters)
    rows = frappe.get_list(
        "Payment Entry",
        filters=filters,
        fields=[
            "name",
            "posting_date",
            "mode_of_payment",
            "paid_amount",
            "unallocated_amount",
            "payment_type",
            "reference_no",
            "creation",
        ],
        order_by="creation desc",
        limit_start=page_start,
        limit_page_length=page_length,
    )

    payment_names = [row.name for row in rows]
    refs_by_payment = {}
    if payment_names:
        ref_rows = frappe.get_all(
            "Payment Entry Reference",
            filters={
                "parent": ["in", payment_names],
                "allocated_amount": [">", 0],
            },
            fields=["parent", "reference_name"],
            order_by="idx asc",
        )
        for ref in ref_rows:
            if not ref.reference_name:
                continue
            refs_by_payment.setdefault(ref.parent, []).append(ref.reference_name)

    payments = []
    for row in rows:
        paid = flt(row.paid_amount)
        unallocated = flt(row.unallocated_amount)
        allocated = max(paid - unallocated, 0)
        invoice_refs = refs_by_payment.get(row.name, [])
        reference_no = (row.reference_no or "").strip() or ", ".join(invoice_refs)

        payments.append(
            {
                **row,
                "allocated_amount": allocated,
                "reference_no": reference_no,
            }
        )

    return {
        "payments": payments,
        "total": total,
        "has_more": (page_start + page_length) < total,
    }


@frappe.whitelist()
def get_payment_entries_list(
    pos_profile=None,
    company=None,
    page_start=0,
    page_length=20,
    mine_only=0,
    party_type=None,
    party=None,
    mode_of_payment=None,
    payment_type=None,
    from_date=None,
    to_date=None,
    search=None,
    warehouse=None,
):
    """Paginated, filterable list of submitted Payment Entries for the Payment List page.

    Payment Entry has no pos_profile field, so scope by company instead (same
    convention as the Purchase Invoice list).
    """
    from posawesome.posawesome.api.purchase_orders import _resolve_pos_profile

    if not company and pos_profile:
        profile = _resolve_pos_profile(pos_profile)
        company = profile.get("company")
    company = company or _default_company()

    from posawesome.posawesome.utils.warehouse_doc_permissions import (
        apply_payment_entry_warehouse_scope,
        get_expanded_permitted_warehouses,
    )

    doctype = "Payment Entry"
    filters = []
    if company:
        filters.append([doctype, "company", "=", company])
    if party_type:
        filters.append([doctype, "party_type", "=", party_type])
    if party:
        filters.append([doctype, "party", "=", party])
    if mode_of_payment:
        filters.append([doctype, "mode_of_payment", "=", mode_of_payment])
    if payment_type:
        filters.append([doctype, "payment_type", "=", payment_type])
    if from_date:
        filters.append([doctype, "posting_date", ">=", from_date])
    if to_date:
        filters.append([doctype, "posting_date", "<=", to_date])
    or_filters = None
    if search:
        like = f"%{search}%"
        or_filters = [
            [doctype, "name", "like", like],
            [doctype, "party", "like", like],
            [doctype, "party_name", "like", like],
            [doctype, "reference_no", "like", like],
        ]

    # Warehouse match (custom_warehouse / showroom cash accounts). "My
    # Payments" still locks to the session user.
    permitted = get_expanded_permitted_warehouses()
    if warehouse:
        if permitted is not None and warehouse not in permitted:
            return {
                "payments": [],
                "total": 0,
                "has_more": False,
            }
        warehouse_or = _payment_warehouse_or_filters(doctype, warehouse)
        if or_filters or int(mine_only or 0):
            filters.append(
                [
                    doctype,
                    "name",
                    "in",
                    _payment_entries_for_warehouse(warehouse, company) or [""],
                ]
            )
            if int(mine_only or 0):
                filters.append([doctype, "owner", "=", frappe.session.user])
        else:
            or_filters = warehouse_or
    else:
        filters, or_filters = apply_payment_entry_warehouse_scope(
            filters,
            or_filters,
            doctype=doctype,
            mine_only=int(mine_only or 0),
        )

    page_start = max(0, int(page_start or 0))
    page_length = max(1, min(int(page_length or 20), 200))

    fields = [
        "name",
        "posting_date",
        "party_type",
        "party",
        "party_name",
        "payment_type",
        "mode_of_payment",
        "paid_amount",
        "received_amount",
        "reference_no",
        "company",
        "owner",
        "docstatus",
        "creation",
    ]

    rows = frappe.get_list(
        doctype,
        filters=filters,
        or_filters=or_filters,
        fields=fields,
        order_by="creation desc",
        limit_start=page_start,
        limit_page_length=page_length,
        distinct=True,
        ignore_permissions=True,
    )
    for row in rows:
        row["amount"] = flt(row.get("paid_amount"))

    from posawesome.posawesome.utils.list_query import count_distinct

    total = count_distinct(doctype, filters=filters, or_filters=or_filters)

    from frappe.query_builder import DocType
    from frappe.query_builder.functions import Count

    type_filters = [f for f in filters if not (f[0] == doctype and f[1] == "payment_type")]
    type_counts = {
        row.payment_type: row.count
        for row in frappe.get_list(
            doctype,
            filters=type_filters,
            or_filters=or_filters,
            fields=["payment_type", Count(DocType(doctype).name).distinct().as_("count")],
            group_by="payment_type",
            ignore_permissions=True,
            limit_page_length=0,
        )
    }

    total_amount = frappe.get_list(
        doctype,
        filters=filters,
        or_filters=or_filters,
        fields=[{"SUM": "paid_amount", "as": "total"}],
        ignore_permissions=True,
    )
    total_amount = flt(total_amount[0].total) if total_amount else 0

    return {
        "payments": rows,
        "total": total,
        "has_more": (page_start + page_length) < total,
        "type_counts": type_counts,
        "total_amount": total_amount,
    }


@frappe.whitelist()
def get_payment_entry_detail(name):
    """Full detail (header + allocated references) for the Payment List's detail page."""
    from posawesome.posawesome.utils.warehouse_doc_permissions import (
        user_can_access_payment_entry,
    )

    if not user_can_access_payment_entry(name):
        frappe.throw(
            _("You are not permitted to view this Payment Entry."),
            exc=frappe.PermissionError,
        )

    doc = frappe.get_doc("Payment Entry", name)
    owner_name = frappe.db.get_value("User", doc.owner, "full_name") or doc.owner
    payee = doc.get("custom_payee")
    payee_name = (frappe.db.get_value("User", payee, "full_name") or payee) if payee else None

    return {
        "name": doc.name,
        "posting_date": doc.posting_date,
        "company": doc.company,
        # Supplier Payment's "Bank / Cheque Details" (cheque no = reference_no).
        "cheque_bank": doc.get("custom_cheque_bank"),
        "payee": payee,
        "payee_name": payee_name,
        "cheque_image": doc.get("custom_cheque_image"),
        "party_type": doc.party_type,
        "party": doc.party,
        "party_name": doc.party_name,
        "payment_type": doc.payment_type,
        "mode_of_payment": doc.mode_of_payment,
        "paid_amount": flt(doc.paid_amount),
        "received_amount": flt(doc.received_amount),
        "total_allocated_amount": flt(doc.total_allocated_amount),
        "unallocated_amount": flt(doc.unallocated_amount),
        "reference_no": doc.reference_no,
        "reference_date": doc.reference_date,
        "paid_from": doc.paid_from,
        "paid_to": doc.paid_to,
        "remarks": doc.remarks,
        "created_by": owner_name,
        "creation": doc.creation,
        "amended_from": doc.get("amended_from"),
        "items": [
            {
                "reference_doctype": row.reference_doctype,
                "reference_name": row.reference_name,
                "total_amount": flt(row.total_amount),
                "outstanding_amount": flt(row.outstanding_amount),
                "allocated_amount": flt(row.allocated_amount),
            }
            for row in (doc.get("references") or [])
        ],
        "docstatus": doc.docstatus,
    }


@frappe.whitelist()
def cancel_payment_entry(name):
    """Cancel a submitted Payment Entry. Restricted to System Manager, matching
    the Sales/Purchase Invoice cancel gate elsewhere in POS Awesome. ERPNext's
    own Payment Entry controller reverses its GL Entries on cancel."""
    if not is_system_manager():
        frappe.throw(
            _("Only a System Manager or BSP Admin can cancel this document."),
            frappe.PermissionError,
        )

    doc = frappe.get_doc("Payment Entry", name)
    if doc.docstatus != 1:
        frappe.throw(_("Only a submitted document can be cancelled."))

    doc.cancel()
    return {"name": doc.name, "docstatus": doc.docstatus}


@frappe.whitelist()
def delete_cancelled_payment_entry(name):
    """Permanently delete a Draft or Cancelled Payment Entry."""
    if not is_system_manager():
        frappe.throw(
            _("Only a System Manager or BSP Admin can delete Payment Entries."),
            exc=frappe.PermissionError,
        )

    if frappe.db.get_value("Payment Entry", name, "docstatus") not in (0, 2):
        frappe.throw(_("Only a draft or cancelled document can be deleted."))

    frappe.delete_doc("Payment Entry", name)
    return {"name": name}


@frappe.whitelist()
def get_party_outstanding(party, party_type="Customer", company=None):
    """Return total outstanding amount (and row count) for a customer or
    supplier.

    Includes both invoice-based dues (Sales/Purchase Invoice) and dues that
    were posted directly via Journal Entry -- e.g. opening balances brought
    over at data migration instead of through an invoice. See
    _get_unreconciled_journal_dues for how a JE row's outstanding amount is
    derived. `count` powers the "N Outstanding Invoices" label in the
    frontend -- cheap to add here (a single extra COUNT(*) alongside the
    SUM already being computed) rather than a second round trip, and it's
    the true total regardless of how many rows the paginated invoice list
    has loaded so far.
    """
    if not party:
        return {"outstanding": 0, "count": 0}

    company = company or _default_company()
    if party_type == "Supplier":
        doctype = "Purchase Invoice"
        party_field = "supplier"
    else:
        doctype = "Sales Invoice"
        party_field = "customer"

    outstanding, invoice_count = frappe.db.sql(
        f"""
        SELECT COALESCE(SUM(outstanding_amount), 0), COUNT(*)
        FROM `tab{doctype}`
        WHERE {party_field} = %(party)s
          AND docstatus = 1
          AND outstanding_amount != 0
          {("AND company = %(company)s" if company else "")}
        """,
        {"party": party, "company": company},
    )[0]

    journal_dues = _get_unreconciled_journal_dues(
        party=party,
        party_type=party_type,
        company=company,
        include_all_currencies=True,
    )
    outstanding = flt(outstanding) + sum(flt(row.get("outstanding_amount")) for row in journal_dues)
    count = cint(invoice_count) + len(journal_dues)

    return {"outstanding": flt(outstanding), "count": count}


@frappe.whitelist()
def make_payment_direct(
    party,
    party_type,
    company,
    payment_methods,
    posting_date=None,
    selected_invoices=None,
    reference_no=None,
    reference_date=None,
    auto_allocate=False,
    payment_account=None,
    cheque=None,
):
    """Create Payment Entry(ies) with ERPNext-style invoice allocation.

    `cheque` (optional, from the Supplier Payment screen's "Bank / Cheque
    Details" section): {bank_name, cheque_no, payee, cheque_image}. No amount
    of its own -- the amounts come from the payment methods as usual; these
    details are stamped on every Payment Entry this call creates (cheque
    number as reference_no, the rest on custom_cheque_bank / custom_payee /
    custom_cheque_image).
    """
    ensure_can_create(_("create a Payment"))

    # "Accounts" override -- System Manager / BSP Admin only, same feature as
    # the Sales/Purchase Invoice and Expense Claim screens' "Accounts" card.
    # Re-verified here rather than trusted from the client alone; silently
    # dropped (not thrown) for anyone else so a stale/tampered value never
    # blocks an otherwise-valid payment.
    if payment_account and not is_privileged_invoice_viewer():
        payment_account = None

    # Same gate as Fund Transfer creation (see fund_transfer.py's
    # _require_fund_transfer_manager) -- Supplier Payment is a money-out
    # action restricted to BSP Admin/System Manager. The POS frontend already
    # hides the "Supplier Payment" entry points for everyone else; this is
    # the actual enforcement, since a hidden button alone doesn't stop a
    # direct API call.
    if party_type == "Supplier" and not is_privileged_invoice_viewer():
        frappe.throw(
            _("Only a user with the BSP Admin or System Manager role can make a Supplier Payment."),
            frappe.PermissionError,
        )

    if isinstance(payment_methods, str):
        payment_methods = json.loads(payment_methods)
    if isinstance(selected_invoices, str):
        selected_invoices = json.loads(selected_invoices) if selected_invoices else []
    selected_invoices = selected_invoices or []
    auto_allocate = frappe.parse_json(auto_allocate) if isinstance(
        auto_allocate, str
    ) else bool(auto_allocate)

    if not party:
        frappe.throw(_("Party is required"))

    company = company or _default_company()
    if not company:
        frappe.throw(_("Company is required. Please configure a default company."))

    payment_type = "Pay" if party_type == "Supplier" else "Receive"
    posting_date = posting_date or nowdate()

    active_methods = [m for m in (payment_methods or []) if flt(m.get("amount")) > 0]
    cheque_details = _parse_cheque_details(cheque)

    if not active_methods:
        frappe.throw(_("Please enter a payment amount"))

    invoices_to_allocate = _resolve_invoices_for_allocation(
        party, party_type, company, selected_invoices, auto_allocate
    )
    # Payments are kept invoice-wise: no advance / unallocated amount. Anything
    # entered beyond the invoices' outstanding is change handed back, so it is
    # trimmed off the payment methods (last ones first) before the Payment
    # Entries are made.
    active_methods = _cap_methods_to_outstanding(active_methods, invoices_to_allocate, party_type)

    created = []
    remaining_inv = {}

    for method in active_methods:
        mode_of_payment = method.get("mode_of_payment")
        amount = flt(method.get("amount"))

        bank = get_bank_cash_account(company, mode_of_payment)
        if not bank:
            frappe.throw(
                _("No bank/cash account configured for mode of payment: {0}").format(
                    mode_of_payment
                )
            )

        pe = create_payment_entry(
            company=company,
            amount=amount,
            currency=bank.account_currency,
            mode_of_payment=mode_of_payment,
            party=party,
            party_type=party_type,
            payment_type=payment_type,
            reference_no=(cheque_details or {}).get("cheque_no") or reference_no or None,
            reference_date=reference_date or (posting_date if cheque_details else None),
            posting_date=posting_date,
            override_account=payment_account or None,
        )
        for fieldname, value in ((cheque_details or {}).get("fields") or {}).items():
            if value and pe.meta.has_field(fieldname):
                pe.set(fieldname, value)

        if invoices_to_allocate:
            _allocate_payment_references(
                pe,
                party,
                party_type,
                company,
                invoices_to_allocate,
                posting_date,
                remaining_inv,
            )
        if flt(pe.unallocated_amount) > 0.005:
            frappe.throw(
                _("Payment of {0} exceeds the selected invoices' outstanding by {1}. Over payment is not allowed.").format(
                    fmt_money(amount), fmt_money(pe.unallocated_amount)
                )
            )

        pe.insert(ignore_permissions=True)
        pe.submit()
        _attach_cheque_image(pe)
        created.append(pe.name)

    if not created:
        frappe.throw(_("Payment could not be processed"))

    return {"name": created[0], "payments": created}


def _invoices_outstanding_total(invoices, party_type):
    """Net outstanding of the selected invoices / Journal Entry dues
    (returns and debit notes contribute negative amounts) -- re-read from
    the documents, not trusted from the client."""
    total = 0
    for inv in invoices or []:
        voucher_type = inv.get("voucher_type") or (
            "Purchase Invoice" if party_type == "Supplier" else "Sales Invoice"
        )
        inv_no = inv.get("voucher_no") or inv.get("name")
        if not inv_no:
            continue
        if voucher_type == "Journal Entry":
            outstanding = flt(inv.get("outstanding_amount"))
        else:
            outstanding = flt(frappe.db.get_value(voucher_type, inv_no, "outstanding_amount"))
        total += outstanding
    return total


def _cap_methods_to_outstanding(active_methods, invoices, party_type="Customer"):
    """Trim the entered payment-method amounts so their total never exceeds
    the invoices' net outstanding (no over payment / unallocated amount).
    Earlier methods are filled first; methods left with nothing are dropped."""
    if not invoices:
        frappe.throw(_("Please select the invoice(s) to pay. Advance / unallocated payments are not allowed."))

    precision = cint(frappe.db.get_default("currency_precision") or 2)
    budget = flt(_invoices_outstanding_total(invoices, party_type), precision)
    if budget <= 0:
        frappe.throw(_("The selected invoices have no outstanding amount."))

    capped = []
    for method in active_methods:
        if budget <= 0:
            break
        amount = min(flt(method.get("amount"), precision), budget)
        if amount <= 0:
            continue
        capped.append({**method, "amount": amount})
        budget = flt(budget - amount, precision)
    return capped


def _attach_cheque_image(pe):
    """The cheque image is uploaded before the Payment Entry exists, as a
    private file attached to nothing -- which only its uploader can open.
    Attach it to the Payment Entry so anyone who can see the payment can
    open the image too. With a split payment the first entry keeps the
    File; the others just reference the same URL."""
    file_url = pe.get("custom_cheque_image")
    if not file_url:
        return
    file_name = frappe.db.get_value(
        "File", {"file_url": file_url, "attached_to_name": ["in", ["", None]]}, "name"
    )
    if file_name:
        frappe.db.set_value(
            "File",
            file_name,
            {
                "attached_to_doctype": "Payment Entry",
                "attached_to_name": pe.name,
                "attached_to_field": "custom_cheque_image",
            },
        )


def _parse_cheque_details(cheque):
    """Validate the optional "Bank / Cheque Details" section. Returns None
    when nothing was entered."""
    if isinstance(cheque, str):
        cheque = json.loads(cheque) if cheque else None
    cheque = cheque or {}

    bank_name = (cheque.get("bank_name") or "").strip()
    cheque_no = (cheque.get("cheque_no") or "").strip()
    payee = (cheque.get("payee") or "").strip()
    cheque_image = cheque.get("cheque_image") or None
    if not (bank_name or cheque_no or payee or cheque_image):
        return None

    if not bank_name:
        frappe.throw(_("Bank is required when cheque details are entered."))
    if not frappe.db.exists("Bank", bank_name):
        frappe.throw(_("Bank {0} does not exist.").format(bank_name))
    if not cheque_no:
        frappe.throw(_("Check Number is required when cheque details are entered."))
    if payee and not frappe.db.exists("User", payee):
        frappe.throw(_("Payee {0} is not a valid User.").format(payee))

    return {
        "cheque_no": cheque_no,
        "fields": {
            "custom_cheque_bank": bank_name,
            "custom_payee": payee or None,
            "custom_cheque_image": cheque_image,
        },
    }


@frappe.whitelist()
def search_payee_users(txt=None, limit=20):
    """Enabled system users for the Supplier Payment screen's "Payee" picker.
    Same gate as Supplier Payment itself; ignore_permissions because BSP
    Admin users usually can't read the User doctype directly."""
    if not is_privileged_invoice_viewer():
        frappe.throw(_("Not permitted"), frappe.PermissionError)

    filters = {"enabled": 1, "user_type": "System User", "name": ["not in", ["Administrator", "Guest"]]}
    or_filters = None
    if txt:
        like = f"%{txt}%"
        or_filters = {"name": ["like", like], "full_name": ["like", like]}
    return frappe.get_all(
        "User",
        filters=filters,
        or_filters=or_filters,
        fields=["name", "full_name"],
        order_by="full_name asc",
        limit_page_length=min(cint(limit) or 20, 50),
        ignore_permissions=True,
    )


def _accounts_for_payment_warehouse(warehouse):
	accounts = []
	try:
		from bsp_engineering.utils.warehouse_accounts import get_accounts_for_warehouse

		accounts = list(get_accounts_for_warehouse(warehouse) or [])
	except ImportError:
		pass
	return accounts


def _payment_warehouse_or_filters(doctype, warehouse):
	"""Indexed OR filters for a warehouse — avoids materializing PE names."""
	or_filters = [[doctype, "custom_warehouse", "=", warehouse]]
	accounts = _accounts_for_payment_warehouse(warehouse)
	if accounts:
		or_filters.append([doctype, "paid_from", "in", accounts])
		or_filters.append([doctype, "paid_to", "in", accounts])
	return or_filters


def _payment_entries_for_warehouse(warehouse, company=None):
	"""Payment Entries belonging to a warehouse: tagged with it
	(custom_warehouse), or moving money through one of its cash accounts
	(paid_from / paid_to) -- most payments were never tagged, but every
	showroom's cash account maps to its warehouse (same mapping the BSP cash
	reports use). Prefer ``_payment_warehouse_or_filters`` for list queries."""
	accounts = _accounts_for_payment_warehouse(warehouse)

	conditions = ["custom_warehouse = %(warehouse)s"]
	if accounts:
		conditions.append("paid_from IN %(accounts)s")
		conditions.append("paid_to IN %(accounts)s")
	company_condition = "AND company = %(company)s" if company else ""

	return frappe.db.sql_list(
		f"""
		SELECT name FROM `tabPayment Entry`
		WHERE ({" OR ".join(conditions)}) {company_condition}
		""",
		{"warehouse": warehouse, "accounts": tuple(accounts) if accounts else (), "company": company},
	)
