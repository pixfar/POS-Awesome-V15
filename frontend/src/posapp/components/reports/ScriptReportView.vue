<template>
	<div class="pa-0 h-100 invoice-shell pos-list-page script-report-page">
		<v-card flat class="invoice-section-card pos-themed-card pos-list-card script-report-card">
			<div class="pos-list-header">
				<div class="pos-list-header__main">
					<p class="pos-list-header__eyebrow">{{ __('Reports') }}</p>
					<h3 class="pos-list-header__title">{{ __(reportTitle) }}</h3>
					<p v-if="dataRows.length" class="pos-list-header__subtitle">
						{{ __('Total Rows') }}: {{ dataRows.length }}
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
						{{ __('Back') }}
					</v-btn>
					<v-menu :close-on-content-click="false">
						<template #activator="{ props: menuProps }">
							<v-btn
								v-bind="menuProps"
								variant="tonal"
								size="small"
								class="text-none"
								prepend-icon="mdi-view-column-outline"
							>
								{{ __('Pick Columns') }}
							</v-btn>
						</template>
						<v-card min-width="280" max-height="420" class="pa-2">
							<div class="d-flex ga-2 mb-2">
								<v-btn size="x-small" variant="text" class="text-none" @click="showAllColumns">
									{{ __('Select All') }}
								</v-btn>
								<v-btn size="x-small" variant="text" class="text-none" @click="hideAllColumns">
									{{ __('Clear') }}
								</v-btn>
							</div>
							<v-checkbox
								v-for="column in allColumns"
								:key="column.fieldname"
								v-model="visibleFieldnames"
								:label="column.label"
								:value="column.fieldname"
								density="compact"
								hide-details
							/>
						</v-card>
					</v-menu>
					<v-btn
						variant="tonal"
						size="small"
						class="text-none"
						prepend-icon="mdi-printer-outline"
						:disabled="!displayRows.length"
						@click="printReport"
					>
						{{ __('Print') }}
					</v-btn>
					<v-btn
						variant="tonal"
						size="small"
						class="text-none"
						prepend-icon="mdi-file-pdf-box"
						:disabled="!displayRows.length"
						@click="pdfReport"
					>
						{{ __('PDF') }}
					</v-btn>
					<v-btn
						variant="tonal"
						size="small"
						class="text-none"
						prepend-icon="mdi-microsoft-excel"
						:disabled="!displayRows.length"
						@click="exportFile('Excel')"
					>
						{{ __('Excel') }}
					</v-btn>
					<v-btn
						variant="tonal"
						size="small"
						class="text-none"
						prepend-icon="mdi-file-delimited-outline"
						:disabled="!displayRows.length"
						@click="exportFile('CSV')"
					>
						{{ __('CSV') }}
					</v-btn>
					<v-btn
						variant="tonal"
						size="small"
						class="text-none"
						prepend-icon="mdi-refresh"
						:loading="loading"
						:title="__('Reload report with current filters')"
						@click="runReport"
					>
						{{ __('Refresh') }}
					</v-btn>
					<v-btn
						color="primary"
						variant="flat"
						size="small"
						class="text-none"
						prepend-icon="mdi-play-circle-outline"
						:loading="loading"
						:title="__('Run report')"
						@click="runReport"
					>
						{{ __('Run') }}
					</v-btn>
				</div>
			</div>

			<div v-if="filterDefs.length" class="script-report-filters">
				<template v-for="filter in filterDefs" :key="filter.fieldname">
					<DateFilterField
						v-if="filter.fieldtype === 'Date'"
						v-model="filterValues[filter.fieldname]"
						:label="__(filter.label)"
						:clearable="!filter.reqd"
						field-class="pos-themed-input script-report-filters__field"
						@update:model-value="() => onFilterChanged(filter)"
					/>
					<div v-else-if="filter.fieldtype === 'Check'" class="script-report-filters__check-wrap">
						<v-switch
							v-model="filterValues[filter.fieldname]"
							:label="__(filter.label)"
							density="compact"
							hide-details
							color="primary"
							:true-value="1"
							:false-value="0"
							@update:model-value="() => onFilterChanged(filter)"
						/>
					</div>
					<v-select
						v-else-if="filter.fieldtype === 'Select'"
						v-model="filterValues[filter.fieldname]"
						:items="selectOptions(filter)"
						item-title="title"
						item-value="value"
						:label="__(filter.label)"
						density="compact"
						variant="outlined"
						hide-details
						:clearable="!filter.reqd"
						class="pos-themed-input script-report-filters__field"
						@update:model-value="() => onFilterChanged(filter)"
					/>
					<v-autocomplete
						v-else-if="isMultiSelect(filter)"
						v-model="filterValues[filter.fieldname]"
						:items="linkOptions[filter.fieldname] || []"
						item-title="title"
						item-value="value"
						:label="__(filter.label)"
						multiple
						chips
						closable-chips
						density="compact"
						variant="outlined"
						hide-details
						clearable
						:loading="!!linkLoading[filter.fieldname]"
						class="pos-themed-input script-report-filters__field script-report-filters__wide"
						@update:search="(txt) => searchLink(filter, txt)"
						@update:model-value="() => onFilterChanged(filter)"
					/>
					<v-autocomplete
						v-else-if="filter.fieldtype === 'Link'"
						v-model="filterValues[filter.fieldname]"
						:items="linkOptions[filter.fieldname] || []"
						item-title="title"
						item-value="value"
						:label="__(filter.label)"
						density="compact"
						variant="outlined"
						hide-details
						clearable
						:loading="!!linkLoading[filter.fieldname]"
						class="pos-themed-input script-report-filters__field"
						@update:search="(txt) => searchLink(filter, txt)"
						@update:model-value="() => onFilterChanged(filter)"
					/>
					<v-text-field
						v-else
						v-model="filterValues[filter.fieldname]"
						:label="__(filter.label)"
						density="compact"
						variant="outlined"
						hide-details
						clearable
						class="pos-themed-input script-report-filters__field"
						@update:model-value="() => onFilterChanged(filter)"
					/>
				</template>
			</div>

			<v-alert v-if="errorMessage" type="error" density="compact" class="ma-4">
				{{ errorMessage }}
			</v-alert>

			<div v-else-if="loading && !displayRows.length" class="script-report-state">
				<v-progress-circular indeterminate color="primary" />
			</div>

			<template v-else>
				<div class="script-report-meta">
					<span>
						{{ __('Showing') }}
						{{ pageRangeLabel }}
						{{ __('of') }}
						{{ dataRows.length }}
						{{ __('row(s)') }}
					</span>
					<span v-if="hasTotalRow" class="script-report-meta__hint">
						{{ __('Total row always shown') }}
					</span>
				</div>
				<div ref="tableWrap" class="script-report-table-wrap" @click="onTableClick">
					<v-data-table
						:headers="tableHeaders"
						:items="displayRows"
						:loading="loading"
						density="compact"
						class="pos-themed-table script-report-table"
						item-value="__row_key"
						:items-per-page="-1"
						hide-default-footer
						fixed-header
						height="100%"
						hover
						:row-props="totalRowProps"
					>
						<template
							v-for="(column, colIndex) in visibleColumns"
							:key="column.fieldname"
							#[`item.${column.fieldname}`]="{ item }"
						>
							<span
								:class="[
									'script-report-cell',
									isNumeric(column) ? 'text-right d-block' : '',
									item.__is_total ? 'script-report-total-cell' : '',
								]"
								v-html="renderCell(item, column, colIndex)"
							/>
						</template>
						<template #no-data>
							<div class="text-center text-medium-emphasis py-6">
								{{ __('No data') }}
							</div>
						</template>
					</v-data-table>
				</div>
				<div v-if="dataRows.length" class="script-report-pager">
					<div class="script-report-pager__size">
						<span>{{ __('Rows per page') }}</span>
						<v-select
							v-model="itemsPerPage"
							:items="pageSizeOptions"
							density="compact"
							variant="outlined"
							hide-details
							class="script-report-pager__select"
						/>
					</div>
					<div class="script-report-pager__nav">
						<span class="script-report-pager__range">{{ pageRangeLabel }}</span>
						<v-pagination
							v-model="page"
							:length="pageCount"
							density="compact"
							:total-visible="5"
							rounded="circle"
						/>
					</div>
				</div>
			</template>
		</v-card>
	</div>
