# Copyright (c) 2026, POS Awesome and contributors
# For license information, please see license.txt

import json

import frappe
from frappe import _
from frappe.utils import cint, flt, get_datetime, today

from posawesome.posawesome.utils.warehouse_doc_permissions import is_system_manager
from posawesome.posawesome.api.utils import attach_user_full_names
from posawesome.posawesome.utils.weight import get_total_weight_by_parent

ALLOWED_TRANSITIONS = {
	'Draft': {'Start Production': 'Work In Progress'},
	'Work In Progress': {'Mark Production Complete': 'Production Complete'},
	'Production Complete': {'Cancel': 'Cancelled'},
}


def _parse_json(value):
	if isinstance(value, str):
		return json.loads(value)
	return value


def _resolve_company(pos_profile):
	if isinstance(pos_profile, dict):
		return pos_profile.get('company')
	if pos_profile:
		return frappe.db.get_value('POS Profile', pos_profile, 'company')
	return frappe.defaults.get_user_default('Company') or frappe.db.get_single_value(
		'Global Defaults', 'default_company'
	)


@frappe.whitelist()
def get_default_fg_warehouse(company=None, pos_profile=None):
	"""Company default Finished Goods Warehouse, used to prefill the
	Production Plan's Source/Target Warehouse fields."""
	if not is_system_manager():
		frappe.throw(
			_('Only a System Manager or BSP Admin can view Production Plans.'),
			exc=frappe.PermissionError,
		)

	from posawesome.posawesome.api.boms import _company_default_warehouse

	return _company_default_warehouse(
		'default_fg_warehouse',
		_resolve_company(pos_profile) or company,
	)


@frappe.whitelist()
def search_manufacturable_items(search_text=None, limit=20):
	"""Item search restricted to items with an active default BOM, for the Production
	Plan item picker. Each result carries its default bom_no so the caller doesn't need
	a second lookup.

	The text also matches a BOM ID (e.g. "BOM-00000135-002"). A match on a
	BOM ID returns that exact BOM -- even when it isn't the item's default,
	as long as it is active and submitted -- so a specific BOM can be planned.
	"""
	limit = max(1, min(int(limit or 20), 50))
	bom_ok = 'item.disabled = 0 AND bom.is_active = 1 AND bom.docstatus = 1'
	values = {}
	where_clause = f'{bom_ok} AND bom.is_default = 1'
	if search_text and len(search_text.strip()) >= 2:
		eng_text = search_text.strip()
		ben_text = eng_text
		for e, b in zip(['0', '1', '2', '3', '4', '5', '6', '7', '8', '9'], ['০', '১', '২', '৩', '৪', '৫', '৬', '৭', '৮', '৯']):
			ben_text = ben_text.replace(e, b)

		values['search_eng'] = f'%{eng_text}%'
		values['search_ben'] = f'%{ben_text}%'
		item_match = (
			'(item.name LIKE %(search_eng)s OR item.item_name LIKE %(search_eng)s'
			' OR item.name LIKE %(search_ben)s OR item.item_name LIKE %(search_ben)s)'
		)
		bom_match = 'bom.name LIKE %(search_eng)s'
		where_clause = (
			f'{bom_ok} AND ((bom.is_default = 1 AND ({item_match} OR {bom_match})) OR {bom_match})'
		)

	return frappe.db.sql(
		f"""
		SELECT
			item.name AS item_code,
			item.item_name AS item_name,
			item.item_group AS item_group,
			item.stock_uom AS stock_uom,
			item.custom_default_weigt_of_measure AS custom_default_weigt_of_measure,
			bom.name AS bom_no,
			bom.is_default AS bom_is_default
		FROM `tabItem` item
		INNER JOIN `tabBOM` bom ON bom.item = item.name
		WHERE {where_clause}
		ORDER BY item.item_name ASC, bom.is_default DESC, bom.name ASC
		LIMIT %(limit)s
		""",
		{**values, 'limit': limit},
		as_dict=True,
	)


