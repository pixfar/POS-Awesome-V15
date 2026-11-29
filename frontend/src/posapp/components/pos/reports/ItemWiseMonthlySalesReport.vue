<template>
	<div class="pa-0 h-100 invoice-shell pos-list-page">
		<v-card flat class="invoice-section-card pos-themed-card pos-list-card imsr-card">
			<div class="pos-list-header">
				<div class="pos-list-header__main">
					<p class="pos-list-header__eyebrow">{{ __('Sales') }}</p>
					<h3 class="pos-list-header__title">{{ __('Item Wise Monthly Sales Report') }}</h3>
					<p class="pos-list-header__subtitle">
						{{ __('Monthly item-wise sales summary with warehouse qty and value split') }}
					</p>
				</div>
				<div class="pos-list-header__actions">
					<v-btn
						variant="tonal"
						size="small"
						class="text-none"
						prepend-icon="mdi-arrow-left"
						@click="goBack"
					>
						{{ __('Back to Reports') }}
					</v-btn>
				</div>
			</div>

			<div class="pos-list-filters imsr-filters">
				<v-autocomplete
					v-model="selectedWarehouses"
					:items="warehouseOptions"
					item-title="name"
					item-value="name"
					:label="__('Warehouse')"
					multiple
					chips
					closable-chips
					density="compact"
					variant="outlined"
					hide-details
					clearable
					class="pos-themed-input imsr-filters__warehouse"
				/>
				<DateFilterField
					v-model="fromDate"
					:label="__('From Date')"
					:clearable="false"
					field-class="pos-themed-input imsr-filters__date"
				/>
				<DateFilterField
					v-model="toDate"
					:label="__('To Date')"
					:clearable="false"
					:min="fromDate"
					field-class="pos-themed-input imsr-filters__date"
				/>
				<v-switch
					v-model="hideZeroColumns"
					density="compact"
					hide-details
					color="primary"
					class="imsr-filters__toggle"
					:label="__('Hide Zero Columns')"
				/>
				<v-btn
					color="primary"
					variant="flat"
					class="text-none imsr-filters__run"
					prepend-icon="mdi-magnify"
					:loading="loading"
					@click="loadReport"
				>
					{{ __('Run Report') }}
				</v-btn>
			</div>

			<v-alert v-if="errorMessage" type="error" density="compact" class="ma-4">
				{{ errorMessage }}
			</v-alert>

			<div v-else-if="loading" class="imsr-state">
				<v-progress-circular indeterminate color="primary" />
			</div>

			<template v-else>
				<div class="pos-list-stats">
					<div class="pos-list-stat pos-list-stat--primary">
						<span class="pos-list-stat__label">{{ __('Rows') }}</span>
						<strong class="pos-list-stat__value">{{ rows.length }}</strong>
					</div>
					<div class="pos-list-stat pos-list-stat--success">
						<span class="pos-list-stat__label">{{ __('Grand Total Qty') }}</span>
						<strong class="pos-list-stat__value">{{ formatNumber(summaryQty) }}</strong>
					</div>
					<div class="pos-list-stat pos-list-stat--success">
						<span class="pos-list-stat__label">{{ __('Grand Total Value') }}</span>
						<strong class="pos-list-stat__value">{{ formatCurrency(summaryValue) }}</strong>
					</div>
					<div class="pos-list-stat">
						<span class="pos-list-stat__label">{{ __('Shown Warehouses') }}</span>
						<strong class="pos-list-stat__value">{{ warehouseColumnCount }}</strong>
					</div>
				</div>

				<div class="imsr-table-wrap">
					<v-table density="comfortable" class="pos-themed-table imsr-table">
						<thead>
							<tr>
								<th
									v-for="column in columns"
									:key="column.fieldname"
									:class="isNumericColumn(column) ? 'text-right' : 'text-left'"
								>
									{{ column.label }}
								</th>
							</tr>
						</thead>
						<tbody>
							<tr v-for="(row, index) in rows" :key="row.item_code || index">
								<td
									v-for="column in columns"
									:key="column.fieldname"
									:class="[
										isNumericColumn(column) ? 'text-right' : 'text-left',
										{ 'imsr-code': column.fieldname === 'item_code' },
									]"
								>
									{{ formatCell(row[column.fieldname], column) }}
								</td>
							</tr>
							<tr v-if="!rows.length">
								<td :colspan="columns.length || 1" class="text-center text-medium-emphasis py-4">
									{{ __('No data') }}
								</td>
							</tr>
						</tbody>
					</v-table>
				</div>
			</template>
		</v-card>
	</div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue';
import { useRouter } from 'vue-router';
import DateFilterField from '../shared/DateFilterField.vue';
import { useWarehouseFilterOptions } from '../shared/useWarehouseFilterOptions';
import { useUIStore } from '../../../stores/uiStore';

