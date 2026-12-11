# Copyright (c) 2026, POS Awesome contributors
# For license information, please see license.txt

import json

import frappe
from frappe import _
from frappe.utils import cint, flt, nowdate, getdate, now_datetime
from erpnext.accounts.party import get_party_account


from .utils import get_active_pos_profile, get_default_warehouse
from .invoice_processing.creation import _resolve_territory_for_warehouse
from .invoice_processing.returns import (
    get_invoice_for_return,
    prorate_return_additional_discount,
)
from .payment_processing.utils import get_pos_change_account
from .payment_processing.creation import refund_payments_for_return
from posawesome.posawesome.utils.warehouse_doc_permissions import (
	apply_list_warehouse_scope,
	user_can_access_warehouse_scoped_doc,
	ensure_can_create,
	is_privileged_invoice_viewer,
	is_system_manager,
)
from posawesome.posawesome.utils.weight import get_total_weight_by_parent


def _total_paid_from_outstanding(row):
	"""Amount settled against an invoice.

	`paid_amount` is only filled for immediate pay at submit; Payment Entry
	settlements leave it at 0. Use grand_total - outstanding instead.
	"""
	status = row.get("status")
	if status in ("Draft", "Cancelled"):
		return 0.0
	docstatus = row.get("docstatus")
	if docstatus is not None and cint(docstatus) in (0, 2):
		return 0.0
	return flt(row.get("grand_total")) - flt(row.get("outstanding_amount"))


def _resolve_pos_profile(pos_profile):
    if isinstance(pos_profile, dict):
        return pos_profile

    if isinstance(pos_profile, str):
        raw_value = pos_profile.strip()
        if raw_value:
            try:
                decoded = json.loads(raw_value)
            except Exception:
                decoded = raw_value

            if isinstance(decoded, dict):
                return decoded
            if isinstance(decoded, str) and decoded:
                return frappe.get_doc("POS Profile", decoded).as_dict()

    profile = get_active_pos_profile()
    if not profile:
        frappe.throw(_("POS Profile is required to create purchase documents."))
    return profile


def _ensure_allowed(profile, flag, label):
    if not cint(profile.get(flag)):
        frappe.throw(_("{0} is disabled for this POS Profile.").format(label))


def _purchase_invoice_allowed(profile):
    return cint(profile.get("posa_allow_purchase_invoice")) or cint(
        profile.get("posa_allow_purchase_order")
    )


def _ensure_purchase_invoice_allowed(profile):
    if not _purchase_invoice_allowed(profile):
        frappe.throw(_("Purchase Invoice is disabled for this POS Profile."))


def _purchase_invoice_has_custom_is_paid():
    return frappe.db.has_column("Purchase Invoice", "custom_is_paid")


def _resolve_supplier(supplier_value):
    if isinstance(supplier_value, dict):
        supplier_value = (
            supplier_value.get("name")
            or supplier_value.get("supplier_name")
            or supplier_value.get("supplier")
        )

    supplier = str(supplier_value or "").strip()
    if not supplier:
        return None

    if frappe.db.exists("Supplier", supplier):
        return supplier

    supplier_by_label = frappe.db.get_value("Supplier", {"supplier_name": supplier}, "name")
    if supplier_by_label:
        return supplier_by_label

    # Fallback: case-insensitive lookup by name/supplier_name
    ci_match = frappe.db.sql(
        """
        select name
        from `tabSupplier`
        where lower(name) = lower(%s)
           or lower(supplier_name) = lower(%s)
        limit 1
        """,
        (supplier, supplier),
    )
    if ci_match and ci_match[0]:
        return ci_match[0][0]

    return None


def _resolve_buying_price_list():
    buying_price_list = frappe.db.get_single_value("Buying Settings", "buying_price_list")
    if not buying_price_list:
        buying_price_list = frappe.db.get_value("Price List", {"buying": 1}, "name")

    if not buying_price_list:
        # Fallback to standard default if exists
        if frappe.db.exists("Price List", "Standard Buying"):
            buying_price_list = "Standard Buying"

    return buying_price_list


def _resolve_supplier_buying_price_list(supplier):
    """Resolve buying price list for a specific supplier.
    Checks Supplier-level default_price_list first, then falls back
    to the generic buying price list from Buying Settings.
    """
    if not supplier:
        return _resolve_buying_price_list()

    supplier_price_list = frappe.db.get_value("Supplier", supplier, "default_price_list")
    if supplier_price_list:
        is_buying = frappe.db.get_value("Price List", supplier_price_list, "buying")
        if is_buying:
            return supplier_price_list

    return _resolve_buying_price_list()


def _normalize_item_codes(item_codes):
    normalized = []

    def visit(value):
        if isinstance(value, (list, tuple, set)):
            for item in value:
                visit(item)
            return

        if isinstance(value, str):
            code = value.strip()
            if code:
                normalized.append(code)
            return

        if isinstance(value, int) and not isinstance(value, bool):
            normalized.append(value)

    visit(item_codes)
    return normalized


def _upsert_item_price(item_code, price_list, rate, uom=None, buying=False, selling=False):
    if not price_list or rate is None:
        return None

    rate = flt(rate)
    filters = {"item_code": item_code, "price_list": price_list}
    if uom:
        filters["uom"] = uom

    existing = frappe.db.get_value("Item Price", filters, "name")
    if existing:
        doc = frappe.get_doc("Item Price", existing)
        doc.price_list_rate = rate
        doc.flags.ignore_permissions = True
        doc.save()
        return doc.name

    doc = frappe.get_doc(
        {
            "doctype": "Item Price",
            "price_list": price_list,
            "item_code": item_code,
            "price_list_rate": rate,
            "buying": 1 if buying else 0,
            "selling": 1 if selling else 0,
            "uom": uom,
        }
    )
    doc.flags.ignore_permissions = True
    doc.insert()
    return doc.name


def _build_items_map(items):
    items_by_code = {}
    for row in items or []:
        item_code = row.get("item_code")
        if not item_code:
            continue
        items_by_code.setdefault(item_code, []).append(row)
    return items_by_code


def _resolve_input_row(items_by_code, item_code):
    rows = items_by_code.get(item_code)
    if not rows:
        return {}
    return rows.pop(0)


def _create_purchase_receipt(po_doc, payload, default_warehouse, transaction_date):
    receipt_date = payload.get("receipt_date") or payload.get("posting_date") or transaction_date
    receipt = frappe.get_doc(
        {
            "doctype": "Purchase Receipt",
            "supplier": po_doc.supplier,
            "company": po_doc.company,
            "posting_date": receipt_date,
            "currency": po_doc.currency,
        }
    )
    if default_warehouse:
        receipt.set_warehouse = default_warehouse

    items_by_code = _build_items_map(payload.get("items"))

    for po_item in po_doc.items:
        payload_row = _resolve_input_row(items_by_code, po_item.item_code)
        if (
            payload.get("receive")
            and not payload_row.get("received_qty")
            and not payload_row.get("receive_qty")
        ):
            payload_row["receive_qty"] = po_item.qty
            payload_row["received_qty"] = po_item.qty
        received_qty = flt(
            payload_row.get("received_qty")
            or payload_row.get("receive_qty")
            or payload_row.get("qty")
            or po_item.qty
        )
        if received_qty <= 0:
            continue

        receipt.append(
            "items",
            {
                "item_code": po_item.item_code,
                "item_name": po_item.item_name,
                "qty": received_qty,
                "uom": po_item.uom,
                "stock_uom": po_item.stock_uom,
                "conversion_factor": po_item.conversion_factor or 1,
                "rate": po_item.rate,
                "warehouse": po_item.warehouse or default_warehouse,
                "purchase_order": po_doc.name,
                "purchase_order_item": po_item.name,
                "schedule_date": po_item.schedule_date,
            },
        )

    if not receipt.items:
        frappe.throw(_("No items to receive. Please enter received quantities."))

    receipt.flags.ignore_permissions = True
    frappe.flags.ignore_account_permission = True
    receipt.insert()
    receipt.submit()
    return receipt.name