@frappe.whitelist()
def resolve_scanned_item(barcode):
	"""Resolve a camera-scanned barcode to a manufacturable item for the
	Production Plan item picker -- same universe as search_manufacturable_items
	(item.disabled=0 with an active default BOM).

	Looks up Item Barcode first (the barcode(s) explicitly recorded against an
	item -- an auto-generated one is just the item_code itself, see
	bsp_engineering's ensure_auto_barcode), falling back to an exact item_code
	match for anything scanned that has no Item Barcode row of its own.

	Returns the same shape as one of search_manufacturable_items's rows on
	success, or {"error": <reason>} the frontend can show directly --
	distinguishing "no such item" from "found, but not manufacturable" rather
	than one generic failure message.
	"""
	if not is_system_manager():
		frappe.throw(
			_('Only a System Manager or BSP Admin can view Production Plans.'),
			exc=frappe.PermissionError,
		)

	code = (barcode or '').strip()
	if not code:
		return {'error': _('Empty barcode.')}

	item_code = frappe.db.get_value('Item Barcode', {'barcode': code}, 'parent')
	if not item_code and frappe.db.exists('Item', code):
		item_code = code

	if not item_code:
		return {'error': _('No item found for barcode {0}.').format(code)}

	row = frappe.db.sql(
		"""
		SELECT
			item.name AS item_code,
			item.item_name AS item_name,
			item.item_group AS item_group,
			item.stock_uom AS stock_uom,
			item.custom_default_weigt_of_measure AS custom_default_weigt_of_measure,
			bom.name AS bom_no
		FROM `tabItem` item
		INNER JOIN `tabBOM` bom ON bom.item = item.name
		WHERE item.name = %(item_code)s
			AND item.disabled = 0
			AND bom.is_active = 1
			AND bom.is_default = 1
			AND bom.docstatus = 1
		LIMIT 1
		""",
		{'item_code': item_code},
		as_dict=True,
	)
	if row:
		return row[0]

	if frappe.db.get_value('Item', item_code, 'disabled'):
		return {'error': _('Item {0} is disabled.').format(item_code)}
	return {
		'error': _('Item {0} has no active default BOM, so it cannot be planned for production.').format(
			item_code
		),
	}


@frappe.whitelist()
def get_bom_raw_materials(bom_no, qty=1):
	"""Raw materials (BOM Item rows) for a BOM, scaled to the given quantity, so the
	Production Plan item picker can preview what will be consumed before creating the
	plan."""
	if not is_system_manager():
		frappe.throw(
			_('Only a System Manager or BSP Admin can view Production Plans.'),
			exc=frappe.PermissionError,
		)

	if not bom_no or not frappe.db.exists('BOM', bom_no):
		return []

	company = frappe.db.get_value('BOM', bom_no, 'company')

	from erpnext.manufacturing.doctype.bom.bom import get_bom_items

	items = get_bom_items(bom_no, company, qty=flt(qty) or 1, fetch_exploded=0)
	return [
		{
			'item_code': d.item_code,
			'item_name': d.item_name,
			'qty': flt(d.qty),
			'uom': d.stock_uom,
		}
		for d in items
	]


def _validate_break_plan(source_item, po_items, source_qty):
	"""Each planned item must be a single-material BOM of the bulk item.
	Optional source_qty is the bulk quantity the user intends to break."""
	needed = 0
	for row in po_items:
		materials = frappe.get_all(
			'BOM Item',
			filters={'parent': row.bom_no},
			fields=['item_code', 'qty'],
		)
		if len(materials) != 1 or materials[0].item_code != source_item:
			frappe.throw(
				_('Item {0} is not a break of {1}.').format(row.item_code, source_item),
				title=_('Invalid Break Item'),
			)
		bom_qty = flt(frappe.db.get_value('BOM', row.bom_no, 'quantity')) or 1
		needed += flt(materials[0].qty) * flt(row.planned_qty) / bom_qty
	if not flt(source_qty):
		frappe.throw(_('Qty need is required to complete this break plan.'), title=_('Qty Need Required'))
	if abs(needed - flt(source_qty)) > 0.0001:
		frappe.throw(
			_('Qty need must be {0} of {1}.').format(needed, source_item),
			title=_('Qty Need Mismatch'),
		)
	return needed


