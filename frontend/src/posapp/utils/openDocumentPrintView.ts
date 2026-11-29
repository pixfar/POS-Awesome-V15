import { silentPrint } from '../plugins/print';

declare const frappe: any;

const BSP_FORMAT_BY_DOCTYPE: Record<string, string> = {
	'Sales Invoice': 'BSP Sales Invoice Bangla',
	'Purchase Invoice': 'BSP Purchase Invoice Bangla',
	'Material Transfer': 'BSP Material Transfer',
	Requisition: 'BSP Requisition',
	'Delivery Note': 'BSP Delivery Note',
	'Payment Entry': 'BSP Payment Entry',
	'Production Plan': 'BSP Production Plan',
	BOM: 'BSP BOM',
	'Stock Entry': 'BSP Stock Entry',
	'Production Requirement': 'BSP Production Requirement',
	'Work Order': 'BSP Work Order',
	'Expense Claim': 'BSP Expense Claim',
	'Molding Daily Production': 'BSP Molding Daily Production',
	'Molding Weekly Wastage': 'BSP Molding Weekly Wastage',
};

/**
 * Print a document via the same HTML printview Frappe already renders
 * correctly (e.g. /printview?doctype=...&no_letterhead=1). A generated PDF
 * embedded in a hidden iframe was tried previously, but a fixed-size iframe
 * can't reliably display/print a PDF that may span multiple pages, so
 * content beyond the iframe's viewport silently never printed. The HTML
 * printview paginates natively under the browser's print engine, and the
 * print formats already set `@page { margin: 0 }` in their print CSS, which
 * suppresses the browser's date/title/URL/page-number chrome.
 *
 * BSP custom formats embed the letterhead themselves, so those print with
 * no_letterhead=1. Standard/other formats use the company BSP Letter Head.
 */
export async function openDocumentPrintView(
	doctype: string,
	name: string,
	printFormat?: string,
) {
	if (!doctype || !name) {
		return;
	}

	const formatName =
		printFormat ||
		BSP_FORMAT_BY_DOCTYPE[doctype] ||
		(await resolveDefaultPrintFormat(doctype)) ||
		'Standard';

	const usesEmbeddedHeader =
		formatName.startsWith('BSP ') || formatName === 'BSP Fundtransfer';

	const params = new URLSearchParams({
		doctype,
		name,
		trigger_print: '1',
		format: formatName,
	});

	if (usesEmbeddedHeader) {
		params.set('no_letterhead', '1');
		params.set('letterhead', 'No Letterhead');
	} else {
		params.set('no_letterhead', '0');
		params.set('letterhead', 'BSP Letter Head');
	}

	const baseUrl = frappe?.urllib?.get_base_url
		? frappe.urllib.get_base_url()
		: '';
	const url = `${baseUrl}/printview?${params.toString()}`;

	silentPrint(url, { triggerPrint: '1' });
}

async function resolveDefaultPrintFormat(
	doctype: string,
): Promise<string | null> {
	try {
		const result = await frappe.call({
			method: 'frappe.client.get_value',
			args: {
				doctype: 'Property Setter',
				filters: {
					doc_type: doctype,
					property: 'default_print_format',
				},
				fieldname: 'value',
			},
		});
		return result?.message?.value || null;
	} catch {
		return null;
	}
}
