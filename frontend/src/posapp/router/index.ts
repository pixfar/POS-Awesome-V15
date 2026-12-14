import { createRouter, createWebHistory } from "vue-router";
import { getPosAppBasePath } from "../../loader-utils";
import {
	startRouteLoading,
	stopRouteLoading,
} from "../composables/core/useLoading";
import {
	isDynamicImportFailure,
	recoverFromChunkLoadError,
} from "../utils/chunkLoadRecovery";
import { resolvePosAppRouteFullPath } from "../../loader-utils";
import OfflineRouteUnavailable from "../components/system/OfflineRouteUnavailable.vue";
import { ensureRegisterData } from "../utils/registerBootstrap";

const REGISTER_WAIT_MS = 8000;

const OFFLINE_ROUTE_UNAVAILABLE_NAME = "offline-route-unavailable";

const routes = [
	{ path: "/", redirect: "/overview" },
	{
		path: "/sales-invoices",
		redirect: "/sales-invoices/new",
	},
	{
		path: "/sales-invoices/new",
		component: () => import("../components/pos/shell/Pos.vue"),
		meta: { title: "Sales Invoice", layout: "default", loadingMessage: "Loading POS..." },
	},
	{
		path: "/sales-invoices/list",
		component: () =>
			import("../components/pos/sales_invoice/SalesInvoiceList.vue"),
		meta: {
			title: "Sales Invoices",
			layout: "default",
			loadingMessage: "Loading sales invoices...",
		},
	},
	{
		path: "/sales-invoices/:name",
		component: () =>
			import("../components/pos/sales_invoice/SalesInvoiceDetail.vue"),
		meta: {
			title: "Sales Invoice",
			layout: "default",
			loadingMessage: "Loading sales invoice...",
		},
	},
	{ path: "/pos", redirect: "/sales-invoices/new" },
	{
		path: "/requisitions",
		redirect: "/requisitions/list",
	},
	{
		path: "/requisitions/list",
		component: () =>
			import("../components/pos/requisition/RequisitionList.vue"),
		meta: {
			title: "Requisitions",
			layout: "default",
			loadingMessage: "Loading requisitions...",
		},
	},
	{
		path: "/requisitions/new",
		component: () =>
			import("../components/pos/requisition/RequisitionNew.vue"),
		meta: {
			title: "New Requisition",
			layout: "default",
			loadingMessage: "Loading new requisition...",
		},
	},
	{
		path: "/requisitions/:name/edit",
		component: () =>
			import("../components/pos/requisition/RequisitionNew.vue"),
		meta: {
			title: "Edit Requisition",
			layout: "default",
			loadingMessage: "Loading requisition...",
		},
	},
	{
		path: "/requisitions/:name",
		component: () =>
			import("../components/pos/requisition/RequisitionDetail.vue"),
		meta: {
			title: "Requisition",
			layout: "default",
			loadingMessage: "Loading requisition...",
		},
	},
	{
		path: "/expenses",
		redirect: "/expenses/list",
	},
	{
		path: "/expenses/list",
		component: () => import("../components/pos/expense/ExpenseList.vue"),
		meta: {
			title: "Expenses",
			layout: "default",
			loadingMessage: "Loading expenses...",
		},
	},
	{
		path: "/expenses/new",
		component: () => import("../components/pos/expense/ExpenseNew.vue"),
		meta: {
			title: "New Expense",
			layout: "default",
			loadingMessage: "Loading new expense...",
		},
	},
	{
		path: "/expenses/:name",
		component: () => import("../components/pos/expense/ExpenseDetail.vue"),
		meta: {
			title: "Expense",
			layout: "default",
			loadingMessage: "Loading expense...",
		},
	},
	{
		path: "/deposits",
		redirect: "/deposits/list",
	},
	{
		path: "/deposits/list",
		component: () => import("../components/pos/deposit/DepositList.vue"),
		meta: {
			title: "Daily Deposits",
			layout: "default",
			loadingMessage: "Loading deposits...",
		},
	},
	{
		path: "/deposits/new",
		component: () => import("../components/pos/deposit/DepositNew.vue"),
		meta: {
			title: "New Deposit",
			layout: "default",
			loadingMessage: "Loading new deposit...",
		},
	},
	{
		path: "/deposits/:name",
		component: () => import("../components/pos/deposit/DepositDetail.vue"),
		meta: {
			title: "Deposit",
			layout: "default",
			loadingMessage: "Loading deposit...",
		},
	},
	{
		path: "/fund-transfer",
		redirect: "/fund-transfer/list",
	},
	{
		path: "/fund-transfer/list",
		component: () => import("../components/pos/fund_transfer/FundTransferList.vue"),
		meta: {
			title: "Fund Transfers",
			layout: "default",
			loadingMessage: "Loading fund transfers...",
		},
	},
	{
		path: "/fund-transfer/new",
		component: () => import("../components/pos/fund_transfer/FundTransferNew.vue"),
		meta: {
			title: "New Fund Transfer",
			layout: "default",
			loadingMessage: "Loading new fund transfer...",
		},
	},
	{
		path: "/fund-transfer/:name",
		component: () => import("../components/pos/fund_transfer/FundTransferDetail.vue"),
		meta: {
			title: "Fund Transfer",
			layout: "default",
			loadingMessage: "Loading fund transfer...",
		},
	},
	{
		path: "/material-transfers",
		redirect: "/material-transfers/list",
	},
	{
		path: "/material-transfers/list",
		component: () =>
			import("../components/pos/material_transfer/MaterialTransferList.vue"),
		meta: {
			title: "Material Transfers",
			layout: "default",
			loadingMessage: "Loading material transfers...",
		},
	},
	{
		path: "/material-transfers/new",
		component: () =>
			import("../components/pos/material_transfer/MaterialTransferNew.vue"),
		meta: {
			title: "New Material Transfer",
			layout: "default",
			loadingMessage: "Loading new material transfer...",
		},
	},
	{
		path: "/material-transfers/:name",
		component: () =>
			import("../components/pos/material_transfer/MaterialTransferDetail.vue"),
		meta: {
			title: "Material Transfer",
			layout: "default",
			loadingMessage: "Loading material transfer...",
		},
	},
	{
		path: "/molding-production",
		redirect: "/molding-production/list",
	},
	{
		path: "/molding-production/list",
		component: () => import("../components/pos/molding/MoldingProductionList.vue"),
		meta: {
			title: "Molding Daily Production",
			layout: "default",
			loadingMessage: "Loading molding daily production...",
		},
	},
	{
		path: "/molding-production/new",
		component: () => import("../components/pos/molding/MoldingProductionNew.vue"),
		meta: {
			title: "Molding Daily Production",
			layout: "default",
			loadingMessage: "Loading molding daily production...",
		},
	},
	{
		path: "/molding-production/:name",
		component: () => import("../components/pos/molding/MoldingProductionDetail.vue"),
		meta: {
			title: "Molding Daily Production",
			layout: "default",
			loadingMessage: "Loading molding daily production...",
		},
	},
	{
		path: "/molding-wastage",
		redirect: "/molding-wastage/list",
	},
	{
		path: "/molding-wastage/list",
		component: () => import("../components/pos/molding/MoldingWastageList.vue"),
		meta: {
			title: "Molding Weekly Wastage",
			layout: "default",
			loadingMessage: "Loading molding weekly wastage...",
		},
	},
	{
		path: "/molding-wastage/new",
		component: () => import("../components/pos/molding/MoldingWastageNew.vue"),
		meta: {
			title: "Molding Weekly Wastage",
			layout: "default",
			loadingMessage: "Loading molding weekly wastage...",
		},
	},
	{
		path: "/molding-wastage/:name",
		component: () => import("../components/pos/molding/MoldingWastageDetail.vue"),
		meta: {
			title: "Molding Weekly Wastage",
			layout: "default",
			loadingMessage: "Loading molding weekly wastage...",
		},
	},
	{
		path: "/material-issues",
		redirect: "/material-issues/list",
	},
	{
		path: "/material-issues/list",
		component: () => import("../components/pos/stock_entry/StockEntryList.vue"),
		meta: {
			title: "Material Issues",
			layout: "default",
			loadingMessage: "Loading material issue...",
		},
		props: { purpose: "Material Issue" },
	},
	{
		path: "/material-issues/new",
		component: () => import("../components/pos/stock_entry/StockEntryNew.vue"),
		meta: {
			title: "New Material Issue",
			layout: "default",
			loadingMessage: "Loading material issue...",
		},
		props: { purpose: "Material Issue" },
	},
	{
		path: "/material-issues/:name",
		component: () => import("../components/pos/stock_entry/StockEntryDetail.vue"),
		meta: {
			title: "Material Issue",
			layout: "default",
			loadingMessage: "Loading material issue...",
		},
		props: { purpose: "Material Issue" },
	},
	{
		path: "/material-receipts",
		redirect: "/material-receipts/list",
	},
	{
		path: "/material-receipts/list",
		component: () => import("../components/pos/stock_entry/StockEntryList.vue"),
		meta: {
			title: "Material Receipts",
			layout: "default",
			loadingMessage: "Loading material receipt...",
		},
		props: { purpose: "Material Receipt" },
	},
	{
		path: "/material-receipts/new",
		component: () => import("../components/pos/stock_entry/StockEntryNew.vue"),
		meta: {
			title: "New Material Receipt",
			layout: "default",
			loadingMessage: "Loading material receipt...",
		},
		props: { purpose: "Material Receipt" },
	},
	{
		path: "/material-receipts/:name",
		component: () => import("../components/pos/stock_entry/StockEntryDetail.vue"),
		meta: {
			title: "Material Receipt",
			layout: "default",
			loadingMessage: "Loading material receipt...",
		},
		props: { purpose: "Material Receipt" },
	},
	{
		path: "/production-requirements",
		redirect: "/production-requirements/list",
	},
	{
		path: "/production-requirements/list",
		component: () =>
			import("../components/pos/production_requirement/ProductionRequirementList.vue"),
		meta: {
			title: "Production Requirements",
			layout: "default",
			loadingMessage: "Loading production requirements...",
		},
	},
	{
		path: "/production-requirements/new",
		component: () =>
			import("../components/pos/production_requirement/ProductionRequirementNew.vue"),
		meta: {
			title: "New Production Requirement",
			layout: "default",
			loadingMessage: "Loading new production requirement...",
		},
	},
	{
		path: "/production-requirements/:name/edit",
		component: () =>
			import("../components/pos/production_requirement/ProductionRequirementNew.vue"),
		meta: {
			title: "Edit Production Requirement",
			layout: "default",
			loadingMessage: "Loading production requirement...",
		},
	},
	{
		path: "/production-requirements/:name",
		component: () =>
			import("../components/pos/production_requirement/ProductionRequirementDetail.vue"),
		meta: {
			title: "Production Requirement",
			layout: "default",
			loadingMessage: "Loading production requirement...",
		},
	},
	{
		path: "/production-plans",
		redirect: "/production-plans/new",
	},
	{
		path: "/production-plans/new",
		component: () =>
			import("../components/pos/production_plan/ProductionPlanNew.vue"),
		meta: {
			title: "New Production Plan",
			layout: "default",
			loadingMessage: "Loading new production plan...",
		},
	},
	{
		path: "/production-plans/list",
		component: () =>
			import("../components/pos/production_plan/ProductionPlanList.vue"),
		meta: {
			title: "Production Plans",
			layout: "default",
			loadingMessage: "Loading production plans...",
		},
	},
	{
		path: "/production-plans/:name",
		component: () =>
			import("../components/pos/production_plan/ProductionPlanDetail.vue"),
		meta: {
			title: "Production Plan",
			layout: "default",
			loadingMessage: "Loading production plan...",
		},
	},
	{
		path: "/boms",
		redirect: "/boms/new",
	},
	{
		path: "/boms/new",
		component: () => import("../components/pos/bom/BomNew.vue"),
		meta: {
			title: "New BOM",
			layout: "default",
			loadingMessage: "Loading new BOM...",
		},
	},
	{
		path: "/boms/list",
		component: () => import("../components/pos/bom/BomList.vue"),
		meta: {
			title: "Bill of Materials",
			layout: "default",
			loadingMessage: "Loading BOMs...",
		},
	},
	{
		path: "/boms/:name",
		component: () => import("../components/pos/bom/BomDetail.vue"),
		meta: {
			title: "BOM",
			layout: "default",
			loadingMessage: "Loading BOM...",
		},
	},
	{
		path: "/purchase-invoices",
		redirect: "/purchase-invoices/new",
	},
	{
		path: "/purchase-invoices/new",
		component: () =>
			import("../components/pos/purchase/PurchaseOrders.vue"),
		meta: {
			title: "Purchase Invoice",
			layout: "default",
			loadingMessage: "Loading purchase invoice...",
		},
	},
	{
		path: "/purchase-invoices/list",
		component: () =>
			import("../components/pos/purchase/PurchaseInvoiceList.vue"),
		meta: {
			title: "Purchase Invoices",
			layout: "default",
			loadingMessage: "Loading purchase invoices...",
		},
	},
	{
		path: "/purchase-invoices/:name",
		component: () =>
			import("../components/pos/purchase/PurchaseInvoiceDetail.vue"),
		meta: {
			title: "Purchase Invoice",
			layout: "default",
			loadingMessage: "Loading purchase invoice...",
		},
	},
	{ path: "/orders", redirect: "/purchase-invoices/new" },
	{
		path: "/payments",
		redirect: "/payments/customer",
	},
	{
		path: "/payments/customer",
		component: () => import("../components/pos/payment/PaymentView.vue"),
		meta: { title: "Customer Payment", layout: "default", loadingMessage: "Loading customer payment..." },
		props: { partyType: "Customer" },
	},
	{
		path: "/payments/supplier",
		component: () => import("../components/pos/payment/PaymentView.vue"),
		meta: { title: "Supplier Payment", layout: "default", loadingMessage: "Loading supplier payment..." },
		props: { partyType: "Supplier" },
	},
	{
		path: "/payments/list",
		component: () => import("../components/pos/payment/PaymentList.vue"),
		meta: { title: "Payments", layout: "default", loadingMessage: "Loading payments..." },
	},
	{
		path: "/payments/:name",
		component: () => import("../components/pos/payment/PaymentDetail.vue"),
		meta: { title: "Payment", layout: "default", loadingMessage: "Loading payment..." },
	},
	{
		path: "/gift-cards",
		component: () => import("../components/pos/wallet/GiftCardsView.vue"),
		meta: {
			title: "Gift Cards",
			layout: "default",
			loadingMessage: "Loading gift cards...",
		},
	},
	{
		path: "/dashboard",
		component: () => import("@/posapp/components/reports/Reports.vue"),
		meta: {
			title: "Awesome Dashboard",
			layout: "default",
			loadingMessage: "Loading dashboard...",
		},
	},
	{
		path: "/overview",
		component: () => import("@/posapp/components/reports/DashboardOverview.vue"),
		meta: {
			title: "Dashboard",
			layout: "default",
			loadingMessage: "Loading dashboard...",
		},
	},
	{
		path: "/my-workspace",
		component: () => import("@/posapp/components/reports/MyWorkspace.vue"),
		meta: {
			title: "My Workspace",
			layout: "default",
			loadingMessage: "Loading workspace...",
		},
	},
	{
		path: "/reports",
		component: () => import("@/posapp/components/reports/ErpNextReports.vue"),
		meta: {
			title: "Reports",
			layout: "default",
			loadingMessage: "Loading reports...",
		},
	},
	{
		path: "/reports/profit-and-loss",
		component: () => import("@/posapp/components/reports/ProfitAndLossView.vue"),
		meta: {
			title: "Profit and Loss Statement",
			layout: "default",
			loadingMessage: "Loading profit and loss statement...",
		},
	},
	{
		path: "/reports/daily-cash-summary",
		component: () =>
			import("../components/pos/reports/DailyCashSummaryReport.vue"),
		meta: {
			title: "Daily Cash Summary Report",
			layout: "default",
			loadingMessage: "Loading daily cash summary report...",
		},
	},
	{
		path: "/reports/view/:reportName",
		component: () =>
			import("@/posapp/components/reports/ScriptReportView.vue"),
		meta: {
			title: "Report",
			layout: "default",
			loadingMessage: "Loading report...",
		},
	},
	{
		path: "/reports/group/:groupSlug",
		component: () => import("@/posapp/components/reports/ErpNextReports.vue"),
		meta: {
			title: "Reports",
			layout: "default",
			loadingMessage: "Loading reports...",
		},
	},
	{
		path: "/barcode",
		component: () => import("../components/pos/shell/BarcodePrinting.vue"),
		meta: {
			title: "Barcode Printing",
			layout: "default",
			loadingMessage: "Loading barcode printing...",
		},
	},
	{
		path: "/cash-movement",
		component: () => import("../components/pos/cash/CashMovementView.vue"),
		meta: {
			title: "Cash Movement",
			layout: "default",
			loadingMessage: "Loading cash movement...",
		},
	},
	{
		path: "/closing",
		component: () => import("../components/pos/shell/ClosingDialog.vue"),
		meta: {
			title: "Close Shift",
			layout: "default",
			loadingMessage: "Loading close shift...",
		},
	},
	{
		path: "/customer-display",
		component: () =>
			import("../components/customer_display/CustomerDisplay.vue"),
		meta: {
			title: "Customer Display",
			layout: "display",
			loadingMessage: "Loading customer display...",
		},
	},
	{
		path: "/offline-route-unavailable",
		name: OFFLINE_ROUTE_UNAVAILABLE_NAME,
		component: OfflineRouteUnavailable,
		meta: {
			title: "Route Unavailable",
			layout: "default",
			loadingMessage: "Loading route fallback...",
		},
	},
	{
		path: "/:pathMatch(.*)*",
		redirect: "/overview",
	},
];