def create_supplier(data):
    ensure_can_create(_("create a Supplier"))
    payload = json.loads(data) if isinstance(data, str) else data

    supplier_name = payload.get("supplier_name") or payload.get("supplier")
    if not supplier_name:
        frappe.throw(_("Supplier name is required."))

    existing = frappe.db.get_value("Supplier", {"supplier_name": supplier_name}, "name")
    if existing:
        return frappe.get_doc("Supplier", existing).as_dict()

    if not (payload.get("mobile_no") or "").strip():
        frappe.throw(_("Mobile Number is required."))

    supplier_group = payload.get("supplier_group") or frappe.db.get_value(
        "Supplier Group", {"is_group": 0}, "name"
    )
    supplier_group = supplier_group or "All Supplier Groups"

    supplier = frappe.get_doc(
        {
            "doctype": "Supplier",
            "supplier_name": supplier_name,
            "supplier_group": supplier_group,
            "supplier_type": payload.get("supplier_type") or "Company",
            "tax_id": payload.get("tax_id"),
            "mobile_no": payload.get("mobile_no"),
            "email_id": payload.get("email_id"),
        }
    )
    supplier.flags.ignore_permissions = True
    supplier.insert()

    address_line1 = payload.get("address_line1")
    if address_line1:
        address = frappe.get_doc(
            {
                "doctype": "Address",
                "address_title": supplier.supplier_name,
                "address_line1": address_line1,
                "address_type": "Shipping",
                "links": [{"link_doctype": "Supplier", "link_name": supplier.name}],
            }
        )
        address.flags.ignore_permissions = True
        # City/country aren't collected in the simplified Create Supplier dialog,
        # but they're mandatory fields on Address - don't block creating the
        # address just because they're blank.
        address.flags.ignore_mandatory = True
        address.insert()

    return supplier.as_dict()


def search_suppliers(search_text=None, limit=20):
    filters = {"disabled": 0}
    or_filters = None
    if search_text:
        like_value = f"%{search_text}%"
        or_filters = {
            "name": ["like", like_value],
            "supplier_name": ["like", like_value],
        }
        if frappe.get_meta("Supplier").has_field("mobile_no"):
            or_filters["mobile_no"] = ["like", like_value]

    fields = ["name", "supplier_name", "supplier_group", "supplier_type", "default_currency"]
    # Mobile number shown under each supplier in the POS search (like the
    # customer search on Sales) and searchable.
    if frappe.get_meta("Supplier").has_field("mobile_no"):
        fields.append("mobile_no")

    suppliers = frappe.get_all(
        "Supplier",
        filters=filters,
        or_filters=or_filters,
        fields=fields,
        order_by="supplier_name asc",
        limit_page_length=limit,
    )
    return suppliers


def get_buying_price_list():
    return _resolve_buying_price_list()


def get_supplier_info(supplier, company=None):
    """Get supplier details including the effective buying price list.

    outstanding_amount is the total due for this supplier -- open Purchase
    Invoices plus any due posted directly via Journal Entry (e.g. a migrated
    opening balance) that was never invoiced, same "Due" concept already
    shown on the Payments > Supplier screen (see
    payment_processing.data.get_outstanding_invoices /
    _get_unreconciled_journal_dues). Company is needed only to resolve the
    Journal Entry side (it scopes which payable account to look at); falls
    back to the user's/site's default company when the caller (the new
    Purchase Invoice screen) doesn't have one yet.
    """
    supplier = _resolve_supplier(supplier)
    if not supplier:
        frappe.throw(_("Supplier not found."))

    supplier_doc = frappe.get_doc("Supplier", supplier)
    buying_price_list = _resolve_supplier_buying_price_list(supplier)

    price_list_currency = None
    if buying_price_list:
        price_list_currency = frappe.db.get_value("Price List", buying_price_list, "currency")

    invoice_outstanding = (
        frappe.db.sql(
            """
            SELECT COALESCE(SUM(outstanding_amount), 0)
            FROM `tabPurchase Invoice`
            WHERE supplier = %s
              AND docstatus = 1
              AND outstanding_amount > 0
            """,
            supplier,
        )[0][0]
        or 0
    )

    journal_outstanding = 0
    resolved_company = company or (
        frappe.defaults.get_user_default("Company") or frappe.defaults.get_global_default("Company")
    )
    if resolved_company:
        from posawesome.posawesome.api.payment_processing.data import _get_unreconciled_journal_dues

        journal_rows = _get_unreconciled_journal_dues(
            party=supplier,
            party_type="Supplier",
            company=resolved_company,
        )
        journal_outstanding = flt(sum(flt(row.get("outstanding_amount")) for row in journal_rows))

    return {
        "supplier": supplier,
        "supplier_name": supplier_doc.supplier_name,
        "supplier_group": supplier_doc.supplier_group,
        "default_currency": supplier_doc.default_currency,
        "buying_price_list": buying_price_list,
        "price_list_currency": price_list_currency,
        "outstanding_amount": flt(flt(invoice_outstanding) + journal_outstanding),
        "invoice_outstanding": flt(invoice_outstanding),
        "journal_outstanding": journal_outstanding,
    }


def get_last_buying_rate(supplier, item_codes, company=None):
    """Get the last buying rate for items from supplier price lists or recent Purchase Invoices."""
    if isinstance(item_codes, str):
        try:
            item_codes = json.loads(item_codes)
        except Exception:
            item_codes = [item_codes]

    item_codes = _normalize_item_codes(item_codes)

    if not item_codes:
        return {}

    result = {}
    resolved_supplier = _resolve_supplier(supplier) if supplier else None

    if resolved_supplier:
        buying_price_list = _resolve_supplier_buying_price_list(resolved_supplier)
        price_list_rates = frappe.get_list(
            "Item Price",
            filters={
                "price_list": buying_price_list,
                "item_code": ["in", item_codes],
                "buying": 1,
            },
            fields=["item_code", "price_list_rate", "uom", "currency"],
        )

        for row in price_list_rates:
            code = row.get("item_code")
            if code and code not in result:
                price_list_currency = row.get("currency")
                if not price_list_currency and buying_price_list:
                    price_list_currency = frappe.db.get_value("Price List", buying_price_list, "currency")
                result[code] = {
                    "rate": row.get("price_list_rate", 0),
                    "currency": price_list_currency,
                    "uom": row.get("uom"),
                    "source": "price_list",
                    "supplier": resolved_supplier,
                }

    supplier_clause = ""
    params = [tuple(item_codes)]
    if resolved_supplier:
        supplier_clause = "AND pi.supplier = %s"
        params.append(resolved_supplier)
    if company:
        supplier_clause += " AND pi.company = %s"
        params.append(company)

    last_pi_items = frappe.db.sql(
        f"""
        SELECT
            ranked.item_code,
            ranked.rate,
            ranked.uom,
            ranked.currency,
            ranked.invoice,
            ranked.posting_date,
            ranked.supplier
        FROM (
            SELECT
                pii.item_code,
                pii.rate,
                pii.uom,
                pi.currency,
                pi.name AS invoice,
                pi.posting_date,
                pi.supplier,
                ROW_NUMBER() OVER (
                    PARTITION BY pii.item_code
                    ORDER BY pi.posting_date DESC, pi.creation DESC
                ) AS rn
            FROM `tabPurchase Invoice Item` pii
            JOIN `tabPurchase Invoice` pi ON pi.name = pii.parent
            WHERE pi.docstatus = 1
              AND pii.item_code IN %s
              {supplier_clause}
        ) ranked
        WHERE ranked.rn = 1
        """,
        tuple(params),
        as_dict=True,
    )

    for row in last_pi_items:
        code = row.get("item_code")
        if code and code not in result:
            result[code] = {
                "rate": row.get("rate", 0),
                "currency": row.get("currency"),
                "uom": row.get("uom"),
                "source": "last_invoice",
                "invoice": row.get("invoice"),
                "posting_date": row.get("posting_date"),
                "supplier": row.get("supplier"),
            }

    return result