def _validate_raw_material_overrides(raw_materials, production_item):
	"""Edited raw material list for the plan's single production item:
	[{"item_code", "qty"}], qty being the total for the whole planned qty.
	Empty/None means "use the BOM as-is"."""
	if not raw_materials:
		return None

	merged = {}
	for row in raw_materials:
		item_code = (row or {}).get('item_code')
		qty = flt(row.get('qty'))
		if not item_code or qty <= 0:
			continue
		if item_code == production_item:
			frappe.throw(_('{0} cannot be a raw material of itself.').format(item_code))
		if not frappe.db.exists('Item', {'name': item_code, 'disabled': 0}):
			frappe.throw(_('Raw material {0} does not exist or is disabled.').format(item_code))
		merged[item_code] = merged.get(item_code, 0) + qty

	if not merged:
		frappe.throw(_('Add at least one raw material with quantity.'), title=_('Raw Materials Required'))
	return [{'item_code': code, 'qty': qty} for code, qty in merged.items()]


@frappe.whitelist()
def create_production_plan(data):
	"""Create a Production Plan (Draft) from POS. Restricted to System Manager."""
	if not is_system_manager():
		frappe.throw(
			_('Only a System Manager or BSP Admin can create a Production Plan.'),
			exc=frappe.PermissionError,
		)

	data = _parse_json(data)
	if not data:
		frappe.throw(_('Production Plan data is required.'))

	items = data.get('items') or []
	if not items:
		frappe.throw(_('Add at least one item.'), title=_('Items Required'))
	break_mode = cint(data.get('break_mode'))
	if len(items) > 1 and not break_mode:
		frappe.throw(_('Only one production item is allowed per plan.'), title=_('Too Many Items'))
	if break_mode and not data.get('source_item'):
		frappe.throw(_('Bulk item is required to break.'), title=_('Item Required'))

	target_warehouse = data.get('target_warehouse')
	if not target_warehouse:
		frappe.throw(_('Target Warehouse is required.'), title=_('Warehouse Required'))

	company = _resolve_company(data.get('pos_profile'))
	if not company:
		frappe.throw(_('Could not determine Company.'))

	posting_date = data.get('posting_date') or today()

	doc = frappe.new_doc('Production Plan')
	doc.company = company
	doc.posting_date = posting_date
	if data.get('source_warehouse'):
		doc.for_warehouse = data.get('source_warehouse')

	for row in items:
		qty = flt(row.get('qty'))
		if qty <= 0:
			continue
		if not row.get('item_code') or not row.get('bom_no'):
			continue
		doc.append('po_items', {
			'item_code': row.get('item_code'),
			'bom_no': row.get('bom_no'),
			'planned_qty': qty,
			'stock_uom': row.get('uom'),
			'warehouse': target_warehouse,
			'planned_start_date': get_datetime(row.get('planned_start_date') or posting_date),
		})

	if not doc.po_items:
		frappe.throw(_('Add at least one item with quantity.'), title=_('Items Required'))

	if break_mode:
		_validate_break_plan(data.get('source_item'), doc.po_items, data.get('source_qty'))
	elif len(doc.po_items) == 1:
		raw_materials = _validate_raw_material_overrides(data.get('raw_materials'), doc.po_items[0].item_code)
		if raw_materials:
			# Read by bsp_engineering's ProductionPlan.create_work_order while this
			# insert() is still running (on_update auto-creates and submits the
			# Work Order), see apply_raw_material_overrides there.
			doc.flags.raw_material_overrides = {doc.po_items[0].item_code: raw_materials}

	doc.flags.ignore_permissions = True
	doc.insert()

	# ERPNext's make_work_order() msgprints "<Work Order> created / No Purchase
	# Orders were created" as a side effect of the insert above (via
	# bsp_engineering's on_update hook) -- drop those; the POS page shows its
	# own confirmation from the values returned here.
	frappe.clear_messages()
	work_orders = frappe.get_all('Work Order', filters={'production_plan': doc.name}, pluck='name')

	return {'name': doc.name, 'workflow_state': doc.workflow_state, 'work_orders': work_orders}


