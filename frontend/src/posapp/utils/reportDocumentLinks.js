// Opening documents linked from a report in the same tab, and bringing the
// user back to the report as they left it.

// Keep in sync with DETAIL_PAGES in posawesome/api/document_links.py.
const POS_DETAIL_DOCTYPES = [
	'Sales Invoice',
	'POS Invoice',
	'Purchase Invoice',
	'Payment Entry',
	'Expense Claim',
	'BSP Daily Deposit',
	'Requisition',
	'Material Transfer',
	'Production Requirement',
	'Production Plan',
	'BOM',
	'Molding Daily Production',
	'Molding Weekly Wastage',
	'Stock Entry',
];

const STATE_KEY = 'posReportState';
const STORAGE_PREFIX = 'posawesome:report-state:';

const slugOf = (doctype) => String(doctype).toLowerCase().replace(/ /g, '-');

export async function resolvePosDetailRoute(doctype, name) {
	const known = POS_DETAIL_DOCTYPES.find((dt) => slugOf(dt) === slugOf(doctype));
	if (!known) return null;
	try {
		const { message } = await frappe.call({
			method: 'posawesome.posawesome.api.document_links.get_pos_detail_route',
			args: { doctype: known, name },
			silent: true,
		});
		return message || null;
	} catch (error) {
		console.warn('Could not resolve POS detail page', error);
		return null;
	}
}

// Ties a snapshot to the current history entry, so it is restored only when
// the user comes back to that entry.
export function saveReportState(state) {
	try {
		const id = window.history.state?.[STATE_KEY] || String(Date.now());
		sessionStorage.setItem(STORAGE_PREFIX + id, JSON.stringify(state));
		window.history.replaceState({ ...(window.history.state || {}), [STATE_KEY]: id }, '');
	} catch (error) {
		console.warn('Could not save report state', error);
	}
}

export function loadReportState(reportName) {
	try {
		const id = window.history.state?.[STATE_KEY];
		if (!id) return null;
		const state = JSON.parse(sessionStorage.getItem(STORAGE_PREFIX + id) || 'null');
		return state?.reportName === reportName ? state : null;
	} catch (error) {
		return null;
	}
}

export function cameFromReport() {
	const back = window.history.state?.back;
	return typeof back === 'string' && back.startsWith('/reports/view/');
}