def create_purchase_item(data):
    ensure_can_create(_("create an Item"))
    payload = json.loads(data) if isinstance(data, str) else data
    profile = _resolve_pos_profile(payload.get("pos_profile"))
    _ensure_allowed(profile, "posa_allow_create_purchase_items", _("Create items"))

    item_code = payload.get("item_code") or payload.get("item_name")
    item_name = payload.get("item_name") or item_code
    stock_uom = payload.get("stock_uom")

    if not item_code:
        frappe.throw(_("Item code is required."))
    if not stock_uom:
        frappe.throw(_("Stock UOM is required."))

    existing = frappe.db.exists("Item", item_code)
    if existing:
        return frappe.get_doc("Item", item_code).as_dict()

    item_group = payload.get("item_group") or frappe.db.get_value("Item Group", {"is_group": 0}, "name")
    item_group = item_group or "All Item Groups"

    barcode = payload.get("barcode")
    if barcode and frappe.db.exists("Item Barcode", {"barcode": barcode}):
        frappe.throw(_("Barcode {0} already exists.").format(barcode))

    item_doc = frappe.get_doc(
        {
            "doctype": "Item",
            "item_code": item_code,
            "item_name": item_name,
            "item_group": item_group,
            "stock_uom": stock_uom,
            "is_stock_item": 1,
            "disabled": 0,
            "default_warehouse": profile.get("warehouse"),
            "standard_rate": flt(payload.get("buying_price") or 0),
        }
    )

    if barcode:
        item_doc.append("barcodes", {"barcode": barcode})

    item_doc.flags.ignore_permissions = True
    item_doc.flags.ignore_mandatory = True
    item_doc.insert()

    selling_price_list = payload.get("selling_price_list") or profile.get("selling_price_list")
    buying_price_list = payload.get("buying_price_list") or _resolve_buying_price_list()

    selling_price = payload.get("selling_price")
    buying_price = payload.get("buying_price")

    _upsert_item_price(
        item_code,
        selling_price_list,
        selling_price,
        uom=stock_uom,
        selling=True,
    )
    _upsert_item_price(
        item_code,
        buying_price_list,
        buying_price,
        uom=stock_uom,
        buying=True,
    )

    if buying_price is not None:
        item_doc.db_set("standard_rate", flt(buying_price), update_modified=False)

    return {
        "item": item_doc.as_dict(),
        "selling_price_list": selling_price_list,
        "buying_price_list": buying_price_list,
    }


def _get_mode_of_payment_account(mode, company):
    account = frappe.db.get_value(
        "Mode of Payment Account", {"parent": mode, "company": company}, "default_account"
    )
    if not account:
        frappe.throw(
            _("Please set default account for Mode of Payment {0} in company {1}").format(mode, company)
        )
    return account


def _create_payment_entry(reference_doc, payments, company, transaction_date, override_account=None):
    if not payments:
        return []

    created_payments = []
    reference_doc.reload()

    ref_doctype = reference_doc.doctype
    ref_name = reference_doc.name

    if ref_doctype == "Purchase Invoice":
        outstanding_amount = flt(reference_doc.outstanding_amount)
    else:
        outstanding_amount = flt(reference_doc.grand_total)

    if outstanding_amount <= 0:
        return created_payments

    # Every payment method's paid_from is the showroom's POS Profile
    # account_for_change_amount, not each mode of payment's own account --
    # this is what lets accounting be tracked per showroom instead of per
    # payment method. Falls back to the mode of payment's own account only
    # if the POS Profile has no change account configured. `override_account`
    # (System Manager / BSP Admin only -- re-verified by the caller, never
    # trusted from the client alone) takes priority over both when set, so
    # an admin can route this specific payment through a different cash
    # account than the showroom's own default.
    change_account = override_account or get_pos_change_account()

    for pay in payments:
        amount = flt(pay.get("amount"))
        mode = pay.get("mode_of_payment")

        if amount <= 0:
            continue

        paid_from_account = change_account or _get_mode_of_payment_account(mode, company)

        pe = frappe.new_doc("Payment Entry")
        pe.payment_type = "Pay"
        pe.company = company
        pe.posting_date = transaction_date
        pe.mode_of_payment = mode
        pe.party_type = "Supplier"
        pe.party = reference_doc.supplier

        pe.paid_from = paid_from_account

        # Fetch party account
        pe.paid_to = get_party_account("Supplier", reference_doc.supplier, company)
        if not pe.paid_to:
            frappe.throw(_("Please set Default Payable Account in Company {0}").format(company))

        pe.paid_amount = amount
        pe.received_amount = amount
        # Note: If currencies differ, conversion handling is needed.
        # Assuming base currency for simplified POS flow or that user enters converted amount.

        # References
        # Allocate only up to outstanding amount
        allocated_amount = 0
        if outstanding_amount > 0:
            allocated_amount = min(amount, outstanding_amount)
            outstanding_amount -= allocated_amount

        if allocated_amount > 0:
            pe.append(
                "references",
                {
                    "reference_doctype": ref_doctype,
                    "reference_name": ref_name,
                    "allocated_amount": allocated_amount,
                },
            )

        pe.flags.ignore_permissions = True
        pe.insert()
        pe.submit()
        created_payments.append(pe.name)

        if ref_doctype == "Purchase Invoice":
            _record_purchase_payment_split(ref_name, mode, amount, paid_from_account, pe.name, len(created_payments))

    return created_payments


def _record_purchase_payment_split(purchase_invoice, mode_of_payment, amount, account, payment_entry_name, idx):
    """Mirror each created Payment Entry onto the Purchase Invoice as a
    Purchase Invoice Payment Split row, so the per-method breakdown is
    visible on the submitted invoice — Purchase Invoice has no native
    payments-style child table to show this otherwise. Inserted directly as
    a child row since the invoice is already submitted at this point.
    """
    frappe.get_doc(
        {
            "doctype": "Purchase Invoice Payment Split",
            "parent": purchase_invoice,
            "parenttype": "Purchase Invoice",
            "parentfield": "custom_payment_method_split",
            "idx": idx,
            "mode_of_payment": mode_of_payment,
            "amount": amount,
            "account": account,
            "payment_entry": payment_entry_name,
        }
    ).insert(ignore_permissions=True)