def _available_actions(workflow_state, docstatus):
	actions = list(ALLOWED_TRANSITIONS.get(workflow_state, {}).keys())
	# Legacy rows can carry a workflow_state label that predates the current
	# ALLOWED_TRANSITIONS keys (e.g. "Completed" instead of "Production
	# Complete"), which made Cancel silently disappear for them. Cancel is
	# valid from any submitted, not-yet-cancelled plan regardless of the
	# exact label, so key it off docstatus instead of the state string.
	if docstatus == 1 and workflow_state != 'Cancelled' and 'Cancel' not in actions:
		actions.append('Cancel')
	if docstatus == 0 and workflow_state in DELETABLE_STATES:
		actions.append('Delete')
	return actions


def _enrich_list_row(row):
	row['available_actions'] = _available_actions(row.get('workflow_state'), row.get('docstatus'))
	return row


@frappe.whitelist()
def get_production_plans_list(
	page_start=0,
	page_length=20,
	status=None,
	from_date=None,
	to_date=None,
	item_code=None,
	item_group=None,
	warehouse=None,
	search=None,
):
	"""Paginated, filterable Production Plan list. Restricted to System Manager."""
	if not is_system_manager():
		frappe.throw(
			_('Only a System Manager or BSP Admin can view Production Plans.'),
			exc=frappe.PermissionError,
		)

	doctype = 'Production Plan'
	filters = []
	if status:
		filters.append([doctype, 'workflow_state', '=', status])
	if from_date:
		filters.append([doctype, 'posting_date', '>=', from_date])
	if to_date:
		filters.append([doctype, 'posting_date', '<=', to_date])
	if warehouse:
		filters.append([doctype, 'for_warehouse', '=', warehouse])

	item_doctype = 'Production Plan Item'
	if item_code:
		filters.append([item_doctype, 'item_code', '=', item_code])
	if item_group:
		filters.append([item_doctype, 'item_group', '=', item_group])

	or_filters = None
	if search:
		like = f'%{search}%'
		or_filters = [
			[doctype, 'name', 'like', like],
			[doctype, 'for_warehouse', 'like', like],
		]

	page_start = max(0, int(page_start or 0))
	page_length = max(1, min(int(page_length or 20), 100))

	fields = [
		'name',
		'posting_date',
		'company',
		'for_warehouse',
		'workflow_state',
		'docstatus',
		'total_planned_qty',
		'modified',
		'creation',
		'owner',
		'modified_by',
	]

	rows = frappe.get_list(
		doctype,
		filters=filters,
		or_filters=or_filters,
		fields=fields,
		order_by=f'`tab{doctype}`.creation desc',
		limit_start=page_start,
		limit_page_length=page_length,
		distinct=True,
		ignore_permissions=True,
	)
	rows = [_enrich_list_row(row) for row in rows]
	attach_user_full_names(rows, {'owner': 'owner_name', 'modified_by': 'modified_by_name'})

	weight_by_parent = get_total_weight_by_parent(
		item_doctype, [row['name'] for row in rows], qty_field='planned_qty',
	)
	for row in rows:
		row['total_weight'] = weight_by_parent.get(row['name'], 0.0)

	from posawesome.posawesome.utils.list_query import count_distinct

	total = count_distinct(doctype, filters=filters, or_filters=or_filters)

	from frappe.query_builder import DocType
	from frappe.query_builder.functions import Count

	status_filters = [f for f in filters if not (f[0] == doctype and f[1] == 'workflow_state')]
	status_counts = {
		row.workflow_state: row.count
		for row in frappe.get_list(
			doctype,
			filters=status_filters,
			or_filters=or_filters,
			fields=['workflow_state', Count(DocType(doctype).name).distinct().as_('count')],
			group_by='workflow_state',
			ignore_permissions=True,
			limit_page_length=0,
		)
	}

	return {
		'plans': rows,
		'total': total,
		'has_more': (page_start + page_length) < total,
		'status_counts': status_counts,
	}


