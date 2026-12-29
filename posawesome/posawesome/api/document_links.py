# Copyright (c) 2026, POS Awesome and contributors
# For license information, please see license.txt

from urllib.parse import quote

import frappe

API = 'posawesome.posawesome.api.'

# doctype -> (route base, detail endpoint). Keep in sync with
# frontend/src/posapp/utils/reportDocumentLinks.js.
DETAIL_PAGES = {
	'Sales Invoice': ('/sales-invoices', 'invoices.get_sales_invoice_detail'),
	'POS Invoice': ('/sales-invoices', 'invoices.get_sales_invoice_detail'),
	'Purchase Invoice': ('/purchase-invoices', 'purchase_invoices.get_purchase_invoice_detail'),
	'Payment Entry': ('/payments', 'payment_entry.get_payment_entry_detail'),
	'Expense Claim': ('/expenses', 'expense_claims.get_expense_claim_detail'),
	'BSP Daily Deposit': ('/deposits', 'bsp_daily_deposit.get_daily_deposit_detail'),
	'Requisition': ('/requisitions', 'requisitions.get_requisition_detail'),
	'Material Transfer': ('/material-transfers', 'material_transfers.get_material_transfer_detail'),
	'Production Requirement': (
		'/production-requirements',
		'production_requirements.get_production_requirement_detail',
	),
	'Production Plan': ('/production-plans', 'production_plans.get_production_plan_detail'),
	'BOM': ('/boms', 'boms.get_bom_detail'),
	'Molding Daily Production': ('/molding-production', 'molding.get_daily_production_detail'),
	'Molding Weekly Wastage': ('/molding-wastage', 'molding.get_weekly_wastage_detail'),
	'Stock Entry': (None, 'stock_entries.get_stock_entry_detail'),
}

STOCK_ENTRY_ROUTES = {
	'Material Issue': '/material-issues',
	'Material Receipt': '/material-receipts',
}


@frappe.whitelist()
def get_pos_detail_route(doctype: str, name: str):
	"""POS detail route for a document linked from a report, or None when
	POS has no page for it or this user cannot open it there."""
	page = DETAIL_PAGES.get(doctype)
	if not page or not name:
		return None
	base, endpoint = page

	try:
		if not frappe.db.exists(doctype, name):
			return None

		kwargs = {}
		suffix = ''
		if doctype == 'POS Invoice':
			kwargs['doctype'] = doctype
			suffix = '?doctype=POS+Invoice'
		elif doctype == 'Stock Entry':
			base = STOCK_ENTRY_ROUTES.get(frappe.db.get_value(doctype, name, 'purpose'))
			if not base:
				return None
		elif doctype == 'Payment Entry' and frappe.get_meta(doctype).has_field('custom_fund_transfer'):
			payment_type, is_transfer = frappe.db.get_value(
				doctype, name, ['payment_type', 'custom_fund_transfer']
			)
			if is_transfer and payment_type == 'Internal Transfer':
				base, endpoint = '/fund-transfer', 'fund_transfer.get_fund_transfer_detail'

		if not frappe.get_attr(API + endpoint)(name, **kwargs):
			return None
	except Exception:
		return None
	finally:
		frappe.clear_messages()

	return f'{base}/{quote(str(name), safe="")}{suffix}'