def _append_purchase_invoice_items(invoice, items, warehouse, item_map):
    for row in items:
        item_code = row.get("item_code")
        if not item_code:
            continue

        qty = flt(row.get("qty"))
        if qty <= 0:
            continue

        meta = item_map.get(item_code)
        stock_uom = row.get("stock_uom") or (meta.stock_uom if meta else None)
        item_name = row.get("item_name") or (meta.item_name if meta else item_code)
        uom = row.get("uom") or stock_uom
        conversion_factor = flt(row.get("conversion_factor") or 1) or 1

        invoice.append(
            "items",
            {
                "item_code": item_code,
                "item_name": item_name,
                "qty": qty,
                "uom": uom,
                "stock_uom": stock_uom,
                "conversion_factor": conversion_factor,
                "rate": flt(row.get("rate")),
                "warehouse": row.get("warehouse") or warehouse,
            },
        )


def _resolve_purchase_invoice_custom_is_paid(payments, grand_total):
    # Always derive from what was actually entered in the payment dialog --
    # not the "Is Paid" toggle's default (it only seeds the dialog's initial
    # amount, so trusting it here marked invoices "Paid" even when every
    # payment method was left at 0, and worse, let the Purchase Invoice
    # on_submit hook create a full Payment Entry for money never received.
    total_paid = sum(flt(pay.get("amount")) for pay in (payments or []))
    return 1 if total_paid >= flt(grand_total) - 0.001 else 0


def get_editable_purchase_draft(name):
    """A Draft Purchase Invoice this user may load back into the POS form --
    same visibility rule as the Purchase Invoice list (own invoices or ones
    touching a permitted warehouse; System Manager / BSP Admin / BSP Viewer
    see all)."""
    if not name or not frappe.db.exists("Purchase Invoice", name):
        frappe.throw(_("Draft Purchase Invoice {0} was not found.").format(name))
    if not user_can_access_warehouse_scoped_doc(
        "Purchase Invoice", name, "set_warehouse"
    ):
        frappe.throw(_("You are not permitted to open {0}.").format(name), frappe.PermissionError)
    invoice = frappe.get_doc("Purchase Invoice", name)
    if invoice.docstatus != 0:
        frappe.throw(_("{0} is no longer a draft.").format(name))
    return invoice


def _create_purchase_invoice_from_pos(payload):
    ensure_can_create(_("create a Purchase Invoice"))
    profile = _resolve_pos_profile(payload.get("pos_profile"))
    _ensure_purchase_invoice_allowed(profile)

    receive_now = cint(payload.get("receive"))
    if receive_now:
        _ensure_allowed(profile, "posa_allow_purchase_receipt", _("Receive stock"))

    supplier_input = payload.get("supplier")
    if not supplier_input:
        frappe.throw(_("Supplier is required."))

    supplier = _resolve_supplier(supplier_input)
    if not supplier:
        frappe.throw(_("Supplier {0} was not found.").format(supplier_input))

    company = payload.get("company") or profile.get("company") or frappe.defaults.get_default("company")
    if not company:
        frappe.throw(_("Company is required."))

    # "Accounts" override -- System Manager / BSP Admin only. The field is
    # already hidden client-side for everyone else, but that's UX only; a
    # payload claiming an override from a non-privileged session is silently
    # ignored here rather than trusted, so payments still fall back to the
    # POS Profile's own account_for_change_amount for them.
    payment_account_override = payload.get("payment_account")
    if payment_account_override and not is_privileged_invoice_viewer():
        payment_account_override = None

    warehouse = payload.get("warehouse") or profile.get("warehouse") or get_default_warehouse(company)
    transaction_date = (
        payload.get("posting_date")
        or payload.get("transaction_date")
        or nowdate()
    )
    posting_time = payload.get("posting_time")
    schedule_date = payload.get("schedule_date") or transaction_date

    items = payload.get("items") or []
    if not items:
        frappe.throw(_("Purchase Invoice requires at least one item."))

    supplier_doc = frappe.get_doc("Supplier", supplier)
    supplier_currency = supplier_doc.default_currency
    if not supplier_currency:
        supplier_currency = frappe.get_value("Company", company, "default_currency")

    buying_price_list = payload.get("buying_price_list") or _resolve_supplier_buying_price_list(supplier)
    price_list_currency = frappe.get_value("Price List", buying_price_list, "currency")
    if price_list_currency and price_list_currency != supplier_currency:
        alternative_price_list = frappe.db.get_value(
            "Price List", {"currency": supplier_currency, "buying": 1, "enabled": 1}, "name"
        )
        if alternative_price_list:
            buying_price_list = alternative_price_list

    update_stock = cint(payload.get("update_stock"))
    if receive_now:
        update_stock = 1

    header = {
        "supplier": supplier,
        "company": company,
        "posting_date": transaction_date,
        "due_date": schedule_date,
        "currency": supplier_currency,
        "buying_price_list": buying_price_list,
        "update_stock": update_stock,
    }
    draft_name = payload.get("draft_name")
    if draft_name:
        # Finishing a draft loaded back into the POS form: rebuild that same
        # document from the form instead of creating a second invoice.
        invoice = get_editable_purchase_draft(draft_name)
        invoice.update(header)
        invoice.set("items", [])
        # The form is the source of truth: clear what it may have removed.
        invoice.discount_amount = 0
        invoice.remarks = None
        if invoice.meta.has_field("custom_do_number"):
            invoice.custom_do_number = None
    else:
        invoice = frappe.get_doc({"doctype": "Purchase Invoice", **header})

    if posting_time:
        invoice.posting_time = posting_time
        invoice.set_posting_time = 1

    if warehouse:
        invoice.set_warehouse = warehouse

    do_number = payload.get("custom_do_number")
    if do_number and frappe.db.has_column("Purchase Invoice", "custom_do_number"):
        invoice.custom_do_number = do_number

    remarks = payload.get("remarks")
    if remarks:
        invoice.remarks = remarks

    item_codes = [row.get("item_code") for row in items if row.get("item_code")]
    item_map = {}
    if item_codes:
        item_meta = frappe.get_all(
            "Item",
            filters={"name": ["in", item_codes]},
            fields=["name", "item_name", "stock_uom"],
        )
        item_map = {row.name: row for row in item_meta}

    _append_purchase_invoice_items(invoice, items, warehouse, item_map)

    if not invoice.items:
        frappe.throw(_("Purchase Invoice requires at least one item with quantity."))

    # Set territory from warehouse (so invoices are attributed to their warehouse)
    territory = _resolve_territory_for_warehouse(warehouse)
    if territory:
        invoice.territory = territory

    discount_amount = flt(payload.get("discount_amount"))
    if discount_amount:
        invoice.discount_amount = discount_amount
        invoice.apply_discount_on = "Grand Total"

    payments = payload.get("payments") or []
    meaningful_payments = [
        pay for pay in payments if flt(pay.get("amount")) > 0
    ]
    pos_handles_payment = bool(meaningful_payments)

    if _purchase_invoice_has_custom_is_paid():
        # Override custom field default (1) — POS uses custom_is_paid, not is_paid.
        invoice.is_paid = 0
        invoice.custom_is_paid = 0

    invoice.flags.ignore_permissions = True
    frappe.flags.ignore_account_permission = True
    invoice.save()
    # Suppress "Expense Head Changed" toast — expected when update_stock=1 and the
    # item's default expense account differs from the warehouse valuation account.
    frappe.local.message_log[:] = [
        m for m in frappe.local.message_log
        if "Expense Head" not in (m.get("title", "") if isinstance(m, dict) else str(m))
    ]

    # Purchase Invoices always support partial payment from POS.
    total_paid = sum(flt(pay.get("amount")) for pay in meaningful_payments)

    if _purchase_invoice_has_custom_is_paid():
        resolved_is_paid = _resolve_purchase_invoice_custom_is_paid(
            meaningful_payments, invoice.grand_total
        )
        initial_is_paid = 0 if pos_handles_payment else resolved_is_paid
        # Keep in-memory doc aligned with DB before submit. db_set alone left
        # custom_is_paid=1 (field default) on the object while the DB had 0,
        # which caused post-submit is_paid / custom_is_paid validation errors.
        invoice.is_paid = 0
        invoice.custom_is_paid = initial_is_paid
        invoice.save()

    frappe.db.commit()

    try:
        if cint(payload.get("submit", 1)):
            if pos_handles_payment:
                frappe.flags.skip_purchase_invoice_auto_payment = True
            try:
                invoice.submit()
            finally:
                frappe.flags.skip_purchase_invoice_auto_payment = False
            # Suppress "Expense Head Changed" again — validate() re-runs during submit.
            frappe.local.message_log[:] = [
                m for m in frappe.local.message_log
                if "Expense Head" not in (m.get("title", "") if isinstance(m, dict) else str(m))
            ]

        payment_names = []
        if pos_handles_payment:
            invoice.reload()
            payment_names = _create_payment_entry(
                invoice, meaningful_payments, company, transaction_date,
                override_account=payment_account_override,
            )

        if _purchase_invoice_has_custom_is_paid():
            invoice.reload()
            paid_flag = 1 if flt(invoice.outstanding_amount) <= 0.001 else 0
            frappe.db.set_value(
                "Purchase Invoice",
                invoice.name,
                "custom_is_paid",
                paid_flag,
                update_modified=False,
            )

        return {
            "purchase_invoice": invoice.name,
            "purchase_order": invoice.name,
            "payment_entries": payment_names,
        }
    except Exception as err:
        frappe.db.rollback()
        frappe.log_error(frappe.get_traceback(), "POS Awesome Purchase Invoice Submit Failed")
        frappe.throw(
            _("Purchase Invoice {0} has been saved as Draft. Error: {1}").format(
                invoice.name, str(err)
            )
        )