@frappe.whitelist()
def get_production_plan_detail(name):
	"""Full detail (header + items) for the Production Plan list's detail page.
	Restricted to System Manager."""
	if not is_system_manager():
		frappe.throw(
			_('Only a System Manager or BSP Admin can view Production Plans.'),
			exc=frappe.PermissionError,
		)

	doc = frappe.get_doc('Production Plan', name)

	# Production Plan Item has no item_name (or weight) field of its own;
	# custom_default_weigt_of_measure lives on the Item master -- look both
	# up in one bulk query.
	item_codes = list({row.item_code for row in doc.po_items if row.item_code})
	item_rows = (
		frappe.get_all(
			'Item',
			filters={'name': ['in', item_codes]},
			fields=['name', 'item_name', 'custom_default_weigt_of_measure'],
		)
		if item_codes
		else []
	)
	item_names = {row.name: row.item_name for row in item_rows}
	weight_by_item = {row.name: flt(row.custom_default_weigt_of_measure) for row in item_rows}

	owner_name = frappe.db.get_value('User', doc.owner, 'full_name') or doc.owner

	items = []
	total_weight = 0.0
	for row in doc.po_items:
		weight = weight_by_item.get(row.item_code, 0.0) * flt(row.planned_qty)
		total_weight += weight
		items.append(
			{
				'item_code': row.item_code,
				'item_name': item_names.get(row.item_code),
				'bom_no': row.bom_no,
				'planned_qty': flt(row.planned_qty),
				'pending_qty': flt(row.get('pending_qty')),
				'produced_qty': flt(row.get('produced_qty')),
				'stock_uom': row.stock_uom,
				'warehouse': row.warehouse,
				'planned_start_date': row.planned_start_date,
				'weight': flt(weight),
			}
		)

	return {
		'raw_materials': _get_plan_raw_materials(doc),
		'name': doc.name,
		'company': doc.company,
		'posting_date': doc.posting_date,
		'for_warehouse': doc.for_warehouse,
		'customer': doc.get('customer'),
		'get_items_from': doc.get('get_items_from'),
		'workflow_state': doc.workflow_state,
		'status': doc.status,
		'total_planned_qty': flt(doc.total_planned_qty),
		'total_produced_qty': flt(doc.get('total_produced_qty')),
		'total_weight': flt(total_weight),
		'created_by': owner_name,
		'creation': doc.creation,
		'amended_from': doc.get('amended_from'),
		'item_count': len(doc.po_items),
		'items': items,
		'docstatus': doc.docstatus,
		'available_actions': _available_actions(doc.workflow_state, doc.docstatus),
	}


def _get_plan_raw_materials(doc):
	"""Raw materials the plan's Work Order(s) will consume -- which can differ
	from the BOM when they were edited at creation -- each with the BOM's own
	qty for comparison (None for a raw material that isn't on the BOM)."""
	from erpnext.manufacturing.doctype.bom.bom import get_bom_items

	work_orders = frappe.get_all(
		'Work Order',
		filters={'production_plan': doc.name, 'docstatus': ['!=', 2]},
		fields=['name', 'bom_no', 'qty', 'company'],
	)
	totals = {}
	bom_qty = {}
	for wo in work_orders:
		for row in frappe.get_all(
			'Work Order Item',
			filters={'parent': wo.name, 'parenttype': 'Work Order'},
			fields=['item_code', 'item_name', 'stock_uom', 'required_qty'],
			order_by='idx asc',
		):
			entry = totals.setdefault(
				row.item_code,
				{'item_code': row.item_code, 'item_name': row.item_name, 'uom': row.stock_uom, 'qty': 0.0},
			)
			entry['qty'] += flt(row.required_qty)
		if wo.bom_no:
			for d in get_bom_items(wo.bom_no, wo.company, qty=flt(wo.qty) or 1, fetch_exploded=0):
				bom_qty[d.item_code] = bom_qty.get(d.item_code, 0.0) + flt(d.qty)

	rows = list(totals.values())
	for row in rows:
		row['bom_qty'] = bom_qty.get(row['item_code'])
	removed = [
		{'item_code': code, 'item_name': frappe.db.get_value('Item', code, 'item_name'), 'bom_qty': qty}
		for code, qty in bom_qty.items()
		if code not in totals
	]
	return {'items': rows, 'removed': removed, 'edited': bool(removed) or any(
		row['bom_qty'] is None or abs(flt(row['bom_qty']) - flt(row['qty'])) > 1e-6 for row in rows
	)}


