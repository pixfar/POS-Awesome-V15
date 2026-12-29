<template>
	<nav :class="['pos-themed-card', rtlClasses]">
		<!-- Use the modular NavbarAppBar component -->
		<NavbarAppBar
			:pos-profile="posProfile"
			:company="company"
			:company-img="companyImg"
			:cashier-name="currentCashierDisplay"
			:pending-invoices="pendingInvoices"
			:loading-progress="loadingProgress"
			:loading-active="loadingActive"
			:loading-indeterminate="loadingIndeterminate"
			:loading-message="loadingMessage"
			@nav-click="handleNavClick"
			@go-desk="goDesk"
		>
			<!-- Network/server status indicator (the "Online"/"Limited"/"Offline"
			     pill) is deliberately hidden by request -- NavbarAppBar's
			     `.gadget-wrapper:empty { display: none; }` collapses this slot
			     cleanly with no gap when nothing is provided for it, so this
			     is simply left unrendered rather than removing the underlying
			     StatusIndicator component/state. -->

			<!-- Slot for cache usage meter -->
			<template #cache-usage-meter>
				<CacheUsageMeter
					:cache-usage="cacheUsage"
					:cache-usage-loading="cacheUsageLoading"
					:cache-usage-details="cacheUsageDetails"
					@refresh="refreshCacheUsage"
				/>
			</template>

			<!-- Slot for CPU gadget -->
			<template #cpu-gadget>
				<ServerUsageGadget />
			</template>

			<!-- Slot for Database Usage Gadget -->
			<template #db-usage-gadget>
				<DatabaseUsageGadget />
			</template>

			<template #notification-bell>
				<NotificationBell
					:notifications="mergedNotifications"
					:unread-count="mergedUnreadCount"
					@mark-read="handleNotificationsRead"
					@clear="handleNotificationsClear"
					@open-item="handleNotificationOpen"
				/>
			</template>

		</NavbarAppBar>

		<!-- Use the modular NavbarDrawer component -->
		<NavbarDrawer
			v-model:drawer="drawer"
			v-model:item="item"
			:company="company"
			:company-img="companyImg"
			:items="items"
			:footer-action="drawerFooterAction"
			@open-settings="openSettingsPanel"
			@change-page="changePage"
			@logout="logOut"
		/>
		<NavbarSettingsPanel
			v-model="settingsPanelOpen"
			:sections="settingsSections"
			:pos-profile="posProfile"
			:current-cashier="currentCashier"
			:current-cashier-display="currentCashierDisplay"
			@select-action="handleSettingsPanelAction"
		/>

		<!-- Use the modular AboutDialog component -->
		<AboutDialog v-model="showAboutDialog" />
		<EmployeeSwitchDialog />

		<!-- Keep existing dialogs -->
		<v-dialog v-model="isFrozen" persistent max-width="290">
			<v-card class="pos-themed-card">
				<v-card-title class="text-h5 pos-text-primary">{{ freezeTitle }}</v-card-title>
				<v-card-text class="pos-text-secondary">{{ freezeMessage }}</v-card-text>
			</v-card>
		</v-dialog>

		<!-- Snackbar for notifications -->
		<v-snackbar
			v-model="visible"
			:timeout="timeout"
			:color="color"
			:location="isRtl ? 'top left' : 'top right'"
			@update:modelValue="(val) => !val && toastStore.onSnackbarClosed()"
		>
			<div class="d-flex align-center ga-3">
				<v-progress-circular v-if="toastLoading" indeterminate size="18" width="2" color="white" />
				<span>{{ text }}</span>
			</div>
			<template v-slot:actions>
				<v-btn class="pos-themed-button" variant="text" @click="visible = false">
					{{ __("Close") }}
				</v-btn>
			</template>
		</v-snackbar>
	</nav>
</template>

<script>
import { defineAsyncComponent } from "vue";
import NavbarAppBar from "./navbar/NavbarAppBar.vue";
import NavbarDrawer from "./navbar/NavbarDrawer.vue";
import NavbarSettingsPanel from "./navbar/NavbarSettingsPanel.vue";
import NotificationBell from "./navbar/NotificationBell.vue";
import CacheUsageMeter from "./navbar/CacheUsageMeter.vue";
import AboutDialog from "./navbar/AboutDialog.vue";
import EmployeeSwitchDialog from "./pos/employee/EmployeeSwitchDialog.vue";
import posLogo from "./pos/pos.png";
import { forceClearAllCache } from "../../offline/index";
import { clearAllCaches } from "../../utils/clearAllCaches";
import { isOffline } from "../../offline/index";
import { useRtl } from "../composables/core/useRtl";
import { isPosWarehouseSwitcher, isFundTransferManager } from "../utils/posWarehouseAccess";
import { getReportMenuGroups } from "./reports/useErpReports";