def create_purchase_invoice(data):
    payload = json.loads(data) if isinstance(data, str) else data
    return _create_purchase_invoice_from_pos(payload)


def create_purchase_order(data):
    payload = json.loads(data) if isinstance(data, str) else data
    return _create_purchase_invoice_from_pos(payload)


def get_purchase_invoices_list(
    pos_profile,
    page_start=0,
    page_length=100,
    mine_only=0,
    status=None,
    from_date=None,
    to_date=None,
    item_code=None,
    item_group=None,
    supplier=None,
    warehouse=None,
    do_number=None,
    remarks=None,
    search=None,
    receipt_status=None,
):
    """Paginated, filterable list of purchase invoices for the Invoice List page.

    Purchase Invoice has no pos_profile field, so scope by company instead.
    No docstatus filter on purpose — show invoices of any status (Draft,
    submitted, Cancelled), matching the Status dropdown's own options.
    """
    doctype = "Purchase Invoice"
    profile = _resolve_pos_profile(pos_profile)

    filters = [
        [doctype, "company", "=", profile.get("company")],
    ]
    # Indexed warehouse filter — never materialize thousands of names.
    apply_list_warehouse_scope(
        filters,
        doctype,
        "set_warehouse",
        mine_only=int(mine_only or 0),
    )
    if status:
        filters.append([doctype, "status", "=", status])
    if from_date:
        filters.append([doctype, "posting_date", ">=", from_date])
    if to_date:
        filters.append([doctype, "posting_date", "<=", to_date])
    if supplier:
        filters.append([doctype, "supplier", "=", supplier])
    if warehouse:
        filters.append([doctype, "set_warehouse", "=", warehouse])
    if receipt_status:
        received_names = purchase_invoice_names_for_receipt_status(
            profile.get("company"), receipt_status
        )
        filters.append([doctype, "name", "in", received_names or ["__none__"]])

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
            [doctype, "supplier", "like", like],
        ]
        if has_do_number:
            or_filters.append([doctype, "custom_do_number", "like", like])
        if has_remarks:
            or_filters.append([doctype, "remarks", "like", like])

    page_start = max(0, int(page_start or 0))
    page_length = max(1, min(int(page_length or 100), 200))

    fields = [
        f"`tab{doctype}`.name as name",
        f"`tab{doctype}`.supplier as supplier",
        f"`tab{doctype}`.posting_date as posting_date",
        f"`tab{doctype}`.posting_time as posting_time",
        f"`tab{doctype}`.grand_total as grand_total",
        f"`tab{doctype}`.discount_amount as discount_amount",
        f"`tab{doctype}`.paid_amount as paid_amount",
        f"`tab{doctype}`.outstanding_amount as outstanding_amount",
        f"`tab{doctype}`.status as status",
        f"`tab{doctype}`.currency as currency",
        f"`tab{doctype}`.owner as owner",
        f"`tab{doctype}`.is_return as is_return",
        f"`tab{doctype}`.update_stock as update_stock",
        f"`tab{doctype}`.creation as creation",
    ]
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

    eligible_rows = [
        row for row in rows if row["status"] not in ("Draft", "Cancelled") and not row["is_return"]
    ]
    # update_stock=1 invoices already moved stock directly at submission —
    # Purchase Invoice Item.received_qty is only ever touched by a Purchase
    # Receipt made *against* the invoice (matched via purchase_invoice_item),
    # so it stays 0 here and must not be read as "Not Received".
    deferred_names = [row["name"] for row in eligible_rows if not cint(row.get("update_stock"))]
    receipt_statuses = get_receipt_statuses(deferred_names)
    for row in rows:
        row["receipt_status"] = None
        row["paid_amount"] = _total_paid_from_outstanding(row)
    for row in eligible_rows:
        if cint(row.get("update_stock")):
            row["receipt_status"] = "Received"
        else:
            row["receipt_status"] = receipt_statuses.get(row["name"])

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