def _cancel_linked_production_documents(production_plan_name):
	"""Cancel every submitted document this Production Plan produced, in
	dependency order, so raw-material consumption and finished-goods
	production are both reversed in the stock ledger:

	Stock Entry (and Job Card) -> Work Order -> Production Plan.

	Work Order.validate_cancel blocks cancellation while a submitted Stock
	Entry against it still exists, so those must go first. Job Cards aren't
	stock documents and don't block Work Order cancel, but they're still
	"related documents" the user expects cleaned up rather than left
	orphaned against a cancelled Work Order.
	"""
	work_orders = frappe.get_all(
		'Work Order',
		filters={'production_plan': production_plan_name, 'docstatus': 1},
		pluck='name',
	)

	for wo_name in work_orders:
		stock_entries = frappe.get_all(
			'Stock Entry',
			filters={'work_order': wo_name, 'docstatus': 1},
			pluck='name',
		)
		for se_name in stock_entries:
			se_doc = frappe.get_doc('Stock Entry', se_name)
			se_doc.flags.ignore_permissions = True
			se_doc.cancel()

		job_cards = frappe.get_all(
			'Job Card',
			filters={'work_order': wo_name, 'docstatus': 1},
			pluck='name',
		)
		for jc_name in job_cards:
			jc_doc = frappe.get_doc('Job Card', jc_name)
			jc_doc.flags.ignore_permissions = True
			jc_doc.cancel()

		wo_doc = frappe.get_doc('Work Order', wo_name)
		wo_doc.flags.ignore_permissions = True
		wo_doc.cancel()


@frappe.whitelist()
def advance_production_plan_status(name, action):
	"""Transition a Production Plan through Draft -> Work In Progress ->
	Production Complete -> Cancelled. Restricted to System Manager.

	Bypasses the underlying Frappe Workflow's native role check (Manufacturing
	User/Manager) the same way confirm_receipt_from_requisition bypasses Stock
	Entry's workflow for Requisition receipts: submit/cancel with
	ignore_permissions, then set workflow_state via db_set (a raw update, so it
	never re-triggers the workflow's own transition-permission validation).
	"""
	if not is_system_manager():
		frappe.throw(
			_('Only a System Manager or BSP Admin can update Production Plan status.'),
			exc=frappe.PermissionError,
		)

	doc = frappe.get_doc('Production Plan', name)
	if action == 'Cancel':
		# Keyed off docstatus, not the workflow_state label -- see
		# _available_actions for why (legacy "Completed" vs "Production
		# Complete" rows must still be cancellable).
		if doc.docstatus != 1 or doc.workflow_state == 'Cancelled':
			frappe.throw(
				_('Production Plan {0} cannot perform {1} from {2}.').format(
					doc.name, action, doc.workflow_state
				),
				title=_('Invalid Status Change'),
			)
		next_state = 'Cancelled'
	else:
		next_state = (ALLOWED_TRANSITIONS.get(doc.workflow_state) or {}).get(action)
		if not next_state:
			frappe.throw(
				_('Production Plan {0} cannot perform {1} from {2}.').format(
					doc.name, action, doc.workflow_state
				),
				title=_('Invalid Status Change'),
			)

	doc.flags.ignore_permissions = True
	if action == 'Mark Production Complete':
		doc.submit()
	elif action == 'Cancel':
		_cancel_linked_production_documents(doc.name)
		# Cancelling the linked Work Order(s) updates fields (ordered_qty etc.)
		# on this same Production Plan, bumping its modified timestamp -- reload
		# so the in-memory doc's timestamp matches before cancel's own save.
		doc.reload()
		doc.flags.ignore_permissions = True
		doc.cancel()

	doc.db_set('workflow_state', next_state, update_modified=False)
	return {'name': doc.name, 'workflow_state': next_state}