export function resolveRouteLoadFailureAction({
	error,
	isOnline,
	pendingRouteFullPath,
}: {
	error: unknown;
	isOnline: boolean;
	pendingRouteFullPath?: string | null;
}):
	| { type: "unhandled" }
	| { type: "chunk-recovery" }
	| { type: "offline-fallback"; target: string } {
	if (!isDynamicImportFailure(error)) {
		return { type: "unhandled" };
	}

	if (!isOnline && pendingRouteFullPath) {
		return {
			type: "offline-fallback",
			target: pendingRouteFullPath,
		};
	}

	return { type: "chunk-recovery" };
}

export function resolveRouteLoadingMessage(
	route: { meta?: Record<string, unknown> } | null | undefined,
) {
	const explicitMessage = route?.meta?.loadingMessage;
	if (typeof explicitMessage === "string" && explicitMessage.trim()) {
		return explicitMessage;
	}

	const title = route?.meta?.title;
	if (typeof title === "string" && title.trim()) {
		return `Loading ${title}...`;
	}

	return "Loading view...";
}

const createPosAppRouter = () => {
	// Match /desk/posapp on Frappe v16 (and /app/posapp on v15) so the
	// catch-all redirect cannot bounce to /app and loop with /app->/desk.
	const history = createWebHistory(getPosAppBasePath());
	const router = createRouter({
		history,
		routes,
	});
	let pendingRouteFullPath: string | null = null;

	router.beforeEach(async (to, _from, next) => {
		pendingRouteFullPath = to.fullPath || "/";
		startRouteLoading({
			message: resolveRouteLoadingMessage(to),
		});
		// First navigation only (memoized): wait for the POS Profile so every
		// page mounts with it -- see utils/registerBootstrap. Capped so a slow
		// or failing server never blocks the page; the layout keeps waiting on
		// the same promise and pages react to uiStore when it lands.
		await Promise.race([
			ensureRegisterData(),
			new Promise((resolve) => setTimeout(resolve, REGISTER_WAIT_MS)),
		]);
		next();
	});

	router.afterEach(() => {
		pendingRouteFullPath = null;
		stopRouteLoading();
		window.scrollTo(0, 0);
	});

	router.onError((error) => {
		stopRouteLoading();
		const currentWindowRoute =
			typeof window !== "undefined"
				? resolvePosAppRouteFullPath(window.location)
				: null;
		const failureAction = resolveRouteLoadFailureAction({
			error,
			isOnline:
				typeof navigator === "undefined" ? true : navigator.onLine,
			pendingRouteFullPath: pendingRouteFullPath || currentWindowRoute,
		});

		if (failureAction.type === "offline-fallback") {
			const target = failureAction.target;
			console.warn(
				"Route load failed offline; showing unavailable fallback",
				{
					target,
					error,
				},
			);
			void router.replace({
				name: OFFLINE_ROUTE_UNAVAILABLE_NAME,
				query: {
					target,
				},
			});
			return;
		}

		if (failureAction.type === "chunk-recovery") {
			void recoverFromChunkLoadError(error, "router");
		}
	});

	return { router, history };
};

export { createPosAppRouter };
export default createPosAppRouter;