def get_purchase_invoice_detail(name):
    """Full detail (header + items) for the Purchase Invoice list's detail page."""
    doc = frappe.get_doc("Purchase Invoice", name)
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
    from posawesome.posawesome.api.invoice_processing.fulfillment_qty import (
        get_linked_returns,
        get_returned_qty_by_invoice_item,
        remaining_fulfillment_qty,
    )

    returned_by_item = {}
    linked_returns = []
    if not cint(doc.is_return):
        returned_by_item = get_returned_qty_by_invoice_item(
            "Purchase Invoice", [doc.name]
        ).get(doc.name, {})
        linked_returns = get_linked_returns("Purchase Invoice", doc.name)

    total_weight = 0.0
    items = []
    for row in doc.items:
        weight = flt(weight_by_item.get(row.item_code)) * flt(row.qty)
        total_weight += weight
        returned_qty = flt(returned_by_item.get(row.name, 0))
        # update_stock=1 already moved stock at submit — treat as fully received.
        received_qty = (
            flt(row.qty) if cint(doc.update_stock) else flt(row.received_qty)
        )
        not_received_qty = (
            0.0
            if cint(doc.is_return)
            else remaining_fulfillment_qty(row.qty, received_qty, returned_qty)
        )
        items.append(
            {
                "item_code": row.item_code,
                "item_name": row.item_name,
                "qty": flt(row.qty),
                "returned_qty": returned_qty,
                "received_qty": received_qty,
                "not_received_qty": not_received_qty,
                "uom": row.uom,
                "rate": flt(row.rate),
                "amount": flt(row.amount),
                "warehouse": row.get("warehouse"),
                "weight": flt(weight),
            }
        )

    # Supplier's mobile and *total* current outstanding (all open invoices +
    # Journal Entry dues, same figure as the new Purchase Invoice screen) --
    # not just this one invoice's outstanding_amount.
    supplier_mobile = frappe.db.get_value("Supplier", doc.supplier, "mobile_no") or doc.get("contact_mobile")
    supplier_outstanding = flt(
        get_supplier_info(doc.supplier, company=doc.company).get("outstanding_amount")
    )

    return {
        "name": doc.name,
        "supplier": doc.supplier,
        "supplier_name": doc.get("supplier_name"),
        "supplier_mobile": supplier_mobile,
        "supplier_outstanding": supplier_outstanding,
        "posting_date": doc.posting_date,
        "creation": doc.creation,
        "posting_time": doc.posting_time,
        "due_date": doc.get("due_date"),
        "status": doc.status,
        "currency": doc.currency,
        "company": doc.company,
        "warehouse": doc.get("set_warehouse"),
        "territory": doc.get("territory"),
        "update_stock": doc.get("update_stock"),
        "custom_do_number": doc.get("custom_do_number"),
        "net_total": flt(doc.net_total),
        "total_qty": flt(doc.total_qty),
        "total_weight": flt(total_weight),
        "discount_amount": flt(doc.get("discount_amount")),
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
        "is_return": doc.is_return,
        "return_against": doc.get("return_against"),
        "remarks": doc.get("remarks"),
        "owner": owner_name,
        "created_by": owner_name,
        "last_modified_by": frappe.db.get_value("User", doc.modified_by, "full_name") or doc.modified_by,
        "modified": doc.modified,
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


NOT_RECEIVED = "Not Received"
PARTLY_RECEIVED = "Partly Received"
RECEIVED = "Received"


def purchase_invoice_names_for_receipt_status(company, receipt_status):
    """Submitted, non-return Purchase Invoice names whose receipt status matches.

    Mirrors get_receipt_statuses, including update_stock invoices, which are
    Received even though received_qty stays 0.
    """
    if receipt_status not in (NOT_RECEIVED, PARTLY_RECEIVED, RECEIVED) or not company:
        return []

    rows = frappe.db.sql(
        """
        SELECT pi.name,
               IFNULL(pi.update_stock, 0) AS update_stock,
               COALESCE(SUM(pii.qty), 0) AS total_qty,
               COALESCE(SUM(pii.received_qty), 0) AS total_received
        FROM `tabPurchase Invoice` pi
        INNER JOIN `tabPurchase Invoice Item` pii ON pii.parent = pi.name
        WHERE pi.docstatus = 1
          AND IFNULL(pi.is_return, 0) = 0
          AND pi.company = %(company)s
        GROUP BY pi.name, pi.update_stock
        """,
        {"company": company},
        as_dict=True,
    )
    from posawesome.posawesome.api.invoice_processing.fulfillment_qty import (
        get_returned_qty_totals,
    )

    returned_totals = get_returned_qty_totals(
        "Purchase Invoice", [row.name for row in rows]
    )
    names = []
    for row in rows:
        if cint(row.update_stock):
            status = RECEIVED
        else:
            net_qty = flt(row.total_qty) - flt(returned_totals.get(row.name, 0))
            status = _receipt_status_from_qty(net_qty, flt(row.total_received))
        if status == receipt_status:
            names.append(row.name)
    return names


def _receipt_status_from_qty(net_qty, total_received):
    if net_qty <= 0.0001:
        return RECEIVED
    if total_received <= 0.0001:
        return NOT_RECEIVED
    if total_received + 0.0001 < net_qty:
        return PARTLY_RECEIVED
    return RECEIVED


def get_receipt_statuses(names):
    """Bulk receipt status for a set of Purchase Invoice names.

    Returns {name: "Not Received"|"Partly Received"|"Received"}. Callers are
    expected to have already excluded Draft/Cancelled/return rows — this only
    looks at quantities. Returned qty is subtracted from the receivable total.
    """
    if not names:
        return {}

    from posawesome.posawesome.api.invoice_processing.fulfillment_qty import (
        get_returned_qty_totals,
    )

    totals = frappe.db.get_all(
        "Purchase Invoice Item",
        filters={"parent": ["in", names]},
        fields=[
            "parent",
            {"SUM": "qty", "as": "total_qty"},
            {"SUM": "received_qty", "as": "total_received"},
        ],
        group_by="parent",
    )
    returned_totals = get_returned_qty_totals("Purchase Invoice", names)

    statuses = {}
    for row in totals:
        net_qty = flt(row.total_qty) - flt(returned_totals.get(row.parent, 0))
        statuses[row.parent] = _receipt_status_from_qty(
            net_qty, flt(row.total_received)
        )
    return statuses


@frappe.whitelist()
def get_items_by_do_number(do_number, warehouse=None, company=None):
    """Items actually received under a DO Number, capped by current stock.

    For every submitted, non-return Purchase Invoice carrying this
    ``custom_do_number``, sum each item's *actually received* quantity:
    - update_stock=1 invoices moved stock directly at submission, so the
      full invoiced ``qty`` counts as received (see the comment on
      `get_receipt_statuses` above — ``received_qty`` itself stays 0 for
      these rows since no Purchase Receipt was made against them).
    - update_stock=0 invoices only count whatever ``received_qty`` a
      Purchase Receipt has actually posted against them so far, which may
      be a partial amount, or zero if nothing has been received yet.

    Items with no received quantity at all are left out entirely (never
    part of this DO's delivery). Items that were received but have none
    left in ``warehouse`` right now are reported separately as
    unavailable rather than added with a zero/negative quantity. Everything
    else is capped to ``min(received_qty, current warehouse stock)`` so a
    sale can never draw down more of this DO's batch than physically
    remains on the shelf.
    """
    do_number = (do_number or "").strip()
    if not do_number:
        return {"items": [], "unavailable": []}
    if not frappe.db.has_column("Purchase Invoice", "custom_do_number"):
        return {"items": [], "unavailable": []}

    filters = {
        "custom_do_number": do_number,
        "docstatus": 1,
        "is_return": 0,
    }
    if company:
        filters["company"] = company

    invoices = frappe.get_all(
        "Purchase Invoice",
        filters=filters,
        fields=["name", "update_stock"],
    )
    if not invoices:
        return {"items": [], "unavailable": []}

    update_stock_by_name = {row.name: cint(row.update_stock) for row in invoices}

    rows = frappe.get_all(
        "Purchase Invoice Item",
        filters={"parent": ["in", list(update_stock_by_name.keys())]},
        fields=["parent", "item_code", "item_name", "qty", "received_qty"],
    )

    received_by_item = {}
    name_by_item = {}
    for row in rows:
        effective_received = flt(row.qty) if update_stock_by_name.get(row.parent) else flt(row.received_qty)
        if effective_received <= 0:
            continue
        received_by_item[row.item_code] = received_by_item.get(row.item_code, 0) + effective_received
        name_by_item.setdefault(row.item_code, row.item_name)

    items = []
    unavailable = []
    for item_code, received_qty in received_by_item.items():
        stock_qty = 0
        if warehouse:
            stock_qty = flt(
                frappe.db.get_value(
                    "Bin", {"item_code": item_code, "warehouse": warehouse}, "actual_qty"
                )
                or 0
            )
        qty = min(received_qty, stock_qty)
        item_name = name_by_item.get(item_code)
        if qty <= 0:
            unavailable.append(
                {
                    "item_code": item_code,
                    "item_name": item_name,
                    "received_qty": received_qty,
                    "stock_qty": stock_qty,
                }
            )
            continue
        items.append(
            {
                "item_code": item_code,
                "item_name": item_name,
                "qty": qty,
                "received_qty": received_qty,
                "stock_qty": stock_qty,
            }
        )

    return {"items": items, "unavailable": unavailable}


@frappe.whitelist()
def get_purchase_invoice_for_receipt(invoice_name):
    """Purchase Invoice items with remaining (unreceived, non-returned) quantity."""
    from posawesome.posawesome.api.invoice_processing.fulfillment_qty import (
        get_returned_qty_by_invoice_item,
        remaining_fulfillment_qty,
    )

    doc = frappe.get_doc("Purchase Invoice", invoice_name)
    if doc.docstatus != 1:
        frappe.throw(_("Only a submitted invoice can be received."))
    if doc.is_return:
        frappe.throw(_("This document is a return and cannot be received."))
    if cint(doc.update_stock):
        frappe.throw(_("This invoice already moved stock directly and has nothing left to receive."))

    returned = get_returned_qty_by_invoice_item(
        "Purchase Invoice", [doc.name]
    ).get(doc.name, {})

    rows = []
    for row in doc.items:
        remaining = remaining_fulfillment_qty(
            row.qty, row.received_qty, returned.get(row.name, 0)
        )
        if remaining <= 0.0001:
            continue
        rows.append(
            {
                "name": row.name,
                "item_code": row.item_code,
                "item_name": row.item_name,
                "uom": row.uom,
                "qty": remaining,
            }
        )
    return {"name": doc.name, "items": rows}


@frappe.whitelist()
def create_purchase_receipt(invoice, doctype=None, items=None):
    """Create and submit a Purchase Receipt against a submitted Purchase
    Invoice whose stock hasn't been (fully) moved yet, using ERPNext's own
    `make_purchase_receipt` mapper so references, taxes, and party details
    match what the standard desk "Create > Purchase Receipt" action would
    produce.

    When `items` is omitted, every remaining item is received in full
    (make_purchase_receipt's own default). When provided, it must be a list of
    {"row_name": <source Purchase Invoice Item row name>, "qty": <positive qty>}
    and only those rows/quantities are received — see create_purchase_return's
    docstring for why `row_name` (the source row's own docname) is used
    instead of item_code."""
    from erpnext.accounts.doctype.purchase_invoice.purchase_invoice import make_purchase_receipt

    if doctype and doctype != "Purchase Invoice":
        frappe.throw(_("Only a Purchase Invoice can be received."))

    source = frappe.get_doc("Purchase Invoice", invoice)
    if source.docstatus != 1:
        frappe.throw(_("Only a submitted invoice can be received."))
    if source.is_return:
        frappe.throw(_("This document is a return and cannot be received."))
    if cint(source.update_stock):
        frappe.throw(_("This invoice already moved stock directly and has nothing left to receive."))

    from posawesome.posawesome.api.invoice_processing.fulfillment_qty import (
        get_returned_qty_by_invoice_item,
        remaining_fulfillment_qty,
    )

    if isinstance(items, str):
        items = frappe.parse_json(items)

    returned = get_returned_qty_by_invoice_item(
        "Purchase Invoice", [source.name]
    ).get(source.name, {})
    remaining_by_row = {
        row.name: remaining_fulfillment_qty(
            row.qty, row.received_qty, returned.get(row.name, 0)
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
                frappe.throw(_("Item row {0} is not receivable.").format(row_name))
            if qty > max_qty + 0.0001:
                frappe.throw(_("Cannot receive more than the remaining quantity for {0}.").format(row_name))
            selected_qty_by_row[row_name] = qty

        if not selected_qty_by_row:
            frappe.throw(_("Select at least one item to receive."))
    else:
        selected_qty_by_row = {
            row_name: qty
            for row_name, qty in remaining_by_row.items()
            if qty > 0.0001
        }
        if not selected_qty_by_row:
            frappe.throw(_("Nothing left to receive after returns."))

    receipt_doc = make_purchase_receipt(invoice)

    if selected_qty_by_row is not None:
        kept_rows = []
        for row in receipt_doc.items:
            source_row_name = row.get("purchase_invoice_item")
            if source_row_name in selected_qty_by_row:
                new_qty = selected_qty_by_row[source_row_name]
                row.qty = new_qty
                row.received_qty = new_qty
                row.stock_qty = new_qty * flt(row.conversion_factor or 1)
                row.amount = new_qty * flt(row.rate)
                row.base_amount = new_qty * flt(row.rate) * flt(receipt_doc.conversion_rate or 1)
                kept_rows.append(row)
        if not kept_rows:
            frappe.throw(_("None of the selected items could be matched to the original invoice."))
        receipt_doc.set("items", kept_rows)

    receipt_doc.insert()
    receipt_doc.submit()
    return {"name": receipt_doc.name}


def search_items(search_text=None, limit=20, page_start=0):
    limit = max(1, min(int(limit or 20), 500))
    page_start = max(0, int(page_start or 0))
    filters = {"disabled": 0}
    or_filters = None
    if search_text:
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

    items = frappe.get_all(
        "Item",
        filters=filters,
        or_filters=or_filters,
        fields=["name", "item_name", "stock_uom", "standard_rate", "custom_default_weigt_of_measure"],
        limit_start=page_start,
        limit_page_length=limit,
        order_by="name asc",
    )
    item_codes = [it.get("name") for it in items if it.get("name")]
    uom_rows = []
    bin_rows = []
    if item_codes:
        uom_rows = frappe.get_all(
            "UOM Conversion Detail",
            filters={"parent": ["in", item_codes]},
            fields=["parent", "uom", "conversion_factor"],
        )
        bin_rows = frappe.get_all(
            "Bin",
            filters={"item_code": ["in", item_codes]},
            fields=["item_code", "actual_qty"],
        )

    uom_map = {}
    for row in uom_rows:
        uom_map.setdefault(row.parent, []).append(
            {"uom": row.uom, "conversion_factor": row.conversion_factor}
        )

    qty_map = {}
    for row in bin_rows:
        qty_map[row.item_code] = qty_map.get(row.item_code, 0) + (row.actual_qty or 0)

    results = []
    for it in items:
        item_code = it.get("name")
        stock_uom = it.get("stock_uom")
        uoms = uom_map.get(item_code, [])
        if stock_uom and not any(u.get("uom") == stock_uom for u in uoms):
            uoms.append({"uom": stock_uom, "conversion_factor": 1})
        results.append(
            {
                "item_code": item_code,
                "item_name": it.get("item_name"),
                "stock_uom": stock_uom,
                "item_uoms": uoms,
                "standard_rate": it.get("standard_rate"),
                "actual_qty": qty_map.get(item_code, 0),
            }
        )
    return results


def _create_purchase_invoice(po_doc, payload, default_warehouse, transaction_date, receipt_doc=None):
    invoice_date = payload.get("invoice_date") or payload.get("invoice_posting_date") or transaction_date
    invoice = frappe.get_doc(
        {
            "doctype": "Purchase Invoice",
            "supplier": po_doc.supplier,
            "company": po_doc.company,
            "posting_date": invoice_date,
            "purchase_order": po_doc.name,
            "currency": payload.get("currency") or po_doc.currency,
        }
    )
    if default_warehouse:
        invoice.set_warehouse = default_warehouse

    items_by_code = _build_items_map(payload.get("items"))
    receipt_items = (
        {item.purchase_order_item: item for item in (receipt_doc.items or [])} if receipt_doc else {}
    )
    for po_item in po_doc.items:
        payload_row = _resolve_input_row(items_by_code, po_item.item_code)
        qty = flt(payload_row.get("qty") or po_item.qty)
        if qty <= 0:
            continue
        invoice_item = {
            "item_code": po_item.item_code,
            "item_name": po_item.item_name,
            "qty": qty,
            "uom": po_item.uom,
            "stock_uom": po_item.stock_uom,
            "conversion_factor": po_item.conversion_factor or 1,
            "rate": po_item.rate,
            "warehouse": po_item.warehouse or default_warehouse,
            "purchase_order": po_doc.name,
            "po_detail": po_item.name,
            "schedule_date": po_item.schedule_date,
        }
        receipt_item = receipt_items.get(po_item.name)
        if receipt_item and receipt_doc:
            invoice_item["purchase_receipt"] = receipt_doc.name
            invoice_item["pr_detail"] = receipt_item.name
        invoice.append("items", invoice_item)

    if not invoice.items:
        frappe.throw(_("No items to invoice. Please ensure there are items on the Purchase Order."))

    invoice.flags.ignore_permissions = True
    frappe.flags.ignore_account_permission = True
    invoice.insert()
    invoice.submit()
    return invoice.name


@frappe.whitelist()
def cancel_purchase_invoice(invoice):
    """Cancel a submitted Purchase Invoice. Restricted to System Manager /
    BSP Admin so front-line POS users can't reverse a purchase's stock/
    payment/GL effects."""
    if not is_system_manager():
        frappe.throw(
            _("Only a System Manager or BSP Admin can cancel this document."),
            frappe.PermissionError,
        )

    doc = frappe.get_doc("Purchase Invoice", invoice)
    if doc.docstatus != 1:
        frappe.throw(_("Only a submitted document can be cancelled."))

    doc.cancel()
    return {"name": doc.name, "status": doc.status}


@frappe.whitelist()
def delete_cancelled_purchase_invoice(invoice):
    """Permanently delete a Purchase Invoice, but only once it is Cancelled —
    submitted/draft documents must go through cancel_purchase_invoice first."""
    if frappe.db.get_value("Purchase Invoice", invoice, "docstatus") != 2:
        frappe.throw(_("Only a cancelled document can be deleted."))

    frappe.delete_doc("Purchase Invoice", invoice)
    return {"name": invoice}


def _apply_purchase_return_deduction(row, deduction_percentage):
    """Reduce a return row's rate by deduction_percentage (0-100), e.g. 60 on
    a 100 rate item returns it at 40. See invoices._apply_return_deduction
    (the Sales Invoice/POS Invoice equivalent) for the full rationale."""
    base_rate = flt(row.get("rate"))
    new_rate = base_rate - (base_rate * flt(deduction_percentage) / 100)
    row.discount_percentage = deduction_percentage
    row.rate = new_rate
    row.amount = flt(row.qty) * new_rate


@frappe.whitelist()
def create_purchase_return(invoice, items=None):
    """Create and submit a return against a submitted Purchase Invoice using
    ERPNext's own return-mapping logic (make_return_doc), so stock, payments,
    and GL entries are reversed exactly as ERPNext does natively.

    When `items` is omitted, every item is returned at its full remaining
    quantity (today's behavior, unchanged). When provided, it must be a list
    of {"row_name": <original item row name>, "qty": <positive qty>,
    "deduction_percentage": <0-100, optional>} and only those rows/quantities
    are returned — see create_sales_return's docstring for why `row_name`
    (the source row's own docname) is used instead of item_code, and for what
    deduction_percentage does to the row's rate."""
    from erpnext.controllers.sales_and_purchase_return import make_return_doc

    source = frappe.get_doc("Purchase Invoice", invoice)
    if source.docstatus != 1:
        frappe.throw(_("Only a submitted document can be returned."))
    if source.is_return:
        frappe.throw(_("This document is already a return."))

    if isinstance(items, str):
        items = frappe.parse_json(items)

    selected_by_row = None
    if items:
        fresh = get_invoice_for_return(invoice, source.get("pos_profile"), "Purchase Invoice")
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

    return_doc = make_return_doc("Purchase Invoice", invoice)

    if selected_by_row is not None:
        kept_rows = []
        for row in return_doc.items:
            source_row_name = row.get("purchase_invoice_item")
            selection = selected_by_row.get(source_row_name)
            if selection:
                # make_return_doc set qty (and received_qty/rejected_qty) to
                # the full negated remaining amount; scale received/rejected
                # by the same ratio we're shrinking qty by, or ERPNext's own
                # "Received Qty must be equal to Accepted + Rejected Qty"
                # validation rejects the return.
                original_qty = flt(row.qty)
                new_qty = -selection["qty"]
                ratio = (new_qty / original_qty) if original_qty else 0
                row.qty = new_qty
                if row.get("received_qty") is not None:
                    row.received_qty = flt(row.received_qty) * ratio
                if row.get("rejected_qty") is not None:
                    row.rejected_qty = flt(row.rejected_qty) * ratio
                if selection["deduction_percentage"]:
                    _apply_purchase_return_deduction(row, selection["deduction_percentage"])
                kept_rows.append(row)
        if not kept_rows:
            frappe.throw(_("None of the selected items could be matched to the original invoice."))
        return_doc.set("items", kept_rows)
    # make_return_doc otherwise just copies the source invoice's own
    # naming_series, so a return would be indistinguishable from a regular
    # purchase in the numbering sequence.
    return_doc.naming_series = "ACC-PINV-RET-.YYYY.-"
    # Purchase Invoice's posting_date field is copied from the source (unlike
    # Sales Invoice, its no_copy isn't set), but posting_time is not (defaults
    # to "Now"'s time-of-day). That mismatch -- source's date + this moment's
    # time -- reads as *before* the source whenever the return happens to be
    # created earlier in the day than the original posting_time, and
    # ERPNext's own return validation rejects it ("Posting timestamp must be
    # after ..."). Pin both to the current moment so the return is always at
    # or after the (already-submitted, i.e. past) source.
    now = now_datetime()
    return_doc.set_posting_time = 1
    return_doc.posting_date = now.date()
    return_doc.posting_time = now.time()
    if not return_doc.get("set_warehouse"):
        return_doc.set_warehouse = source.get("set_warehouse") or next(
            (
                row.warehouse
                for row in (return_doc.items or [])
                if row.get("warehouse")
            ),
            None,
        )
    prorate_return_additional_discount(source, return_doc)
    return_doc.insert()
    return_doc.submit()
    # PR restock for buy→receive→return is handled on Purchase Invoice
    # on_submit (bsp_engineering.doc_events.invoice.restock_on_return).

    try:
        refunded_payment_entries = refund_payments_for_return(source, return_doc, "Purchase Invoice")
    except Exception:
        # See invoices.create_sales_return's identical try/except for why a
        # refund failure here must not roll back the already-submitted
        # return itself.
        refunded_payment_entries = []
        frappe.log_error(
            title="Return payment refund failed",
            message=frappe.get_traceback(),
        )

    return {"name": return_doc.name, "refunded_payment_entries": refunded_payment_entries}