DELETABLE_STATES = ('Draft', 'Work In Progress')


@frappe.whitelist()
def delete_production_plan(name):
	"""Permanently delete a Draft or Work In Progress Production Plan together
	with the Work Order(s) (and Job Cards) auto-created for it.

	Both states are still docstatus 0 on the plan itself -- only "Mark
	Production Complete" submits it -- but bsp_engineering's on_update hook
	has already created and auto-submitted a Work Order, which would
	otherwise be left orphaned. Refused once any submitted Stock Entry exists
	against those Work Orders, since stock has then already moved; such a
	plan has to go through Cancel instead."""
	if not is_system_manager():
		frappe.throw(
			_('Only a System Manager or BSP Admin can delete Production Plans.'),
			exc=frappe.PermissionError,
		)

	doc = frappe.get_doc('Production Plan', name)
	if doc.docstatus != 0 or doc.workflow_state not in DELETABLE_STATES:
		frappe.throw(_('Only a Draft or Work In Progress Production Plan can be deleted.'))

	work_orders = frappe.get_all('Work Order', filters={'production_plan': name}, pluck='name')
	if work_orders and frappe.db.exists(
		'Stock Entry', {'work_order': ['in', work_orders], 'docstatus': 1}
	):
		frappe.throw(
			_('Stock has already been moved for this plan. Cancel it instead of deleting.'),
			title=_('Cannot Delete'),
		)

	for wo_name in work_orders:
		for jc_name in frappe.get_all('Job Card', filters={'work_order': wo_name}, pluck='name'):
			jc_doc = frappe.get_doc('Job Card', jc_name)
			if jc_doc.docstatus == 1:
				jc_doc.flags.ignore_permissions = True
				jc_doc.cancel()
			frappe.delete_doc('Job Card', jc_name, ignore_permissions=True, force=True)

		wo_doc = frappe.get_doc('Work Order', wo_name)
		if wo_doc.docstatus == 1:
			wo_doc.flags.ignore_permissions = True
			wo_doc.cancel()
		# Draft (docstatus 0) Stock Entries left behind by a failed completion
		# attempt still link to the Work Order.
		for se_name in frappe.get_all(
			'Stock Entry', filters={'work_order': wo_name, 'docstatus': 0}, pluck='name'
		):
			frappe.delete_doc('Stock Entry', se_name, ignore_permissions=True, force=True)
		frappe.delete_doc('Work Order', wo_name, ignore_permissions=True, force=True)

	frappe.delete_doc('Production Plan', name, ignore_permissions=True, force=True)
	return {'name': name, 'work_orders': work_orders}


@frappe.whitelist()
def delete_cancelled_production_plan(name):
	"""Permanently delete a Draft or Cancelled Production Plan. A submitted
	(docstatus=1, i.e. Production Complete) plan must be cancelled first.

	A Draft plan may already have an auto-created Work Order (bsp_engineering's
	on_update hook creates one as soon as items are added), and a Cancelled
	plan's Work Orders/Job Cards/Stock Entries still exist -- now cancelled --
	and still link back to this plan, so the link check would otherwise
	always block deletion. force=True skips that check, same as
	delete_cancelled_material_transfer; the linked documents themselves are
	untouched and remain as the audit trail."""
	if not is_system_manager():
		frappe.throw(
			_('Only a System Manager or BSP Admin can delete Production Plans.'),
			exc=frappe.PermissionError,
		)

	doc = frappe.get_doc('Production Plan', name)
	if doc.docstatus not in (0, 2):
		frappe.throw(_('Only a draft or cancelled document can be deleted.'))

	frappe.delete_doc('Production Plan', name, ignore_permissions=True, force=True)
	return {'name': name}
