import { computed } from 'vue';
import { useRouter } from 'vue-router';

const __ = window.__ || ((text) => text);

// Reports listing a "roles" array are only shown to users holding at least
// one of those roles (e.g. financial statements are System Manager only) --
// everyone else never sees the card, and a group left with no visible
// reports is hidden entirely rather than showing an empty section.
function userHasAnyRole(roles) {
	if (!roles || !roles.length) return true;
	const userRoles = frappe?.boot?.user?.roles || [];
	return roles.some((role) => userRoles.includes(role));
}

// Employee attendance/leave/salary data -- admins and HR only.
const HR_REPORT_ROLES = ['System Manager', 'BSP Admin', 'HR Manager', 'HR User'];

export function reportGroupSlug(title) {
	return String(title || '')
		.toLowerCase()
		.replace(/&/g, 'and')
		.replace(/[^a-z0-9]+/g, '-')
		.replace(/^-+|-+$/g, '');
}

const reportGroups = [
	{
		title: 'Financial Statements & Cash Management',
		icon: 'mdi-chart-tree',
		reports: [
			{
				title: 'Profit and Loss Statement',
				name: 'Profit and Loss Statement',
				icon: 'mdi-chart-areaspline',
				// Income/Expense breakdown -- restricted since it exposes
				// company-wide financial results. Rendered in-app (tree view)
				// instead of redirecting to the ERPNext desk report.
				roles: ['BSP Admin', 'System Manager'],
				route: '/reports/profit-and-loss',
			},
			{
				title: 'Daily Cash Summary Report',
				name: 'Daily Cash Summary Report',
				icon: 'mdi-file-pdf-box',
				// No role restriction -- the backend scopes it to the user's own
				// permitted warehouse(s), same as the Deposit/Expense lists.
				route: '/reports/daily-cash-summary',
			},
			{
				title: 'Expense Report',
				name: 'Expense Report',
				icon: 'mdi-receipt-text-minus-outline',
				// No role restriction -- the report itself limits non-admins to
				// their own warehouse(s).
			},
			{
				title: 'Warehouse Wise Daily Cash Summary Report',
				name: 'Warehouse Wise Daily Cash Summary Report',
				icon: 'mdi-table-large',
			},
			{
				title: 'Cash Flow Summary Report',
				name: 'Cash Flow Summary Report',
				icon: 'mdi-cash-multiple',
			},
			{
				title: 'Monthly Financial Summary Report',
				name: 'Monthly Financial Summary Report',
				icon: 'mdi-calendar-month-outline',
			},
			{
				title: 'Warehouse Wised Fund Receive Report',
				name: 'Warehouse Wise Owner Fund Transfer Report',
				icon: 'mdi-bank-transfer',
				// Exposes cash movement between the company's central account and
				// every showroom -- BSP Admin/System Manager only.
				roles: ['BSP Admin', 'System Manager'],
			},
			{
				title: 'Warehouse Wise Owner Fund Transfer Summary Report',
				name: 'Warehouse Wise Owner Fund Transfer Summary Report',
				icon: 'mdi-table-large',
				roles: ['BSP Admin', 'System Manager'],
			},
		],
	},
	{
		title: 'Sales',
		icon: 'mdi-point-of-sale',
		reports: [
			{
				title: 'Sales Register',
				name: 'Sales Register',
				icon: 'mdi-file-document-outline',
			},
			{
				title: 'Sales Return Register',
				name: 'Sales Return Register',
				icon: 'mdi-file-undo-outline',
			},
			{
				title: 'Item-Wise Sales Register',
				name: 'Item-wise Sales Register',
				icon: 'mdi-package-variant',
			},
			{
				title: 'Item Wise Sales Summary Report',
				name: 'Item Wise Sales Summary Report',
				icon: 'mdi-chart-bar',
			},
			{
				title: 'Item Wise Monthly Sales Report',
				name: 'Item Wise Monthly Sales Report',
				icon: 'mdi-calendar-month-outline',
			},
			{
				title: 'Warehouse Wise Top Selling Items Report',
				name: 'Warehouse Wise Top Selling Items Report',
				icon: 'mdi-finance',
			},
			{
				title: 'Top Selling Report by Warehouse',
				name: 'Top Selling Report by Warehouse',
				icon: 'mdi-storefront-outline',
			},
			{
				title: 'Warehouse Wise Total Sales Value Report',
				name: 'Warehouse Wise Total Sales Value Report',
				icon: 'mdi-chart-bar-stacked',
			},
			{
				title: 'Top Customer Report',
				name: 'Top Customer Report',
				icon: 'mdi-account-star-outline',
			},
			{
				title: 'Customer Product Return Summary Report',
				name: 'Customer Product Return Summary Report',
				icon: 'mdi-keyboard-return',
			},
			{
				title: 'N Poly RFL Product Purchase and Sale History',
				name: 'N Poly RFL Product Purchase and Sale History',
				icon: 'mdi-pipe',
			},
			{
				title: 'N Poly RFL Product Purchase and Sale Summary',
				name: 'N Poly RFL Product Purchase and Sale Summary',
				icon: 'mdi-pipe-disconnected',
			},
		],
	},
	{
		title: 'Purchase',
		icon: 'mdi-cart-outline',
		reports: [
			{
				title: 'Purchase Register',
				name: 'Purchase Register',
				icon: 'mdi-file-document-outline',
			},
			{
				title: 'Item-Wise Purchase Register',
				name: 'Item-wise Purchase Register',
				icon: 'mdi-package-variant-closed',
			},
			{
				title: 'DO Sales & Purchase Tracking Report',
				name: 'DO Sales Purchase Report',
				icon: 'mdi-truck-check-outline',
			},
			{
				title: 'Item Wise Purchase Summary Report',
				name: 'Item Wise Purchase Summary Report',
				icon: 'mdi-chart-bar',
			},
			{
				title: 'Top Supplier Report',
				name: 'Top Supplier Report',
				icon: 'mdi-truck-check-outline',
			},
			{
				title: 'Supplier Product Return Summary Report',
				name: 'Supplier Product Return Summary Report',
				icon: 'mdi-keyboard-return',
			},
		],
	},
	{
		title: 'Stock',
		icon: 'mdi-warehouse',
		reports: [
			{
				title: 'Warehouse Wise Item Stock Balance',
				name: 'Warehouse Wise Item Stock Balance',
				icon: 'mdi-table-large',
			},
			{
				title: 'Stock Balance',
				name: 'Stock Balance',
				icon: 'mdi-scale-balance',
			},
			{
				title: 'Stock Ledger',
				name: 'Stock Ledger',
				icon: 'mdi-book-open-outline',
			},
			{
				title: 'Stock Ageing Summary',
				name: 'Stock Ageing Summary',
				icon: 'mdi-timer-sand',
			},
			{
				title: 'Low Stock Alert Report',
				name: 'Low Stock Alert Report',
				icon: 'mdi-alert-outline',
			},
			{
				title: 'Production Requirement Report',
				name: 'Production Requirement Report',
				icon: 'mdi-clipboard-list-outline',
			},
			{
				title: 'Production Requirement Report for KS',
				name: 'Production Requirement Report for KS',
				icon: 'mdi-clipboard-list-outline',
			},
			{
				title: 'B S P Stock & Casting Priority Report',
				name: 'B S P Stock and Casting Priority Report',
				icon: 'mdi-format-list-numbered',
			},
			{
				title: 'Showroom Wise Low Stock Summary Report',
				name: 'Low Stock and Stock Summary Report',
				icon: 'mdi-clipboard-list-outline',
			},
			{
				title: 'Item Wise Transfer Received Summary Report',
				name: 'Item Wise Transfer Received Summary Report',
				icon: 'mdi-bank-transfer',
			},
			{
				title: 'Item Wise Material Receipt Summary Report',
				name: 'Item Wise Material Receipt Summary Report',
				icon: 'mdi-package-variant',
			},
			{
				title: 'Item Wise Material Issue Summary Report',
				name: 'Item Wise Material Issue Summary Report',
				icon: 'mdi-package-variant-closed',
			},
			{
				title: 'Products Movement Report',
				name: 'Products Movement Report',
				icon: 'mdi-swap-vertical',
			},
			{
				title: 'Warehouse Wise Requisition Summary Report',
				name: 'Warehouse Wise Requisition Summary Report',
				icon: 'mdi-clipboard-list-outline',
			},
			{
				title: 'Warehouse Wise Transfer Summary Report',
				name: 'Warehouse Wise Transfer Summary Report',
				icon: 'mdi-swap-horizontal',
			},
		],
	},
	{
		title: 'Production',
		icon: 'mdi-factory',
		reports: [
			{
				title: 'Production Plan Report',
				name: 'Production Plan Report',
				icon: 'mdi-clipboard-text-clock-outline',
			},
			{
				title: 'Production Report',
				name: 'Production Report',
				icon: 'mdi-chart-bar',
			},
			{
				title: 'Production Progress Report',
				name: 'Production Progress Report',
				icon: 'mdi-progress-check',
			},
			{
				title: 'Molding Production Report',
				name: 'Molding Production Report',
				icon: 'mdi-factory',
			},
		],
	},
	{
		title: 'Accounts',
		icon: 'mdi-finance',
		reports: [
			{
				title: 'Warehouse Wise Management Summary Report',
				name: 'Warehouse Wise Management Summary Report',
				icon: 'mdi-briefcase-outline',
				roles: ['BSP Admin', 'System Manager', 'BSP Viewer'],
			},
			{
				title: 'Customer Ledger Summary',
				name: 'Customer Ledger Summary',
				icon: 'mdi-account-cash-outline',
			},
			{
				title: 'Customer Accounts Statement',
				name: 'Customer Accounts Statement',
				icon: 'mdi-account-details-outline',
			},
			{
				title: 'Supplier Accounts Statement',
				name: 'Supplier Accounts Statement',
				icon: 'mdi-truck-delivery-outline',
			},
			{
				title: 'Customer Due Collection Report',
				name: 'Accounts Receivable Summary',
				icon: 'mdi-cash-plus',
			},
			{
				title: 'Supplier Due Payment Report',
				name: 'Accounts Payable Summary',
				icon: 'mdi-cash-minus',
			},
		],
	},
	{
		title: 'HR & Payroll',
		icon: 'mdi-account-tie-outline',
		reports: [
			{
				title: 'Monthly Attendance Sheet',
				name: 'Monthly Attendance Sheet',
				icon: 'mdi-calendar-month-outline',
				roles: HR_REPORT_ROLES,
			},
			{
				title: 'Employee Leave Balance',
				name: 'Employee Leave Balance',
				icon: 'mdi-calendar-account-outline',
				roles: HR_REPORT_ROLES,
			},
			{
				title: 'Employee Leave Balance Summary',
				name: 'Employee Leave Balance Summary',
				icon: 'mdi-calendar-text-outline',
				roles: HR_REPORT_ROLES,
			},
			{
				title: 'Employee Advance Summary',
				name: 'Employee Advance Summary',
				icon: 'mdi-cash-fast',
				roles: HR_REPORT_ROLES,
			},
			{
				title: 'Salary Register',
				name: 'Salary Register',
				icon: 'mdi-cash-register',
				roles: HR_REPORT_ROLES,
			},
		],
	},
	{
		title: 'Product',
		icon: 'mdi-cube-outline',
		reports: [
			{
				title: 'Product Weight Report Summary',
				name: 'Product Weight Report Summary',
				icon: 'mdi-weight-kilogram',
			},
			{
				title: 'Item Wise Weight Summary Report',
				name: 'Item Wise Weight Summary Report',
				icon: 'mdi-weight',
			},
		],
	},
];