</template>

<script setup>
import { computed, markRaw, nextTick, onMounted, reactive, ref, shallowRef, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import DateFilterField from '../pos/shared/DateFilterField.vue';
import { useUIStore } from '../../stores/uiStore';
import { loadReportState, resolvePosDetailRoute, saveReportState } from '../../utils/reportDocumentLinks';

const __ = window.__ || ((text) => text);
const route = useRoute();
const router = useRouter();
const uiStore = useUIStore();

const reportName = computed(() => decodeURIComponent(String(route.params.reportName || '')));
const reportTitle = ref('');
const filterDefs = ref([]);
const filterValues = reactive({});
const linkOptions = reactive({});
const linkLoading = reactive({});
const loading = ref(false);
const errorMessage = ref('');
const allColumns = ref([]);
const rows = ref([]);
const visibleFieldnames = ref([]);
const addTotalRow = ref(false);
const applyingPeriod = ref(false);
const reportFormatter = shallowRef(null);
const tableWrap = ref(null);

// Legacy "Label:Link/Doctype:120" column strings.
const parseColumn = (column) => {
	if (typeof column !== 'string') return column || {};
	const [label, typePart = 'Data', width] = column.split(':');
	const [fieldtype, options] = typePart.split('/');
	return {
		label,
		fieldname: frappe?.scrub ? frappe.scrub(label) : label.toLowerCase().replace(/\s+/g, '_'),
		fieldtype: fieldtype || 'Data',
		options,
		width: width ? Number(width) : undefined,
	};
};
const page = ref(1);
const itemsPerPage = ref(50);
const pageSizeOptions = [10, 20, 50, 100, 200, 500];

const isMultiSelect = (filter) =>
	filter?.fieldtype === 'MultiSelectList' || filter?.fieldtype === 'Table MultiSelect';

const isNumeric = (column) =>
	['Currency', 'Float', 'Int', 'Percent'].includes(column?.fieldtype);

const normalizeOption = (row) => {
	if (row == null) return null;
	if (row === '') return { title: __('All'), value: '' };
	if (typeof row === 'string' || typeof row === 'number') {
		return { title: String(row), value: String(row) };
	}
	if (typeof row === 'object') {
		const value =
			row.value !== undefined && row.value !== null
				? row.value
				: row.name !== undefined
					? row.name
					: row.label !== undefined
						? row.label
						: '';
		const title =
			row.label !== undefined && row.label !== null
				? row.label
				: row.title || row.description || String(value);
		return { title: String(title), value };
	}
	return { title: String(row), value: String(row) };
};

const selectOptions = (filter) => {
	const raw = filter.options;
	if (Array.isArray(raw)) {
		return raw.map(normalizeOption).filter(Boolean);
	}
	const lines = String(raw || '').split('\n').map((line) => line.trim());
	return lines
		.filter((line, index) => line || index === 0)
		.map((line) => (line ? { title: line, value: line } : { title: __('All'), value: '' }));
};

const normalizeFilterValue = (filter, value) => {
	if (value == null) return isMultiSelect(filter) ? [] : null;
	if (typeof value === 'object' && !Array.isArray(value) && 'value' in value) {
		return value.value;
	}
	if (filter.fieldtype === 'Select' && typeof value === 'object') {
		const opt = normalizeOption(value);
		return opt ? opt.value : null;
	}
	return value;
};

const visibleColumns = computed(() =>
	allColumns.value.filter((column) => visibleFieldnames.value.includes(column.fieldname)),
);

const tableHeaders = computed(() =>
	visibleColumns.value.map((column) => {
		const numeric = isNumeric(column);
		const rawWidth = Number(column.width) || 0;
		// Cap wide report columns so table stays dense (ERPNext-like).
		const capped = rawWidth ? Math.min(Math.max(rawWidth, 64), numeric ? 96 : 140) : null;
		return {
			title: column.label,
			key: column.fieldname,
			align: numeric ? 'end' : 'start',
			sortable: true,
			width: capped ? `${capped}px` : undefined,
			minWidth: numeric ? '64px' : '88px',
		};
	}),
);

const mappedRows = computed(() =>
	rows.value.map((row, index) => {
		if (Array.isArray(row)) {
			const mapped = { __row_key: `r-${index}` };
			allColumns.value.forEach((column, colIndex) => {
				mapped[column.fieldname] = row[colIndex];
			});
			return mapped;
		}
		return { __row_key: `r-${index}`, ...row };
	}),
);

const hasTotalRow = computed(() => {
	if (!mappedRows.value.length) return false;
	if (addTotalRow.value) return true;
	const last = mappedRows.value[mappedRows.value.length - 1];
	return !!(last && (last.is_total_row || last.indent === -1));
});

const dataRows = computed(() => {
	if (!hasTotalRow.value) return mappedRows.value;
	return mappedRows.value.slice(0, -1);
});

const totalRow = computed(() => {
	if (!hasTotalRow.value || !mappedRows.value.length) return null;
	return {
		...mappedRows.value[mappedRows.value.length - 1],
		__is_total: true,
		__row_key: 'total-row',
	};
});

const pageCount = computed(() =>
	Math.max(1, Math.ceil(dataRows.value.length / itemsPerPage.value) || 1),
);

const pageRangeLabel = computed(() => {
	const total = dataRows.value.length;
	if (!total) return '0';
	const start = (page.value - 1) * itemsPerPage.value + 1;
	const end = Math.min(page.value * itemsPerPage.value, total);
	return `${start}-${end}`;
});

const pagedBodyRows = computed(() => {
	const start = (page.value - 1) * itemsPerPage.value;
	return dataRows.value.slice(start, start + itemsPerPage.value);
});

const displayRows = computed(() => {
	if (!mappedRows.value.length) return [];
	const pageRows = pagedBodyRows.value;
	if (totalRow.value) return [...pageRows, totalRow.value];
	return pageRows;
});

const totalRowProps = ({ item }) =>
	item?.__is_total ? { class: 'script-report-total-row' } : {};

watch(itemsPerPage, () => {
	page.value = 1;
});

watch(pageCount, (count) => {
	if (page.value > count) page.value = count;
});

const formatNumber = (value) =>
	Number(value || 0).toLocaleString('en-US', {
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
	if (column?.fieldtype === 'Percent') return `${formatNumber(value)}%`;
	if (column?.fieldtype === 'Float' || column?.fieldtype === 'Int') return formatNumber(value);
	if (column?.fieldtype === 'Check') return value ? __('Yes') : __('No');
	return value;
};

// Same column shape Frappe's query report hands to frappe.format / report formatter.
const formatterColumn = (column, colIndex) => ({
	...column,
	id: column.fieldname,
	colIndex,
});

const defaultFormatter = (value, row, column, data) => {
	if (typeof frappe?.format !== 'function') {
		return frappe?.utils?.escape_html
			? frappe.utils.escape_html(String(formatCell(value, column)))
			: String(formatCell(value, column));
	}
	return frappe.format(value, column, { for_print: false, always_show_decimals: true }, data);
};

const renderCell = (item, column, colIndex) => {
	const value = item[column.fieldname];
	const col = formatterColumn(column, colIndex);
	const data = { ...item };
	delete data.__row_key;
	delete data.__is_total;

	if (item.__is_total) {
		if (colIndex === 0 && (value == null || value === '')) {
			return `<b>${__('Total')}</b>`;
		}
		if (value == null || value === '') return '';
		// Total row: proxy first data row for currency, like Frappe.
		const proxy = dataRows.value[0] || data;
		try {
			const html = reportFormatter.value
				? reportFormatter.value(value, 0, col, { ...data, is_total_row: 1 }, (v, r, c) =>
						defaultFormatter(v, r, c, proxy),
					)
				: defaultFormatter(value, 0, col, proxy);
			return html ?? '';
		} catch (error) {
			return defaultFormatter(value, 0, col, proxy) ?? '';
		}
	}

	try {
		if (reportFormatter.value) {
			return reportFormatter.value(value, 0, col, data, defaultFormatter) ?? '';
		}
		return defaultFormatter(value, 0, col, data) ?? '';
	} catch (error) {
		return defaultFormatter(value, 0, col, data) ?? '';
	}
};

const parseLinkHref = (href) => {
	if (!href) return null;
	const match = href.match(/\/(?:app|desk)\/([^/?#]+)\/([^?#]+)/);
	if (!match) return null;
	const slug = decodeURIComponent(match[1]);
	const name = decodeURIComponent(match[2]);
	const doctype = slug
		.split('-')
		.map((part) => part.charAt(0).toUpperCase() + part.slice(1))
		.join(' ');
	return { doctype, name };
};

const rememberReportState = () => {
	const scroller = tableWrap.value?.querySelector('.v-table__wrapper');
	saveReportState({
		reportName: reportName.value,
		filters: { ...filterValues },
		hiddenColumns: allColumns.value
			.map((column) => column.fieldname)
			.filter((name) => !visibleFieldnames.value.includes(name)),
		page: page.value,
		itemsPerPage: itemsPerPage.value,
		scrollTop: scroller?.scrollTop || 0,
		scrollLeft: scroller?.scrollLeft || 0,
	});
};

const restoreReportState = async (state) => {
	itemsPerPage.value = state.itemsPerPage || itemsPerPage.value;
	await nextTick();
	page.value = Math.min(state.page || 1, pageCount.value);
	await nextTick();
	const scroller = tableWrap.value?.querySelector('.v-table__wrapper');
	if (scroller) {
		scroller.scrollTop = state.scrollTop || 0;
		scroller.scrollLeft = state.scrollLeft || 0;
	}
};

let openingLink = false;
const openLinkedDoc = async (doctype, name, href, newTab = false) => {
	if (!doctype || !name || openingLink) return;
	const deskUrl =
		href ||
		(typeof frappe?.utils?.get_form_link === 'function'
			? frappe.utils.get_form_link(doctype, name)
			: `/desk/${encodeURIComponent(frappe?.router?.slug?.(doctype) || doctype)}/${encodeURIComponent(name)}`);
	openingLink = true;
	const origin = route.fullPath;
	try {
		const posRoute = await resolvePosDetailRoute(doctype, name);
		if (newTab) {
			window.open(posRoute ? router.resolve(posRoute).href : deskUrl, '_blank', 'noopener');
			return;
		}
		if (route.fullPath !== origin) return;
		rememberReportState();
		if (posRoute) {
			await router.push(posRoute);
		} else {
			window.location.assign(deskUrl);
		}
	} finally {
		openingLink = false;
	}
};

// Same-tab navigation: the POS detail page when there is one, else the desk form.
const onTableClick = (event) => {
	const anchor = event.target?.closest?.('a');
	if (!anchor || !event.currentTarget.contains(anchor)) return;
	if (anchor.getAttribute('onclick')) return;
	const href = anchor.getAttribute('href');
	let doctype = anchor.dataset?.doctype;
	let name = anchor.dataset?.name || anchor.dataset?.value;
	if (!doctype || !name) {
		const parsed = parseLinkHref(href);
		if (!parsed) return;
		doctype = parsed.doctype;
		name = parsed.name;
	}
	event.preventDefault();
	event.stopPropagation();
	const deskHref = href && /\/(?:app|desk)\//.test(href) ? href : null;
	openLinkedDoc(doctype, name, deskHref, event.ctrlKey || event.metaKey);
};

const currentFilters = () => {
	const filters = {};
	filterDefs.value.forEach((filter) => {
		let value = normalizeFilterValue(filter, filterValues[filter.fieldname]);
		if (value === null || value === undefined || value === '') return;
		if (Array.isArray(value) && !value.length) return;
		filters[filter.fieldname] = value;
	});
	return filters;
};

const ensureQueryReportStub = () => {
	if (!window.frappe) return;
	frappe.query_reports = frappe.query_reports || {};
	frappe.query_report = frappe.query_report || {};
	frappe.query_report.get_filter_value = (fieldname) =>
		normalizeFilterValue(
			filterDefs.value.find((filter) => filter.fieldname === fieldname) || {},
			filterValues[fieldname],
		);
	frappe.query_report.set_filter_value = (fieldnameOrMap, value) => {
		if (typeof fieldnameOrMap === 'object' && fieldnameOrMap !== null) {
			Object.entries(fieldnameOrMap).forEach(([key, val]) => {
				filterValues[key] = val;
			});
			return;
		}
		filterValues[fieldnameOrMap] = value;
	};
	frappe.query_report.refresh = () => runReport();
};

const reportBridge = () => ({
	get_filter_value: (fieldname) => frappe.query_report.get_filter_value(fieldname),
	set_filter_value: (fieldnameOrMap, value) =>
		frappe.query_report.set_filter_value(fieldnameOrMap, value),
	refresh: () => runReport(),
	get _applying_period() {
		return applyingPeriod.value;
	},
	set _applying_period(val) {
		applyingPeriod.value = !!val;
	},
});

const defaultForFilter = (filter) => {
	let value = filter.default;
	if (value != null && value !== '') {
		return normalizeFilterValue(filter, value);
	}
	if (filter.fieldname === 'company') {
		return uiStore.posProfile?.company || frappe?.defaults?.get_user_default?.('Company') || null;
	}
	if (filter.fieldtype === 'Check') return 0;
	if (isMultiSelect(filter)) return [];
	if (filter.fieldtype === 'Select') {
		const first = selectOptions(filter)[0];
		return first ? first.value : null;
	}
	return null;
};

const onFilterChanged = (filter) => {
	ensureQueryReportStub();
	if (typeof filter.on_change === 'function') {
		try {
			filter.on_change(reportBridge());
		} catch (error) {
			console.warn('Filter on_change failed', filter.fieldname, error);
		}
	}
};

const loadReportDefinition = async (saved = null) => {
	ensureQueryReportStub();
	reportTitle.value = reportName.value;
	const { message } = await frappe.call({
		method: 'frappe.desk.query_report.get_script',
		args: { report_name: reportName.value },
	});

	if (message?.script) {
		frappe.dom?.eval ? frappe.dom.eval(message.script) : eval(message.script);
	}

	const reportConfig = frappe.query_reports?.[reportName.value] || {};
	if (reportConfig.pos_title) reportTitle.value = reportConfig.pos_title;
	reportFormatter.value =
		typeof reportConfig.formatter === 'function' ? markRaw(reportConfig.formatter) : null;
	const filters = (reportConfig.filters || message?.filters || []).map((filter) => ({ ...filter }));
	filterDefs.value = filters;

	for (const key of Object.keys(filterValues)) delete filterValues[key];
	filters.forEach((filter) => {
		filterValues[filter.fieldname] = defaultForFilter(filter);
	});

	await Promise.all(
		filters
			.filter((filter) => filter.fieldtype === 'Link' || isMultiSelect(filter))
			.map((filter) => searchLink(filter, '')),
	);

	// Apply period defaults (Expense Report etc.) after filter values exist.
	const periodFilter = filters.find((filter) => filter.fieldname === 'period' && filter.on_change);
	if (periodFilter) onFilterChanged(periodFilter);

	if (saved?.filters) {
		filters.forEach((filter) => {
			if (filter.fieldname in saved.filters) {
				filterValues[filter.fieldname] = saved.filters[filter.fieldname];
			}
		});
	}
};

const searchLink = async (filter, txt = '') => {
	const fieldname = filter.fieldname;
	linkLoading[fieldname] = true;
	try {
		let options = [];
		if (typeof filter.get_data === 'function') {
			ensureQueryReportStub();
			const result = await filter.get_data(txt || '');
			options = (result || []).map(normalizeOption).filter((row) => row && row.value !== '');
		} else if (filter.options) {
			const result = await frappe.db.get_link_options(filter.options, txt || '');
			options = (result || []).map(normalizeOption).filter((row) => row && row.value !== '');
		}
		linkOptions[fieldname] = options;
	} catch (error) {
		console.warn('Link search failed', fieldname, error);
		linkOptions[fieldname] = linkOptions[fieldname] || [];
	} finally {
		linkLoading[fieldname] = false;
	}
};

const runReport = async (saved = null) => {
	loading.value = true;
	errorMessage.value = '';
	try {
		const filters = currentFilters();
		const { message } = await frappe.call({
			method: 'frappe.desk.query_report.run',
			args: {
				report_name: reportName.value,
				filters,
				ignore_prepared_report: 1,
				are_default_filters: 0,
			},
		});

		const columns = (message?.columns || []).map((raw, index) => {
			const column = parseColumn(raw);
			return {
				...column,
				label: column.label || column.fieldname || `col_${index}`,
				fieldname: column.fieldname || column.field || `col_${index}`,
				fieldtype: column.fieldtype || 'Data',
				width: column.width,
			};
		});
		// Keep user-hidden columns hidden; columns new to this run start visible.
		const hidden = new Set([
			...(saved?.hiddenColumns || []),
			...allColumns.value
				.map((column) => column.fieldname)
				.filter((name) => !visibleFieldnames.value.includes(name)),
		]);
		allColumns.value = columns;
		addTotalRow.value = !!(message?.add_total_row || message?.raw_data?.add_total_row);
		if (!visibleFieldnames.value.length && !saved?.hiddenColumns?.length) {
			visibleFieldnames.value = columns.map((column) => column.fieldname);
		} else {
			visibleFieldnames.value = columns
				.map((column) => column.fieldname)
				.filter((name) => !hidden.has(name));
			if (!visibleFieldnames.value.length) {
				visibleFieldnames.value = columns.map((column) => column.fieldname);
			}
		}
		rows.value = message?.result || [];
		page.value = 1;
	} catch (error) {
		errorMessage.value = error?.message || __('Failed to load report.');
		allColumns.value = [];
		rows.value = [];
	} finally {
		loading.value = false;
	}
};

const showAllColumns = () => {
	visibleFieldnames.value = allColumns.value.map((column) => column.fieldname);
};

const hideAllColumns = () => {
	visibleFieldnames.value = [];
};

const appliedFiltersForExport = (filters) => {
	const applied = {};
	Object.entries(filters || {}).forEach(([key, value]) => {
		const filter = filterDefs.value.find((row) => row.fieldname === key);
		const label = filter?.label || key;
		if (filter?.fieldtype === 'Check') {
			applied[label] = Number(value) ? __('Yes') : __('No');
			return;
		}
		applied[label] = value;
	});
	return applied;
};

const filtersHtmlForPrint = (filters) => {
	const applied = appliedFiltersForExport(filters);
	const entries = Object.entries(applied);
	if (!entries.length) return '';
	return `<h5>${entries
		.map(
			([label, value]) =>
				`${frappe.utils.escape_html(String(label))}: ${frappe.utils.escape_html(String(value))}`,
		)
		.join(' | ')}</h5>`;
};

const printColumns = () =>
	visibleColumns.value.map((column, index) => ({
		label: column.label,
		id: column.fieldname,
		_id: column.fieldname,
		_index: index,
		fieldname: column.fieldname,
		fieldtype: column.fieldtype || 'Data',
		name: column.label,
		width: Number(column.width) || (isNumeric(column) ? 90 : 120),
		docfield: {
			fieldname: column.fieldname,
			fieldtype: column.fieldtype || 'Data',
			label: column.label,
		},
	}));

const allPrintRows = () => {
	const body = dataRows.value.map((row, index) => {
		const out = { ...row, _index: index };
		delete out.__row_key;
		delete out.__is_total;
		return out;
	});
	if (!totalRow.value) return body;
	const total = {
		...totalRow.value,
		is_total_row: 1,
		bold: 1,
		_index: body.length,
	};
	delete total.__row_key;
	delete total.__is_total;
	return [...body, total];
};

const buildPrintHtml = (printSettings = {}) => {
	const cols = printColumns();
	const filters = currentFilters();
	const subtitle = printSettings.include_filters ? filtersHtmlForPrint(filters) : '';
	const head = cols
		.map((column) => `<th>${frappe.utils.escape_html(column.label)}</th>`)
		.join('');
	const body = allPrintRows()
		.map((row, rowIndex) => {
			const cells = cols
				.map((column, colIndex) => {
					if (row.is_total_row && colIndex === 0) {
						return `<td style="font-weight:700">${__('Total')}</td>`;
					}
					const raw = formatCell(row[column.fieldname], column);
					const align = isNumeric(column) ? 'right' : 'left';
					const weight = row.is_total_row ? 'font-weight:700;' : '';
					return `<td style="text-align:${align};${weight}">${frappe.utils.escape_html(
						String(raw),
					)}</td>`;
				})
				.join('');
			return `<tr><td>${rowIndex + 1}</td>${cells}</tr>`;
		})
		.join('');
	// Self-contained HTML — wkhtmltopdf cannot resolve desk host CSS/assets.
	return `<!doctype html><html><head><meta charset="utf-8"/>
		<title>${frappe.utils.escape_html(reportTitle.value || reportName.value)}</title>
		<style>
			body{font-family:Arial,Helvetica,sans-serif;font-size:11px;color:#111;margin:16px}
			h2{font-size:16px;margin:0 0 8px;text-align:center}
			h5{font-size:11px;margin:0 0 10px;font-weight:500;text-align:center}
			table{border-collapse:collapse;width:100%}
			th,td{border:1px solid #c9c9c9;padding:3px 5px;white-space:nowrap}
			th{background:#0b3d91;color:#fff;font-weight:600}
			tr:nth-child(even) td{background:#f5f8ff}
		</style></head><body>
		<h2>${frappe.utils.escape_html(reportTitle.value || reportName.value)}</h2>
		${subtitle || ''}
		<table><thead><tr><th>#</th>${head}</tr></thead><tbody>${body}</tbody></table>
		</body></html>`;
};

const exportFile = (fileFormat) => {
	if (!dataRows.value.length && !totalRow.value) {
		frappe?.msgprint?.(__('No data to export'));
		return;
	}
	const filters = currentFilters();
	const args = {
		cmd: 'frappe.desk.query_report.export_query',
		report_name: reportName.value,
		file_format_type: fileFormat,
		filters,
		applied_filters: appliedFiltersForExport(filters),
		// Must stay empty — ERPNext custom_columns are add-on cols with insert_after_index
		custom_columns: [],
		visible_idx: [],
		ignore_visible_idx: 1,
		include_filters: 1,
		csv_delimiter: ',',
		csv_quoting: 1,
		csv_decimal_sep: '.',
	};
	try {
		frappe.call?.({
			method: 'frappe.core.doctype.access_log.access_log.make_access_log',
			args: {
				doctype: '',
				report_name: reportName.value,
				filters,
				file_type: fileFormat,
				method: 'Export',
			},
		});
	} catch (error) {
		console.warn('Access log failed', error);
	}
	const post = window.open_url_post || open_url_post;
	if (typeof post === 'function' && frappe?.request?.url) {
		post(frappe.request.url, args);
		return;
	}
	frappe?.msgprint?.(__('Export helper unavailable. Reload desk and try again.'));
};

const doPrintWithSettings = (printSettings) => {
	const filters = currentFilters();
	const landscape = (printSettings?.orientation || 'Landscape') === 'Landscape';
	const subtitle = printSettings?.include_filters ? filtersHtmlForPrint(filters) : '';
	if (typeof frappe?.render_grid === 'function') {
		frappe.render_grid({
			title: reportTitle.value || reportName.value,
			subtitle,
			columns: printColumns(),
			data: allPrintRows(),
			print_settings: printSettings || { orientation: 'Landscape' },
			landscape,
			can_use_smaller_font: 1,
		});
		return;
	}
	const html = buildPrintHtml(printSettings || { orientation: 'Landscape' });
	const win = window.open('', '_blank');
	if (!win) {
		frappe?.msgprint?.(__('Please enable pop-ups to print'));
		return;
	}
	win.document.write(html);
	win.document.close();
	win.focus();
};

const doPdfWithSettings = (printSettings) => {
	const orientation = printSettings?.orientation || 'Landscape';
	const filename = `${reportName.value}.pdf`;
	const html = buildPrintHtml({
		...(printSettings || {}),
		orientation,
		include_filters: printSettings?.include_filters ?? 1,
	});

	if (typeof frappe?.render_pdf === 'function') {
		frappe.show_alert?.({ message: __('Generating PDF...'), indicator: 'blue' }, 5);
		frappe.render_pdf(html, { orientation, report_name: filename });
		return;
	}

	// Fallback: open print HTML — browser "Save as PDF"
	const win = window.open('', '_blank');
	if (!win) {
		frappe?.msgprint?.(__('Please enable pop-ups to download PDF'));
		return;
	}
	win.document.write(html);
	win.document.close();
	win.focus();
	setTimeout(() => win.print(), 250);
};

const printReport = () => {
	if (!dataRows.value.length && !totalRow.value) {
		frappe?.msgprint?.(__('No data to print'));
		return;
	}
	ensureQueryReportStub();
	frappe.query_report.report_name = reportName.value;
	if (typeof frappe?.ui?.get_print_settings === 'function') {
		frappe.ui.get_print_settings(
			false,
			(printSettings) => doPrintWithSettings(printSettings),
			null,
			false,
			true,
			__(reportName.value),
		);
		return;
	}
	doPrintWithSettings({ orientation: 'Landscape', include_filters: 1 });
};

const pdfReport = () => {
	if (!dataRows.value.length && !totalRow.value) {
		frappe?.msgprint?.(__('No data to export'));
		return;
	}
	ensureQueryReportStub();
	frappe.query_report.report_name = reportName.value;
	if (typeof frappe?.ui?.get_print_settings === 'function') {
		frappe.ui.get_print_settings(
			true,
			(printSettings) => doPdfWithSettings(printSettings),
			null,
			false,
			true,
			__(reportName.value),
		);
		return;
	}
	doPdfWithSettings({ orientation: 'Landscape', include_filters: 1 });
};

const goBack = () => {
	router.back();
};

watch(reportName, async (name) => {
	if (!name) return;
	visibleFieldnames.value = [];
	await loadReportDefinition();
	await runReport();
});

onMounted(async () => {
	if (!reportName.value) {
		errorMessage.value = __('Report not found.');
		return;
	}
	try {
		const saved = loadReportState(reportName.value);
		await loadReportDefinition(saved);
		await runReport(saved);
		if (saved) await restoreReportState(saved);
	} catch (error) {
		errorMessage.value = error?.message || __('Failed to load report definition.');
	}
});
</script>

<style scoped>
@import '../pos/invoice-shared-styles.css';

.script-report-page {
	height: 100%;
	overflow: hidden;
}

.script-report-card {
	display: flex;
	flex-direction: column;
	height: 100%;
	min-height: 0;
	overflow: hidden;
}

.pos-list-header__subtitle {
	margin: 4px 0 0;
	font-size: 0.8rem;
	color: var(--pos-text-secondary, #666);
}

.script-report-filters {
	display: grid;
	grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
	gap: 10px 12px;
	align-items: end;
	padding: 4px 16px 12px;
	border-bottom: 1px solid var(--pos-border, rgba(0, 0, 0, 0.08));
}

.script-report-filters__field {
	min-width: 0;
	width: 100%;
}

.script-report-filters__wide {
	grid-column: span 2;
}

@media (max-width: 900px) {
	.script-report-filters__wide {
		grid-column: span 1;
	}
	.pos-list-header {
		flex-direction: column;
		align-items: stretch;
		gap: 8px;
	}
	.pos-list-header__actions {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
	}
}

.script-report-filters__check-wrap {
	display: flex;
	align-items: center;
	min-height: 40px;
	padding-inline: 4px;
}

.script-report-meta {
	display: flex;
	justify-content: space-between;
	gap: 12px;
	padding: 8px 16px 4px;
	font-size: 0.8rem;
	color: var(--pos-text-secondary, #666);
}

.script-report-meta__hint {
	font-weight: 600;
}

.script-report-state {
	display: flex;
	justify-content: center;
	padding: 48px 0;
}

.script-report-table-wrap {
	flex: 1 1 auto;
	min-height: 0;
	overflow: hidden;
	padding: 0 8px 0;
}

.script-report-table {
	width: max-content;
	min-width: 100%;
	height: 100%;
}

.script-report-table :deep(.v-table__wrapper) {
	overflow: auto !important;
	max-height: 100%;
}

.script-report-table :deep(table) {
	table-layout: auto;
	border-collapse: collapse;
}

.script-report-table :deep(thead th),
.script-report-table :deep(tbody td) {
	padding: 4px 6px !important;
	white-space: nowrap;
	vertical-align: middle;
	line-height: 1.25;
}

.script-report-table :deep(thead th) {
	position: sticky;
	top: 0;
	z-index: 2;
	background: var(--pos-surface, #fff);
	font-size: 0.75rem;
	font-weight: 600;
}

.script-report-table :deep(tbody td) {
	font-size: 0.8rem;
}

.script-report-table :deep(tbody tr.script-report-total-row) {
	position: sticky;
	bottom: 0;
	z-index: 1;
	background: var(--pos-surface-muted, #f3f6fb);
}

.script-report-table :deep(tbody tr.script-report-total-row td) {
	border-top: 2px solid var(--pos-border, rgba(0, 0, 0, 0.16));
}

.script-report-total-cell {
	font-weight: 700;
}

.script-report-cell :deep(a) {
	color: rgb(var(--v-theme-primary));
	text-decoration: none;
	font-weight: 500;
	cursor: pointer;
}

.script-report-cell :deep(a:hover) {
	text-decoration: underline;
}

.script-report-pager {
	display: flex;
	flex-wrap: wrap;
	align-items: center;
	justify-content: space-between;
	gap: 8px 16px;
	padding: 8px 12px 10px;
	border-top: 1px solid var(--pos-border, rgba(0, 0, 0, 0.08));
	background: var(--pos-surface, #fff);
}

.script-report-pager__size {
	display: flex;
	align-items: center;
	gap: 8px;
	font-size: 0.8rem;
	color: var(--pos-text-secondary, #666);
}

.script-report-pager__select {
	width: 88px;
	flex: 0 0 auto;
}

.script-report-pager__nav {
	display: flex;
	align-items: center;
	gap: 8px;
}

.script-report-pager__range {
	font-size: 0.8rem;
	color: var(--pos-text-secondary, #666);
	white-space: nowrap;
}
</style>