const ServerUsageGadget = defineAsyncComponent(() => import("./navbar/ServerUsageGadget.vue"));
const DatabaseUsageGadget = defineAsyncComponent(() => import("./navbar/DatabaseUsageGadget.vue"));

import { useToastStore } from "../stores/toastStore";
import { useUIStore } from "../stores/uiStore";
import { useEmployeeStore } from "../stores/employeeStore";
import { useOfflineSyncStore } from "../stores/offlineSyncStore";
import { useNotificationLogStore } from "../stores/notificationLogStore";
import { storeToRefs } from "pinia";

export default {
	name: "NavBar",
	setup() {
		const { isRtl, rtlStyles, rtlClasses } = useRtl();
		const toastStore = useToastStore();
		const uiStore = useUIStore();
		const employeeStore = useEmployeeStore();
		const offlineSyncStore = useOfflineSyncStore();
		const notificationLogStore = useNotificationLogStore();
		// Extract reactive refs
		const {
			visible,
			text,
			color,
			timeout,
			loading: toastLoading,
			history,
			unreadCount,
		} = storeToRefs(toastStore);
		const { isFrozen, freezeTitle, freezeMessage } = storeToRefs(uiStore);
		const { currentCashier, currentCashierDisplay } = storeToRefs(employeeStore);
		// Frappe's per-user Notification Log (mentions, assignments, shares,
		// energy points, alerts) merged into the bell alongside `history` --
		// see notificationLogStore.ts.
		const { logs: notificationLogs, unreadCount: notificationLogUnreadCount } =
			storeToRefs(notificationLogStore);

		return {
			notificationLogStore,
			notificationLogs,
			notificationLogUnreadCount,
			isRtl,
			rtlStyles,
			rtlClasses,
			toastStore,
			uiStore,
			offlineSyncStore,
			visible,
			text,
			color,
			timeout,
			toastLoading,
			history,
			unreadCount,
			isFrozen,
			freezeTitle,
			freezeMessage,
			employeeStore,
			currentCashier,
			currentCashierDisplay,
		};
	},
	components: {
		NavbarAppBar,
		NavbarDrawer,
		NavbarSettingsPanel,
		NotificationBell,
		CacheUsageMeter,
		AboutDialog,
		EmployeeSwitchDialog,
		ServerUsageGadget,
		DatabaseUsageGadget,
	},
	props: {
		posProfile: {
			type: Object,
			default: () => ({}),
		},
		pendingInvoices: {
			type: Number,
			default: 0,
		},
		networkOnline: Boolean,
		serverOnline: Boolean,
		serverConnecting: Boolean,
		isIpHost: Boolean,
		bootstrapWarningActive: Boolean,
		bootstrapWarningTooltip: {
			type: String,
			default: "",
		},
		bootstrapCapabilities: {
			type: Array,
			default: () => [],
		},
		syncTotals: {
			type: Object,
			default: () => ({ pending: 0, synced: 0, drafted: 0 }),
		},
		manualOffline: Boolean,
		cacheUsage: {
			type: Number,
			default: 0,
		},
		cacheUsageLoading: {
			type: Boolean,
			default: false,
		},
		cacheUsageDetails: {
			type: Object,
			default: () => ({ total: 0, indexedDB: 0, localStorage: 0 }),
		},
		loadingProgress: {
			type: Number,
			default: 0,
		},
		loadingActive: {
			type: Boolean,
			default: false,
		},
		loadingIndeterminate: {
			type: Boolean,
			default: false,
		},
		loadingMessage: {
			type: String,
			default: "Loading app data...",
		},
	},
	data() {
		return {
			drawer: false,
			mini: true,
			item: 0,
			baseItems: [
				{
					text: "Sales Invoice",
					icon: "mdi-receipt-text-outline",
					children: [
						{ text: "Create Invoice", icon: "mdi-plus-circle-outline", to: "/sales-invoices/new" },
						{ text: "Invoice List", icon: "mdi-format-list-bulleted", to: "/sales-invoices/list" },
					],
				},
				{
					text: "Purchase Invoice",
					icon: "mdi-cart-plus",
					children: [
						{ text: "Create Invoice", icon: "mdi-plus-circle-outline", to: "/purchase-invoices/new" },
						{ text: "Invoice List", icon: "mdi-format-list-bulleted", to: "/purchase-invoices/list" },
					],
				},
				{
					text: "Material Transfer",
					icon: "mdi-truck-fast-outline",
					children: [
						{ text: "New Transfer", icon: "mdi-plus-circle-outline", to: "/material-transfers/new" },
						{ text: "Transfer List", icon: "mdi-format-list-bulleted", to: "/material-transfers/list" },
					],
				},
				{
					text: "Requisition",
					icon: "mdi-clipboard-list-outline",
					children: [
						{ text: "New Requisition", icon: "mdi-plus-circle-outline", to: "/requisitions/new" },
						{ text: "Requisition List", icon: "mdi-format-list-bulleted", to: "/requisitions/list" },
					],
				},
				{
					text: "Expense",
					icon: "mdi-receipt-text-edit-outline",
					children: [
						{ text: "New Expense", icon: "mdi-plus-circle-outline", to: "/expenses/new" },
						{ text: "Expense List", icon: "mdi-format-list-bulleted", to: "/expenses/list" },
					],
				},
				{
					text: "Daily Deposit",
					icon: "mdi-bank-outline",
					children: [
						{ text: "New Deposit", icon: "mdi-plus-circle-outline", to: "/deposits/new" },
						{ text: "Deposit List", icon: "mdi-format-list-bulleted", to: "/deposits/list" },
					],
				},
				{
					// "Supplier" is spliced in dynamically by updateNavigationItems()
					// -- only BSP Admin/System Manager can make a Supplier Payment,
					// same gate as Fund Transfer's "New Transfer" above.
					text: "Payment",
					icon: "mdi-cash-multiple",
					children: [
						{ text: "Customer", icon: "mdi-account", to: "/payments/customer" },
						{ text: "Payment List", icon: "mdi-format-list-bulleted", to: "/payments/list" },
					],
				},
				{
					text: "Reports",
					icon: "mdi-chart-box-outline",
					children: getReportMenuGroups().map((group) => ({
						text: group.title,
						icon: group.icon,
						children: group.children,
					})),
				},
			],
			items: [],
			company: "POS Awesome",
			companyImg: (typeof frappe !== "undefined" && frappe?.boot?.pos_app_logo) || posLogo,
			showAboutDialog: false,
			settingsPanelOpen: false,
			lastSyncTotalsSnapshot: { pending: 0, synced: 0, drafted: 0 },
			syncNotificationPrimed: false,
			lockPosHandler: null,
		};
	},
	watch: {
		snack(newVal, oldVal) {
			if (!newVal && oldVal) {
				this.handleSnackbarClosed();
			}
		},
		syncTotals: {
			handler(newTotals, oldTotals) {
				this.handleSyncTotalsNotification(newTotals, oldTotals);
			},
			deep: true,
			immediate: true,
		},
		posProfile: {
			handler(profile) {
				this.updateNavigationItems();
				// Employees are per profile -- only refetch when it changes.
				const name = profile?.name || "";
				if (name === this._employeesProfileName) return;
				this._employeesProfileName = name;
				void this.fetchTerminalEmployees();
			},
			deep: true,
			immediate: true,
		},
		offlineStatusState: {
			handler() {
				this.syncOfflineStatusSurface();
			},
			deep: true,
			immediate: true,
		},
		currentCashier: {
			handler() {
				this.updateNavigationItems();
			},
			deep: true,
		},
	},
	computed: {
		// Session-only toast history (this.history) merged with Frappe's
		// persisted per-user Notification Log (this.notificationLogs --
		// mentions, assignments, shares, energy points, alerts), newest first,
		// capped to the 10 most recent for the bell.
		mergedNotifications() {
			return [...this.history, ...this.notificationLogs]
				.sort((a, b) => (b.timestamp || 0) - (a.timestamp || 0))
				.slice(0, 10);
		},
		mergedUnreadCount() {
			return (this.unreadCount || 0) + (this.notificationLogUnreadCount || 0);
		},
		appBarColor() {
			return this.isDark ? this.$vuetify.theme.themes.dark.colors.surface : "white";
		},
		offlineStatusState() {
			return {
				pendingInvoices: this.pendingInvoices,
				networkOnline: this.networkOnline,
				serverOnline: this.serverOnline,
				serverConnecting: this.serverConnecting,
				manualOffline: this.manualOffline,
				cacheUsage: this.cacheUsage,
				cacheUsageDetails: this.cacheUsageDetails,
				bootstrapWarningActive: this.bootstrapWarningActive,
				bootstrapWarningTooltip: this.bootstrapWarningTooltip,
				bootstrapCapabilities: this.bootstrapCapabilities,
			};
		},
		drawerFooterAction() {
			return {
				id: "settings",
				text: this.__("Settings"),
				subtitle: this.__("Offline, terminal, and system controls"),
				icon: "mdi-cog-outline",
			};
		},
		settingsSections() {
			const offlineActions = [
				{
					id: "refresh-offline-data",
					label: this.__("Refresh Offline Data"),
					subtitle: this.__("Fetch the latest offline prerequisite updates"),
					icon: "mdi-sync",
					tone: "info",
				},
				{
					id: "rebuild-offline-data",
					label: this.__("Rebuild Offline Data"),
					subtitle: this.__("Recreate local offline prerequisites from scratch"),
					icon: "mdi-refresh-circle",
					tone: "warning",
				},
				{
					id: "clear-cache",
					label: this.__("Clear Cache"),
					subtitle: this.__("Remove cached data and reload the POS app"),
					icon: "mdi-broom",
					tone: "warning",
				},
				{
					id: "open-diagnostics",
					label: this.__("View Data Diagnostics"),
					subtitle: this.__("Inspect cache, sync, and prerequisite status"),
					icon: "mdi-file-search-outline",
					tone: "primary",
				},
			];

			const terminalActions = [];
			if (this.posProfile?.posa_enable_customer_display) {
				terminalActions.push({
					id: "open-customer-display",
					label: this.__("Open Customer Display"),
					subtitle: this.__("Show the active cart on a customer-facing screen"),
					icon: "mdi-monitor-eye",
					tone: "primary",
				});
			}

			const personalActions = [
				{
					id: "manage-cashier-pin",
					label: this.__("Manage Cashier PIN"),
					subtitle: this.currentCashierDisplay || this.__("Create or change your PIN"),
					icon: "mdi-form-textbox-password",
					tone: "secondary",
				},
				{
					id: "toggle-theme",
					label: this.__("Toggle Theme"),
					subtitle: this.__("Switch the POS appearance theme"),
					icon: "mdi-theme-light-dark",
					tone: "secondary",
				},
			];

			const systemActions = [
				{
					id: "logout",
					label: this.__("Logout"),
					subtitle: this.__("Sign out of the current POS session"),
					icon: "mdi-logout",
					tone: "danger",
				},
			];

			return [
				{
					id: "offline-sync",
					title: this.__("Offline & Sync"),
					description: this.__("Keep offline prerequisites healthy and recover stale data safely."),
					actions: offlineActions,
				},
				{
					id: "terminal-devices",
					title: this.__("Terminal & Devices"),
					description: this.__("Tools for customer-facing screens and terminal-specific actions."),
					actions: terminalActions,
				},
				{
					id: "personal",
					title: this.__("Personal"),
					description: this.__("Appearance and user-level preferences for the current session."),
					actions: personalActions,
				},
				{
					id: "system-diagnostics",
					title: this.__("System / Diagnostics"),
					description: this.__("Low-frequency maintenance and system details."),
					actions: systemActions,
				},
			].filter((section) => section.actions.length);
		},
	},
	mounted() {
		this.updateNavigationItems();
		this.initializeNavbar();
		this.setupEventListeners();
		this.syncOfflineStatusSurface();
	},

	created() {
		// Initialize early to prevent reactivity issues
		this.preInitialize();
	},
	unmounted() {
		if (this.notificationUpdateHandle !== null) {
			if (this.notificationUpdateUsesTimeout) {
				clearTimeout(this.notificationUpdateHandle);
			} else if (typeof window !== "undefined" && typeof window.cancelAnimationFrame === "function") {
				window.cancelAnimationFrame(this.notificationUpdateHandle);
			}
			this.notificationUpdateHandle = null;
		}
		if (this.eventBus) {
			this.eventBus.off("show_message");
			this.eventBus.off("set_company", this.handleSetCompany);
			this.eventBus.off("invoice_submission_failed", this.handleInvoiceSubmissionFailed);
			if (this.lockPosHandler) {
				this.eventBus.off("lock_pos_screen", this.lockPosHandler);
			}
		}
	},
	methods: {
		// Opening the bell marks both notification sources read: the toast
		// history's local unread counter, and Frappe's Notification Log
		// entries on the server (never deleted -- see notificationLogStore.ts).
		handleNotificationsRead() {
			this.toastStore.markRead();
			this.notificationLogStore.markAllRead();
		},
		// "Clear All" only clears the POS's own ephemeral toast history --
		// Notification Log entries are real Frappe documents shared with
		// Desk, so they're marked read (already done via handleNotificationsRead
		// on open) rather than deleted.
		handleNotificationsClear() {
			this.toastStore.clearHistory();
		},
		// Clicking a Notification Log entry (it has a `link`, unlike toast
		// history entries) marks that single entry read on the server.
		handleNotificationOpen(item) {
			if (item && (item.route || item.link)) {
				this.notificationLogStore.markOneRead(item.id);
			}
			// Documents with their own POS Awesome detail page (e.g. a
			// Requisition alert) open in-app; NotificationBell falls back to the
			// Desk link in a new tab for everything else.
			if (item?.route) {
				this.$router.push(item.route);
			}
		},
		preInitialize() {
			// Early initialization to prevent cache-related element destruction
			// Use reactive assignment instead of direct property modification
			if (typeof frappe !== "undefined" && frappe.boot) {
				// Set company reactively
				if (frappe.boot.sysdefaults && frappe.boot.sysdefaults.company) {
					this.$set
						? this.$set(this, "company", frappe.boot.sysdefaults.company)
						: (this.company = frappe.boot.sysdefaults.company);
				}

				// Set company logo reactively - prioritize app_logo over banner_image
				if (frappe.boot.website_settings) {
					const logo =
						frappe.boot.website_settings.app_logo || frappe.boot.website_settings.banner_image;
					if (logo) {
						this.$set ? this.$set(this, "companyImg", logo) : (this.companyImg = logo);
					}
				}
			}
		},
		updateNavigationItems() {
			const items = [...this.baseItems];
			items.unshift({
				text: "Dashboard",
				icon: "mdi-view-dashboard-outline",
				to: "/overview",
			});
			// Admin-only shortcuts to master/HR/payroll doctypes in the desk.
			if (isFundTransferManager()) {
				items.splice(1, 0, {
					text: "My Workspace",
					icon: "mdi-view-grid-plus-outline",
					to: "/my-workspace",
				});
			}
			if (this.posProfile?.posa_use_gift_cards) {
				items.splice(1, 0, {
					text: "Gift Cards",
					icon: "mdi-card-account-details-outline",
					to: "/gift-cards",
				});
			}
			if (this.posProfile?.posa_enable_cash_movement) {
				items.push({
					text: "Cash Movement",
					icon: "mdi-cash-sync",
					to: "/cash-movement",
				});
			}
			// The list itself is visible to everyone -- it's scoped server-side
			// to each user's own showroom account. Only "New Transfer" (creating
			// one) is restricted to BSP Admin / System Manager.
			items.push({
				text: "Fund Transfer",
				icon: "mdi-bank-transfer",
				children: [
					...(isFundTransferManager()
						? [{ text: "New Transfer", icon: "mdi-plus-circle-outline", to: "/fund-transfer/new" }]
						: []),
					{ text: "Transfer List", icon: "mdi-format-list-bulleted", to: "/fund-transfer/list" },
				],
			});
			// Production Requirement: System Manager / BSP Admin manage it, BSP
			// Viewer can only look (no "New"); hidden from everyone else. Same
			// rule is enforced server-side in api/production_requirements.py.
			if (isPosWarehouseSwitcher()) {
				items.push({
					text: "Production Requirement",
					icon: "mdi-clipboard-check-outline",
					children: [
						...(isFundTransferManager()
							? [{ text: "New Requirement", icon: "mdi-plus-circle-outline", to: "/production-requirements/new" }]
							: []),
						{ text: "Requirement List", icon: "mdi-format-list-bulleted", to: "/production-requirements/list" },
					],
				});
			}
			if (isPosWarehouseSwitcher()) {
				items.push({
					text: "Production Plan",
					icon: "mdi-factory",
					children: [
						{ text: "Create Plan", icon: "mdi-plus-circle-outline", to: "/production-plans/new" },
						{ text: "Plan List", icon: "mdi-format-list-bulleted", to: "/production-plans/list" },
					],
				});
				items.push({
					text: "Bill of Materials",
					icon: "mdi-clipboard-list-outline",
					children: [
						{ text: "Create BOM", icon: "mdi-plus-circle-outline", to: "/boms/new" },
						{ text: "BOM List", icon: "mdi-format-list-bulleted", to: "/boms/list" },
					],
				});
			}
			// Molding and Material Issue/Receipt: visible to System Manager, BSP
			// Admin and BSP Viewer; the "New" entries only to System Manager /
			// BSP Admin since BSP Viewer is read-only (re-checked server-side in
			// api/molding.py and api/stock_entries.py).
			if (isPosWarehouseSwitcher()) {
				const canCreate = isFundTransferManager();
				const section = (text, icon, base, newText, listText) => ({
					text,
					icon,
					children: [
						...(canCreate ? [{ text: newText, icon: "mdi-plus-circle-outline", to: `${base}/new` }] : []),
						{ text: listText, icon: "mdi-format-list-bulleted", to: `${base}/list` },
					],
				});
				items.push(
					section("Molding Daily Production", "mdi-factory", "/molding-production", "New Production", "Production List"),
					section("Molding Weekly Wastage", "mdi-delete-variant", "/molding-wastage", "New Wastage", "Wastage List"),
					section("Material Issue", "mdi-package-up", "/material-issues", "New Issue", "Issue List"),
					section("Material Receipt", "mdi-package-down", "/material-receipts", "New Receipt", "Receipt List"),
				);
			}
			// Same gate as "New Transfer" above -- only BSP Admin/System Manager
			// can make a Supplier Payment. Rebuilds the "Payment" entry (and its
			// children array) rather than mutating it in place -- `items` is only
			// a shallow copy of `this.baseItems`, so splicing into the existing
			// children array would permanently leak "Supplier" into baseItems
			// and duplicate it on every later call to this method.
			if (isFundTransferManager()) {
				const paymentIndex = items.findIndex((i) => i.text === "Payment");
				if (paymentIndex !== -1) {
					const paymentItem = items[paymentIndex];
					items[paymentIndex] = {
						...paymentItem,
						children: [
							...paymentItem.children.slice(0, 1),
							{ text: "Supplier", icon: "mdi-truck-delivery", to: "/payments/supplier" },
							...paymentItem.children.slice(1),
						],
					};
				}
			}
			this.items = items;
		},
		async fetchTerminalEmployees() {
			if (!this.posProfile?.name) {
				this.employeeStore.setTerminalEmployees([]);
				return;
			}

			try {
				const response = await frappe.call({
					method: "posawesome.posawesome.api.employees.get_terminal_employees",
					args: {
						pos_profile: this.posProfile.name,
					},
				});
				this.employeeStore.setTerminalEmployees(response?.message || []);
			} catch (error) {
				console.error("Failed to load terminal employees", error);
				this.employeeStore.setTerminalEmployees([]);
			}
		},
		lockPosScreen() {
			this.employeeStore.lockTerminal();
		},

		initializeNavbar() {
			// Watch store for company changes
			this.$watch(
				() => this.uiStore.companyDoc,
				(doc) => {
					this.handleSetCompany(doc);
				},
				{ deep: true, immediate: true },
			);

			// Enhanced initialization with better reactivity handling
			const updateCompanyInfo = () => {
				let updated = false;

				// Update company if not already set or changed
				if (frappe.boot && frappe.boot.sysdefaults && frappe.boot.sysdefaults.company) {
					if (this.company !== frappe.boot.sysdefaults.company) {
						this.company = frappe.boot.sysdefaults.company;
						updated = true;
					}
				}

				// Update logo if not already set or changed
				if (frappe.boot && frappe.boot.website_settings) {
					const newLogo =
						frappe.boot.website_settings.app_logo || frappe.boot.website_settings.banner_image;
					if (newLogo && this.companyImg !== newLogo) {
						this.companyImg = newLogo;
						updated = true;
					}
				}

				// Only force update if something actually changed
				if (updated) {
					this.$nextTick(() => {
						// Emit event to parent components if needed
						this.$emit("navbar-updated");
					});
				}
			};

			// Check if frappe is available
			if (typeof frappe !== "undefined") {
				updateCompanyInfo();
			} else {
				// Wait for frappe to become available
				const checkFrappe = setInterval(() => {
					if (typeof frappe !== "undefined") {
						clearInterval(checkFrappe);
						updateCompanyInfo();
					}
				}, 100);

				// Clear interval after 5 seconds to prevent infinite checking
				setTimeout(() => clearInterval(checkFrappe), 5000);
			}
		},

		setupEventListeners() {
			if (this.eventBus) {
				this.eventBus.on("show_message", (data) => this.toastStore.show(data));
				this.eventBus.on("invoice_submission_failed", this.handleInvoiceSubmissionFailed);
				this.lockPosHandler = () => this.lockPosScreen();
				this.eventBus.on("lock_pos_screen", this.lockPosHandler);
			}
		},
		handleNavClick() {
			this.drawer = !this.drawer;
			this.$emit("nav-click");
		},
		openSettingsPanel() {
			this.drawer = false;
			this.closeOfflineStatusPanel();
			this.refreshCacheUsage();
			this.settingsPanelOpen = true;
		},
		closeSettingsPanel() {
			this.settingsPanelOpen = false;
		},
		goDesk() {
			window.location.href = "/app";
		},

		openCloseShift() {
			this.$emit("close-shift");
		},
		closeOfflineStatusPanel() {
			this.offlineSyncStore.setPanelOpen(false);
		},
		handleRefreshOfflineDataAction() {
			this.closeOfflineStatusPanel();
			this.refreshCacheUsage();
			this.$emit("refresh-offline-data");
		},
		handleRebuildOfflineDataAction() {
			this.closeOfflineStatusPanel();
			this.$emit("rebuild-offline-data");
		},
		handleClearCacheAction() {
			this.closeOfflineStatusPanel();
			this.refreshCacheUsage();
			return this.clearCache();
		},
		handleOpenOfflineDiagnosticsAction() {
			this.closeOfflineStatusPanel();
			this.refreshCacheUsage();
			this.$emit("open-offline-diagnostics");
		},
		handleSettingsPanelAction(actionId) {
			switch (actionId) {
				case "refresh-offline-data":
					this.closeSettingsPanel();
					this.refreshCacheUsage();
					this.$emit("refresh-offline-data");
					break;
				case "rebuild-offline-data":
					this.closeSettingsPanel();
					this.$emit("rebuild-offline-data");
					break;
				case "clear-cache":
					this.closeSettingsPanel();
					this.refreshCacheUsage();
					void this.clearCache();
					break;
				case "open-diagnostics":
					this.closeSettingsPanel();
					this.refreshCacheUsage();
					this.$emit("open-offline-diagnostics");
					break;
				case "open-customer-display":
					this.closeSettingsPanel();
					this.$emit("open-customer-display");
					break;
				case "toggle-theme":
					this.closeSettingsPanel();
					this.toggleTheme();
					break;
				case "show-about":
					this.closeSettingsPanel();
					this.showAboutDialog = true;
					break;
				case "logout":
					this.closeSettingsPanel();
					this.logOut();
					break;
				default:
					break;
			}
		},
		parseBootstrapWarningLines() {
			return String(this.bootstrapWarningTooltip || "")
				.split("\n")
				.map((line) => line.trim())
				.filter(Boolean);
		},
		syncOfflineStatusSurface() {
			this.offlineSyncStore.setSummary({
				networkOnline: Boolean(this.networkOnline),
				serverOnline: Boolean(this.serverOnline),
				serverConnecting: Boolean(this.serverConnecting),
				manualOffline: Boolean(this.manualOffline),
				pendingInvoices: Number(this.pendingInvoices || 0),
				cacheUsage: Number(this.cacheUsage || 0),
				cacheUsageDetails: this.cacheUsageDetails || {
					total: 0,
					indexedDB: 0,
					localStorage: 0,
				},
			});

			const warningLines = this.parseBootstrapWarningLines();
			const warningTitle =
				warningLines[0] ||
				(this.bootstrapWarningActive
					? this.__("POS is running with limited offline prerequisites.")
					: "");
			const warningMessages = warningTitle ? warningLines.slice(1) : warningLines;
			this.offlineSyncStore.setBootstrapWarning({
				active: Boolean(this.bootstrapWarningActive),
				title: warningTitle,
				messages: warningMessages,
			});
			this.offlineSyncStore.setCapabilitySummaries(
				Array.isArray(this.bootstrapCapabilities) ? this.bootstrapCapabilities : [],
			);

			const shouldInjectFallback = this.offlineSyncStore.resourceStates.length === 0;
			if (shouldInjectFallback) {
				if (this.bootstrapWarningActive) {
					this.offlineSyncStore.setResourceStates([
						{
							resourceId: "bootstrap_config",
							status: "limited",
							lastSyncedAt: null,
							watermark: null,
							lastSuccessHash: null,
							lastError: warningMessages.join(" "),
							consecutiveFailures: 0,
							scopeSignature: this.posProfile?.name ? `profile:${this.posProfile.name}` : null,
							schemaVersion: null,
						},
					]);
				} else {
					this.offlineSyncStore.setResourceStates([]);
				}
			}
		},
		async clearCache() {
			if (this.clearingCache) {
				return;
			}
			if (isOffline()) {
				this.toastStore.show({
					color: "warning",
					title: this.__("Cannot clear cache while offline"),
				});
				return;
			}
			let shouldReload = false;
			try {
				this.clearingCache = true;
				this.toastStore.show({
					color: "info",
					title: this.__("Clearing local cache..."),
				});
				let westernPref = null;
				if (typeof localStorage !== "undefined") {
					westernPref = localStorage.getItem("use_western_numerals");
				}
				try {
					await forceClearAllCache();
					await clearAllCaches({ confirmBeforeClear: false });
				} finally {
					if (westernPref !== null && typeof localStorage !== "undefined") {
						localStorage.setItem("use_western_numerals", westernPref);
					}
				}
				this.toastStore.show({
					color: "success",
					title: this.__("Cache cleared successfully"),
				});
				shouldReload = true;
			} catch (e) {
				console.error("Failed to clear cache", e);
				this.toastStore.show({
					color: "error",
					title: this.__("Failed to clear cache"),
				});
			} finally {
				this.clearingCache = false;
				if (shouldReload) {
					setTimeout(() => location.reload(), 1000);
				}
			}
		},
		toggleTheme() {
			this.$emit("toggle-theme");
		},
		logOut() {
			this.$emit("logout");
		},
		refreshCacheUsage() {
			this.$emit("refresh-cache-usage");
		},
		handleSyncTotalsNotification(newTotals = {}, oldTotals = {}) {
			const normalized = this.normalizeSyncTotals(newTotals);
			const previous = this.syncNotificationPrimed
				? this.normalizeSyncTotals(this.lastSyncTotalsSnapshot)
				: this.normalizeSyncTotals(oldTotals);

			// Prime state without spamming when component mounts
			if (!this.syncNotificationPrimed) {
				this.syncNotificationPrimed = true;
				this.lastSyncTotalsSnapshot = normalized;

				if (this.hasOfflineSyncCounts(normalized)) {
					this.toastStore.show({
						title: this.__("Offline invoices status"),
						detail: this.__("Pending: {0} | Synced: {1} | Draft: {2}", [
							normalized.pending,
							normalized.synced,
							normalized.drafted,
						]),
						color: normalized.pending ? "warning" : "success",
					});
				}
				return;
			}

			const diffSynced = Math.max(0, normalized.synced - previous.synced);
			const diffDrafted = Math.max(0, normalized.drafted - previous.drafted);

			if (normalized.pending !== previous.pending) {
				const pendingTitle =
					normalized.pending > 0
						? this.__("{0} offline invoice{1} pending", [
								normalized.pending,
								normalized.pending > 1 ? "s" : "",
							])
						: this.__("No pending offline invoices");

				this.toastStore.show({
					title: pendingTitle,
					detail: this.__("Pending count updated from {0} to {1}", [
						previous.pending,
						normalized.pending,
					]),
					color: normalized.pending ? "warning" : "success",
				});
			}

			if (diffSynced > 0) {
				this.toastStore.show({
					title: this.__("{0} offline invoice{1} synced", [diffSynced, diffSynced > 1 ? "s" : ""]),
					detail: this.__("Pending: {0}", [normalized.pending]),
					color: "success",
				});
			}

			if (diffDrafted > 0) {
				this.toastStore.show({
					title: this.__("{0} offline invoice{1} saved as draft", [
						diffDrafted,
						diffDrafted > 1 ? "s" : "",
					]),
					detail: this.__("Pending: {0}", [normalized.pending]),
					color: "warning",
				});
			}

			if (normalized.pending === 0 && previous.pending > 0 && diffSynced === 0 && diffDrafted === 0) {
				this.toastStore.show({
					title: this.__("Offline invoices synced"),
					detail: this.__("All pending invoices are up to date"),
					color: "success",
				});
			}

			this.lastSyncTotalsSnapshot = normalized;
		},
		normalizeSyncTotals(totals = {}) {
			const toNumber = (value) => {
				const parsed = Number(value);
				return Number.isFinite(parsed) ? parsed : 0;
			};

			return {
				pending: toNumber(totals.pending),
				synced: toNumber(totals.synced),
				drafted: toNumber(totals.drafted),
			};
		},
		hasOfflineSyncCounts(totals = {}) {
			const normalized = this.normalizeSyncTotals(totals);
			return normalized.pending > 0 || normalized.synced > 0 || normalized.drafted > 0;
		},
		handleInvoiceSubmissionFailed(payload = {}) {
			const invoiceNumber =
				payload.invoice ||
				payload.invoiceId ||
				payload.invoice_name ||
				payload.name ||
				payload.reference;
			const rawReason = (payload.reason || payload.error || payload.message || "").toString().trim();
			const reasonText =
				rawReason || this.__("The invoice stayed in draft. Please review and submit it manually.");
			const title = invoiceNumber
				? this.__("Invoice {0} submission failed", [invoiceNumber])
				: this.__("Invoice submission failed");

			this.toastStore.show({
				title,
				detail: this.__("Saved as draft because: {0}", [reasonText]),
				color: "error",
				timestamp: payload.timestamp || Date.now(),
			});

			// Show message already handled by toastStore.show above? No, above adds to history and shows snack.
			// The original code did both: addBellNotification (history) and showMessage (snack).
			// Our new toastStore.show does both. So one call is enough.
		},

		// Notification logic moved to toastStore

		handleSetCompany(data) {
			if (typeof data === "string") {
				this.company = data;
			} else if (data && data.name) {
				this.company = data.name;
				if (data.company_image) {
					this.companyImg = data.company_image;
				}
			}
		},
		handleMouseLeave() {
			if (!this.drawer) return;
			clearTimeout(this._closeTimeout);
			this._closeTimeout = setTimeout(() => {
				this.drawer = false;
				this.mini = true;
			}, 250);
		},
		__(text, args = []) {
			if (window.__) {
				const nextArgs = Array.isArray(args) ? args : [args];
				return window.__(text, ...nextArgs);
			}
			return text;
		},
	},
	emits: [
		"nav-click",
		"change-page",
		"close-shift",
		"sync-invoices",
		"retry-status",
		"open-customer-display",
		"toggle-offline",
		"refresh-offline-data",
		"rebuild-offline-data",
		"open-offline-diagnostics",
		"toggle-theme",
		"logout",
		"refresh-cache-usage",
		"update-after-delete",
		"navbar-updated",
	],
};
</script>

<style scoped>
/* Main navigation container styles - scoped to POSApp */
.posapp nav {
	position: relative;
	z-index: 1000;
}

/* Snackbar positioning - scoped to POSApp */
.posapp :deep(.v-snackbar) {
	z-index: 9999;
}

.status-entry-surface {
	position: relative;
	display: flex;
	align-items: center;
}
</style>