const __ = window.__ || ((text) => text);
const router = useRouter();
const uiStore = useUIStore();
const { warehouseOptions, loadWarehouseOptions } = useWarehouseFilterOptions();

const today = () => frappe?.datetime?.get_today?.() || new Date().toISOString().slice(0, 10);
const monthStart = () => frappe?.datetime?.month_start?.() || `${today().slice(0, 8)}01`;

const fromDate = ref(monthStart());
const toDate = ref(today());
const selectedWarehouses = ref([]);
const hideZeroColumns = ref(true);
const loading = ref(false);
const errorMessage = ref('');
const columns = ref([]);
const rows = ref([]);

const reportName = 'Item Wise Sales Summary Report';

const isNumericColumn = (column) => ['Currency', 'Float', 'Int'].includes(column?.fieldtype);

const formatNumber = (value) => Number(value || 0).toLocaleString('en-US', {
	minimumFractionDigits: Number(value || 0) % 1 ? 2 : 0,
	maximumFractionDigits: 2,
});

const formatCurrency = (value) => {
	const symbol = uiStore.posProfile?.currency_symbol || '৳';
	return `${symbol} ${formatNumber(value)}`;
};

const formatCell = (value, column) => {
	if (value == null || value === '') return '—';
	if (column?.fieldtype === 'Currency') return formatCurrency(value);
	if (column?.fieldtype === 'Float' || column?.fieldtype === 'Int') return formatNumber(value);
	return value;
};

const summaryQty = computed(() =>
	rows.value.reduce((sum, row) => sum + Number(row.quantity || 0), 0),
);

const summaryValue = computed(() =>
	rows.value.reduce((sum, row) => sum + Number(row.value || 0), 0),
);

const warehouseColumnCount = computed(() =>
	columns.value.filter((column) =>
		String(column.fieldname || '').endsWith('_value') ||
		(!['item_code', 'item_name', 'item_group', 'quantity', 'value'].includes(column.fieldname)),
	).length,
);

const loadReport = async () => {
	loading.value = true;
	errorMessage.value = '';
	try {
		const { message } = await frappe.call({
			method: 'frappe.desk.query_report.run',
			args: {
				report_name: reportName,
				filters: {
					company: uiStore.posProfile?.company || frappe.defaults.get_user_default('Company'),
					from_date: fromDate.value,
					to_date: toDate.value,
					warehouse: selectedWarehouses.value,
					hide_zero_columns: hideZeroColumns.value ? 1 : 0,
				},
			},
		});
		columns.value = message?.columns || [];
		rows.value = message?.result || [];
	} catch (error) {
		errorMessage.value = error?.message || __('Failed to load report.');
		columns.value = [];
		rows.value = [];
	} finally {
		loading.value = false;
	}
};

const goBack = () => {
	router.push('/reports');
};

onMounted(async () => {
	await loadWarehouseOptions();
	if (!selectedWarehouses.value.length && uiStore.posProfile?.warehouse) {
		selectedWarehouses.value = [uiStore.posProfile.warehouse];
	}
	await loadReport();
});
</script>

<style scoped>
@import '../invoice-shared-styles.css';

.imsr-card {
	overflow-y: auto;
	overflow-x: hidden;
}

.imsr-card > * {
	flex-shrink: 0;
}

.imsr-filters {
	align-items: center;
	gap: 12px;
	flex-wrap: wrap;
}

.imsr-filters__warehouse {
	flex: 2 1 320px;
	min-width: 260px;
}

.imsr-filters__date {
	flex: 1 1 180px;
	min-width: 180px;
}

.imsr-filters__toggle {
	flex: 0 1 auto;
}

.imsr-filters__run {
	flex: 0 0 auto;
}

.imsr-state {
	padding: 32px;
	display: flex;
	justify-content: center;
}

.imsr-table-wrap {
	margin: 0 18px 18px;
	overflow-x: auto;
	border: 1px solid var(--pos-panel-border);
	border-radius: 12px;
}

.imsr-table :deep(table) {
	min-width: 960px;
}

.imsr-table :deep(thead th) {
	background: var(--pos-table-head-bg) !important;
	border-bottom: 1px solid var(--pos-panel-border) !important;
	font-size: 0.72rem !important;
	font-weight: 700 !important;
	text-transform: uppercase;
	letter-spacing: 0.04em;
	color: var(--pos-table-head-text) !important;
}

.imsr-table :deep(tbody tr:hover) {
	background: color-mix(in srgb, var(--pos-primary) 5%, transparent);
}

.imsr-code {
	font-family: "Roboto Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
	font-weight: 600;
	color: var(--pos-accent-teal);
}

@media (max-width: 720px) {
	.imsr-table-wrap {
		margin: 0 10px 14px;
	}
}
</style>