/** In-app path for a catalog report (custom route or generic viewer). */
export function reportNavPath(report) {
	if (report?.route) {
		return report.route.startsWith('/') ? report.route : `/${report.route}`;
	}
	return `/reports/view/${encodeURIComponent(report.name)}`;
}

/** Left-nav submenu: Reports → group → individual reports (role-filtered). */
export function getReportMenuGroups() {
	return reportGroups
		.map((group) => ({
			title: group.title,
			icon: group.icon,
			slug: reportGroupSlug(group.title),
			reports: group.reports.filter((report) => userHasAnyRole(report.roles)),
		}))
		.filter((group) => group.reports.length > 0)
		.map((group) => ({
			...group,
			children: group.reports.map((report) => ({
				text: report.title,
				icon: report.icon,
				to: reportNavPath(report),
			})),
		}));
}

// Shared by ErpNextReports.vue (the standalone /reports page) and
// DashboardOverview.vue (which shows the same grid by default) so the report
// list and its role-gating logic live in exactly one place.
export function useErpReports(groupSlug = null) {
	const router = useRouter();

	const visibleReportGroups = computed(() => {
		const groups = getReportMenuGroups();
		if (!groupSlug) return groups;
		const slug = typeof groupSlug === 'string' ? groupSlug : groupSlug.value;
		if (!slug) return groups;
		return groups.filter((group) => group.slug === slug);
	});

	function reportHref(report) {
		const path = reportNavPath(report);
		return `/app/posapp${path.startsWith('/') ? path : `/${path}`}`;
	}

	function openReport(report) {
		router.push(reportNavPath(report));
	}

	/** Plain left-click stays in-app; Ctrl/Cmd/Shift/middle-click use the
	 *  real <a href> so the browser can open a new tab. */
	function onReportClick(event, report) {
		if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) {
			return;
		}
		event.preventDefault();
		openReport(report);
	}

	return { __, visibleReportGroups, openReport, reportHref, onReportClick };
}
