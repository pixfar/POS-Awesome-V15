<template>
	<div class="pa-0 h-100 invoice-shell txn-shell">
		<v-row class="h-100 ma-0">
			<v-col cols="12" class="h-100 pa-0">
				<v-card class="h-100 d-flex flex-column pos-themed-card purchase-invoice-card" flat>
					<v-card-text class="flex-grow-1 overflow-y-auto pa-3 pa-md-4">
						<div class="invoice-sections">
							<v-btn-toggle v-model="planMode" mandatory density="compact" color="primary" class="mb-2">
								<v-btn value="manufacture" class="text-none">{{ __("Manufacture") }}</v-btn>
								<v-btn value="break" class="text-none">{{ __("Break Item") }}</v-btn>
							</v-btn-toggle>
							<div class="invoice-top-grid purchase-top-grid">
								<v-card flat class="invoice-section-card pos-themed-card">
									<div class="invoice-section-heading">
										<h3 class="invoice-section-heading__title">
											{{ __("Warehouse Details") }}
										</h3>
									</div>
									<div class="sale-options-body">
										<v-autocomplete
											v-model="sourceWarehouse"
											:items="warehouseOptions"
											item-title="warehouse_name"
											item-value="name"
											:label="__('Source Warehouse (optional)')"
											density="compact"
											variant="outlined"
											color="primary"
											hide-details
											clearable
											:loading="warehouseLoading"
											class="pos-themed-input mb-2"
										/>
										<v-autocomplete
											v-model="targetWarehouse"
											:items="warehouseOptions"
											item-title="warehouse_name"
											item-value="name"
											:label="__('Target Warehouse')"
											density="compact"
											variant="outlined"
											color="primary"
											hide-details
											:loading="warehouseLoading"
											class="pos-themed-input"
										/>
									</div>
								</v-card>

								<v-card flat class="invoice-section-card pos-themed-card outstanding-panel">
									<div class="outstanding-panel__inner">
										<div class="outstanding-panel__label">{{ __("Total Qty") }}</div>
										<div class="outstanding-panel__amount outstanding-panel__amount--clear">
											{{ totalQty }}
										</div>
										<div class="text-caption text-medium-emphasis">
											{{ planItems.length }}
											{{ planItems.length === 1 ? __("item") : __("items") }}
										</div>
									</div>
								</v-card>

								<v-card flat class="invoice-section-card pos-themed-card sale-options-card">
									<div class="invoice-section-heading">
										<h3 class="invoice-section-heading__title">
											{{ __("Production Plan Date") }}
										</h3>
									</div>
									<div class="sale-options-body">
										<VueDatePicker
											v-model="requiredDateDisplay"
											model-type="format"
											format="dd-MM-yyyy"
											auto-apply
											teleport
											:placeholder="__('Production Plan Date')"
											class="sleek-field pos-themed-input"
										/>
									</div>
								</v-card>
							</div>

							<v-card flat class="invoice-section-card invoice-items-card pos-themed-card">
								<div class="invoice-section-heading">
									<h3 class="invoice-section-heading__title">
										{{ planMode === "break" ? __("Break Into") : __("Production Items") }}
									</h3>
									<p class="text-caption text-medium-emphasis mb-0">
										<template v-if="planMode === 'break'">
											{{ __("Pick the bulk item, then set how many of each cut item to produce. Source qty is checked against the cut BOMs.") }}
										</template>
										<template v-else>
											{{ __("Only items with an active default BOM can be planned for production") }}
											{{ __("Only one item can be planned per production plan.") }}
										</template>
									</p>
									<div v-if="planMode === 'break'" class="purchase-search-toolbar">
										<v-autocomplete
											v-model="breakSource"
											v-model:search="breakSourceQuery"
											:items="breakSourceResults"
											:loading="breakSourceLoading"
											item-title="item_name"
											item-value="item_code"
											return-object
											:label="__('Bulk item')"
											:custom-filter="() => true"
											density="compact"
											variant="outlined"
											hide-details
											clearable
											class="pos-themed-input mb-2"
											@update:search="searchBreakSource"
											@update:model-value="onBreakSourcePicked"
										/>
										<v-text-field
											:model-value="breakSourceNeeded"
											type="number"
											:label="__('Qty need')"
											:suffix="breakSource?.stock_uom || ''"
											density="compact"
											variant="outlined"
											hide-details
											readonly
											class="pos-themed-input mb-2"
										/>
										<div class="text-caption text-medium-emphasis mb-2">
											{{ __("Bulk needed") }}: {{ breakSourceNeeded }}
											{{ breakSource?.stock_uom || "" }}
										</div>
									</div>
								</div>
								<div class="purchase-search-toolbar">
									<v-autocomplete
										v-model:search="itemSearchQuery"
										:model-value="selectedSearchItemCode"
										:items="planMode === 'break' ? breakSearchResults : itemSearchResults"
										:loading="itemSearchLoading"
										:disabled="hasReachedItemLimit"
										item-title="item_name"
										item-value="bom_no"
										:label="__('Search by item code, name or BOM ID')"
										:placeholder="
											hasReachedItemLimit
												? __('Remove the current item to add a different one')
												: __('Browse below or type to search')
										"
										:custom-filter="() => true"
										prepend-inner-icon="mdi-magnify"
										variant="solo"
										density="compact"
										color="primary"
										hide-details
										clearable
										class="pos-themed-input purchase-item-search"
										:no-data-text="__('No manufacturable items found')"
										@update:search="handleItemSearchUpdate"
										@update:model-value="handleSearchItemPicked"
									>
										<template v-if="pos_profile.posa_enable_camera_scanning" #append-inner>
											<v-btn
												icon="mdi-camera"
												size="small"
												color="primary"
												variant="text"
												:disabled="hasReachedItemLimit"
												@click.stop="startCameraScan"
												:title="__('Scan with Camera')"
												:aria-label="__('Scan with Camera')"
											/>
										</template>
										<template #item="{ props: itemProps, item }">
											<v-list-item v-bind="itemProps" :title="undefined">
												<v-list-item-title class="purchase-item-option__title">
													{{ item.raw.item_name }}
												</v-list-item-title>
												<v-list-item-subtitle class="purchase-item-option__meta">
													<span class="purchase-item-option__code">{{ item.raw.item_code }}</span>
													<span class="purchase-item-option__stock">
														{{ __("UOM") }}: {{ item.raw.stock_uom || "" }}
													</span>
													<span v-if="item.raw.bom_no" class="purchase-item-option__bom">
														{{ __("BOM") }}: {{ item.raw.bom_no }}
													</span>
												</v-list-item-subtitle>
											</v-list-item>
										</template>
									</v-autocomplete>
								</div>
								<ProductionPlanItemsTable
									:items="planItems"
									@update-qty="({ item, value }) => updateItemQty(item, value)"
									@remove-item="removeItem"
								/>
							</v-card>

							<v-card flat class="invoice-section-card invoice-items-card pos-themed-card">
								<div class="invoice-section-heading d-flex align-center justify-space-between flex-wrap ga-2">
									<div>
										<h3 class="invoice-section-heading__title">
											{{ __("Raw Materials Required") }}
											<v-chip
												v-if="rawMaterialsEdited"
												size="x-small"
												color="warning"
												variant="tonal"
												class="ml-2"
											>
												{{ __("Edited") }}
											</v-chip>
										</h3>
										<p class="text-caption text-medium-emphasis mb-0">
											{{ __("Loaded from the BOM. Change a quantity, remove or add a raw material for this plan only - the BOM itself is not changed.") }}
										</p>
									</div>
									<v-btn
										v-if="rawMaterialsEdited"
										size="small"
										variant="tonal"
										color="primary"
										prepend-icon="mdi-restore"
										class="text-none"
										@click="resetRawMaterials"
									>
										{{ __("Reset to BOM") }}
									</v-btn>
								</div>
								<div v-if="planItems.length" class="purchase-search-toolbar">
									<v-autocomplete
										v-model:search="rawSearchQuery"
										:model-value="null"
										:items="rawSearchResults"
										:loading="rawSearchLoading"
										item-title="item_name"
										item-value="item_code"
										return-object
										:label="__('Add raw material')"
										:custom-filter="() => true"
										:no-data-text="__('Type at least 2 characters')"
										prepend-inner-icon="mdi-plus"
										variant="solo"
										density="compact"
										hide-details
										class="pos-themed-input"
										@update:search="handleRawSearchUpdate"
										@update:model-value="addRawMaterial"
									>
										<template #item="{ props: itemProps, item }">
											<v-list-item v-bind="itemProps" :title="undefined">
												<v-list-item-title>{{ item.raw.item_name }}</v-list-item-title>
												<v-list-item-subtitle>
													{{ item.raw.item_code }} · {{ item.raw.stock_uom }}
												</v-list-item-subtitle>
											</v-list-item>
										</template>
									</v-autocomplete>
								</div>
								<v-table v-if="rawMaterials.length" density="compact" class="pos-themed-table">
									<thead>
										<tr>
											<th>{{ __("Raw Material") }}</th>
											<th class="text-center">{{ __("BOM Qty") }}</th>
											<th class="text-center" style="width: 160px">{{ __("Qty") }}</th>
											<th class="text-center">{{ __("UOM") }}</th>
											<th class="text-center" style="width: 48px"></th>
										</tr>
									</thead>
									<tbody>
										<tr
											v-for="(rm, index) in rawMaterials"
											:key="rm.item_code"
											:class="{ 'raw-material-row--changed': isRawMaterialChanged(rm) }"
										>
											<td>
												<div class="font-weight-medium">
													{{ rm.item_name }}
													<v-chip
														v-if="rm.bom_qty === null"
														size="x-small"
														color="success"
														variant="tonal"
														class="ml-1"
													>
														{{ __("Added") }}
													</v-chip>
												</div>
												<div class="text-caption text-medium-emphasis">{{ rm.item_code }}</div>
											</td>
											<td class="text-center text-medium-emphasis">
												{{ rm.bom_qty === null ? "—" : formatFloat(rm.bom_qty) }}
											</td>
											<td>
												<v-text-field
													:model-value="rm.qty"
													type="number"
													min="0"
													density="compact"
													variant="outlined"
													hide-details
													class="pos-themed-input raw-material-qty"
													@update:model-value="(value) => updateRawMaterialQty(rm, value)"
												/>
											</td>
											<td class="text-center text-caption">{{ rm.uom }}</td>
											<td class="text-center">
												<v-btn
													icon="mdi-delete-outline"
													size="small"
													variant="text"
													color="error"
													:title="__('Remove')"
													@click="removeRawMaterial(index)"
												/>
											</td>
										</tr>
									</tbody>
								</v-table>
								<div
									v-if="removedBomMaterials.length"
									class="text-caption text-medium-emphasis px-3 py-2"
								>
									{{ __("Removed from BOM") }}: {{ removedBomMaterials.join(", ") }}
								</div>
								<div v-if="!rawMaterials.length" class="text-center text-medium-emphasis py-4">
									{{
										rawMaterialsLoading
											? __("Calculating raw materials...")
											: planItems.length
												? __("No raw materials - add at least one")
												: __("Add production items to see required raw materials")
									}}
								</div>
							</v-card>

							<v-alert v-if="errorMessage" type="error" density="compact">
								{{ errorMessage }}
							</v-alert>
						</div>
					</v-card-text>

					<CameraScanner
						v-if="pos_profile.posa_enable_camera_scanning"
						ref="cameraScanner"
						:scan-type="pos_profile.posa_camera_scan_type || 'Both'"
						@barcode-scanned="onBarcodeScanned"
					/>

					<div class="purchase-bottom-bar">
						<div class="purchase-bottom-bar__summary">
							<span class="purchase-bottom-bar__label">{{ __("Total Qty") }}</span>
							<strong class="purchase-bottom-bar__amount">{{ totalQty }}</strong>
							<span class="purchase-bottom-bar__meta">
								{{ planItems.length }}
								{{ planItems.length === 1 ? __("item") : __("items") }}
							</span>
						</div>
						<v-btn
							:loading="submitLoading"
							:disabled="submitLoading || !planItems.length"
							size="large"
							color="primary"
							class="text-none purchase-pay-btn"
							prepend-icon="mdi-send"
							@click="submitPlan"
						>
							{{ __("Create Plan") }}
						</v-btn>
					</div>
				</v-card>
			</v-col>
		</v-row>
	</div>
</template>

<script>
import { useMobileErrorToast } from '../../../composables/core/useMobileErrorToast';
import { ref, reactive, computed, onMounted, watch } from 'vue';
import { useRouter } from 'vue-router';
import VueDatePicker from '@vuepic/vue-datepicker';
import format from '../../../format';
import { useUIStore } from '../../../stores/uiStore.js';
import { useToastStore } from '../../../stores/toastStore';
import ProductionPlanItemsTable from './ProductionPlanItemsTable.vue';
import CameraScanner from '../items/CameraScanner.vue';
import { normalizeDateForBackend } from '../../../format';

const getTodayDate = () =>
	frappe?.datetime?.nowdate?.() || new Date().toISOString().slice(0, 10);

export default {
	name: 'ProductionPlanNew',
	mixins: [format],
	components: {
		ProductionPlanItemsTable,
		VueDatePicker,
		CameraScanner,
	},
	setup() {
		const router = useRouter();
		const uiStore = useUIStore();
		const toastStore = useToastStore();
		const pos_profile = ref(uiStore.posProfile || {});
		const requiredDate = ref(getTodayDate());
		const warehouseOptions = ref([]);
		const warehouseLoading = ref(false);
		const sourceWarehouse = ref(null);
		const targetWarehouse = ref(null);
		const planItems = ref([]);
		const submitLoading = ref(false);
		const errorMessage = ref('');

		const itemSearchQuery = ref('');
		const selectedSearchItemCode = ref(null);
		const itemSearchResults = ref([]);
		const itemSearchLoading = ref(false);
		const defaultItemResults = ref([]);
		let itemSearchTimeout = null;

		const totalQty = computed(() =>
			planItems.value.reduce((sum, row) => sum + Number(row.qty || 0), 0),
		);

		const planMode = ref('manufacture');
		const breakSource = ref(null);
		const breakSourceQuery = ref('');
		const breakSourceResults = ref([]);
		const breakSourceLoading = ref(false);
		const breakSourceQty = ref(0);
		const breakOutputs = ref([]);
		let breakSourceTimeout = null;

		const hasReachedItemLimit = computed(() =>
			planMode.value === 'break' ? !breakSource.value : planItems.value.length >= 1,
		);

		const breakSourceNeeded = computed(() =>
			planItems.value.reduce((sum, row) => {
				const bomQty = Number(row.bom_qty) || 1;
				return sum + (Number(row.source_qty) || 0) * (Number(row.qty) || 0) / bomQty;
			}, 0),
		);

		const searchBreakSource = (term) => {
			clearTimeout(breakSourceTimeout);
			breakSourceTimeout = setTimeout(async () => {
				breakSourceLoading.value = true;
				try {
					const { message } = await frappe.call({
						method: 'posawesome.posawesome.api.boms.search_bom_items',
						args: { search_text: term || '', limit: 20, stock_items_only: 1 },
					});
					breakSourceResults.value = message || [];
				} catch (e) {
					breakSourceResults.value = [];
				} finally {
					breakSourceLoading.value = false;
				}
			}, 250);
		};

		const onBreakSourcePicked = async (value) => {
			const item = typeof value === 'string'
				? breakSourceResults.value.find((row) => row.item_code === value)
				: value;
			breakSource.value = item || null;
			planItems.value = [];
			breakOutputs.value = [];
			if (!item?.item_code) return;
			try {
				const { message } = await frappe.call({
					method: 'posawesome.posawesome.api.boms.get_split_outputs',
					args: { source_item: item.item_code },
				});
				breakOutputs.value = message || [];
				if (!breakOutputs.value.length) {
					toastStore.show({
						title: __('No break BOMs for this item. Create them on the BOM page first.'),
						color: 'warning',
					});
				}
			} catch (e) {
				toastStore.show({ title: e?.message || __('Failed to load cut items'), color: 'error' });
			}
		};

		watch(planMode, () => {
			planItems.value = [];
			breakSource.value = null;
			breakOutputs.value = [];
		});

		const requiredDateDisplay = computed({
			get: () => {
				const parts = String(requiredDate.value || '').split('-');
				return parts.length === 3
					? `${parts[2]}-${parts[1]}-${parts[0]}`
					: requiredDate.value;
			},
			set: (v) => {
				requiredDate.value = normalizeDateForBackend(v) || getTodayDate();
			},
		});

		const loadDefaultManufacturingWarehouse = async () => {
			try {
				const { message } = await frappe.call({
					method: 'posawesome.posawesome.api.production_plans.get_default_fg_warehouse',
				});
				if (message?.name) {
					sourceWarehouse.value = message.name;
					targetWarehouse.value = message.name;
				}
			} catch (e) {
				console.error('Failed to load default Finished Goods Warehouse', e);
			}
		};

		const loadWarehouses = async () => {
			warehouseLoading.value = true;
			try {
				const { message } = await frappe.call({
					method: 'frappe.client.get_list',
					args: {
						doctype: 'Warehouse',
						fields: ['name', 'warehouse_name'],
						filters: { is_group: 0, disabled: 0 },
						limit_page_length: 200,
					},
				});
				warehouseOptions.value = message || [];
			} catch (e) {
				console.error('Failed to load warehouses', e);
			} finally {
				warehouseLoading.value = false;
			}
		};

		const loadDefaultManufacturableItems = async () => {
			try {
				const { message } = await frappe.call({
					method: 'posawesome.posawesome.api.production_plans.search_manufacturable_items',
					args: { limit: 20 },
				});
				defaultItemResults.value = message || [];
				if (!itemSearchQuery.value || itemSearchQuery.value.trim().length < 2) {
					itemSearchResults.value = [];
				}
			} catch (e) {
				console.error('Failed to load default manufacturable items', e);
			}
		};

		const breakSearchResults = computed(() => {
			const term = String(itemSearchQuery.value || '').trim().toLowerCase();
			if (term.length < 2) return [];
			return breakOutputs.value.filter((row) =>
				`${row.item_code} ${row.item_name} ${row.bom_no}`.toLowerCase().includes(term),
			);
		});

		const handleItemSearchUpdate = (term) => {
			if (planMode.value === 'break') return;
			if (itemSearchTimeout) clearTimeout(itemSearchTimeout);
			if (!term || term.trim().length < 2) {
				itemSearchResults.value = [];
				return;
			}
			itemSearchTimeout = setTimeout(async () => {
				itemSearchLoading.value = true;
				try {
					const { message } = await frappe.call({
						method: 'posawesome.posawesome.api.production_plans.search_manufacturable_items',
						args: { search_text: term.trim(), limit: 20 },
					});
					itemSearchResults.value = message || [];
				} catch {
					itemSearchResults.value = [];
				} finally {
					itemSearchLoading.value = false;
				}
			}, 300);
		};

		const onAddItem = (item) => {
			if (!item?.item_code) return;
			const existing = planItems.value.find((row) => row.item_code === item.item_code);
			if (existing) {
				existing.qty += 1;
				return;
			}
			if (planMode.value !== 'break' && planItems.value.length >= 1) {
				toastStore.show({
					title: __('Only one production item is allowed per plan. Remove the current item to add a different one.'),
					color: 'warning',
				});
				return;
			}
			if (planMode.value === 'break') {
				const allowed = breakOutputs.value.find((row) => row.item_code === item.item_code || row.bom_no === item.bom_no);
				if (!allowed) {
					toastStore.show({
						title: __('This item is not a cut of the selected bulk item.'),
						color: 'warning',
					});
					return;
				}
				item = { ...item, ...allowed, stock_uom: allowed.uom || item.stock_uom };
			}
			planItems.value.unshift({
				line_id: `pp_${Date.now()}_${Math.floor(Math.random() * 10000)}`,
				item_code: item.item_code,
				item_name: item.item_name,
				item_group: item.item_group,
				bom_no: item.bom_no,
				uom: item.stock_uom || item.uom,
				qty: 1,
				bom_qty: item.bom_qty || 1,
				source_qty: item.source_qty || 0,
				custom_default_weigt_of_measure: item.custom_default_weigt_of_measure || 0,
			});
		};

		// Rows are keyed by bom_no: a BOM ID search can list the same item
		// twice (its default BOM and another active one).
		const handleSearchItemPicked = (bomNo) => {
			if (!bomNo) return;
			const pool = planMode.value === 'break' ? breakOutputs.value : itemSearchResults.value;
			const item = pool.find((row) => row.bom_no === bomNo) || itemSearchResults.value.find((row) => row.bom_no === bomNo);
			if (item) onAddItem(item);
			selectedSearchItemCode.value = null;
			itemSearchQuery.value = '';
			itemSearchResults.value = [];
		};

		const cameraScanner = ref(null);

		const startCameraScan = () => {
			cameraScanner.value?.startScanning();
		};

		// Resolves through Item Barcode (falling back to an exact item_code match)
		// server-side, then re-runs the same "manufacturable" check the search box
		// uses -- see resolve_scanned_item's docstring for why a plain
		// search_manufacturable_items() call isn't reused directly here.
		const onBarcodeScanned = async (code) => {
			if (!code) return;
			try {
				const { message } = await frappe.call({
					method: 'posawesome.posawesome.api.production_plans.resolve_scanned_item',
					args: { barcode: code },
				});
				if (!message || message.error) {
					toastStore.show({
						title: message?.error || __('No item found for barcode {0}', [code]),
						color: 'warning',
					});
					return;
				}
				onAddItem(message);
			} catch (e) {
				toastStore.show({
					title: e?.message || __('Failed to look up scanned barcode'),
					color: 'error',
				});
			}
		};

		const updateItemQty = (item, value) => {
			if (!item) return;
			item.qty = Math.max(0, Number(value) || 0);
		};

		const removeItem = (item) => {
			planItems.value = planItems.value.filter((row) => row.line_id !== item.line_id);
		};

		// line_id -> { cacheKey, loading, items }. Kept separate from planItems so a qty
		// edit only re-fetches that line's materials rather than the whole plan.
		const rawMaterialsByLine = reactive({});

		const fetchRawMaterialsForLine = async (item) => {
			if (!item.bom_no) return;
			const key = `${item.bom_no}__${item.qty}`;
			const existing = rawMaterialsByLine[item.line_id];
			if (existing?.cacheKey === key) return;

			rawMaterialsByLine[item.line_id] = { cacheKey: key, loading: true, items: existing?.items || [] };
			try {
				const { message } = await frappe.call({
					method: 'posawesome.posawesome.api.production_plans.get_bom_raw_materials',
					args: { bom_no: item.bom_no, qty: item.qty || 1 },
				});
				rawMaterialsByLine[item.line_id] = { cacheKey: key, loading: false, items: message || [] };
			} catch (e) {
				console.error('Failed to load BOM raw materials', e);
				rawMaterialsByLine[item.line_id] = { cacheKey: key, loading: false, items: [] };
			}
		};

		watch(
			planItems,
			(list) => {
				const liveLineIds = new Set(list.map((row) => row.line_id));
				Object.keys(rawMaterialsByLine).forEach((lineId) => {
					if (!liveLineIds.has(lineId)) delete rawMaterialsByLine[lineId];
				});
				list.forEach((item) => fetchRawMaterialsForLine(item));
			},
			{ deep: true, immediate: true },
		);

		const rawMaterialsLoading = computed(() =>
			planItems.value.some((item) => item.bom_no && rawMaterialsByLine[item.line_id]?.loading),
		);

		const aggregatedRawMaterials = computed(() => {
			const totals = {};
			planItems.value.forEach((item) => {
				const entry = rawMaterialsByLine[item.line_id];
				(entry?.items || []).forEach((rm) => {
					if (!totals[rm.item_code]) {
						totals[rm.item_code] = {
							item_code: rm.item_code,
							item_name: rm.item_name,
							uom: rm.uom,
							qty: 0,
						};
					}
					totals[rm.item_code].qty += Number(rm.qty || 0);
				});
			});
			return Object.values(totals).sort((a, b) => a.item_name.localeCompare(b.item_name));
		});

		// Editable copy of the BOM raw materials. Stays in sync with the BOM
		// (and the planned qty) until the user edits it; after that a planned
		// qty change scales the edited quantities instead of discarding them.
		// Sent to create_production_plan as raw_materials only when edited.
		const rawMaterials = ref([]);
		const rawMaterialsEdited = ref(false);
		let rawSourceBom = null;
		let rawSourceQty = 0;

		const roundQty = (value) => Math.round((Number(value) || 0) * 1000) / 1000;

		const loadRawMaterialsFromBom = (bomRows) => {
			rawMaterials.value = bomRows.map((rm) => ({
				item_code: rm.item_code,
				item_name: rm.item_name,
				uom: rm.uom,
				qty: roundQty(rm.qty),
				bom_qty: roundQty(rm.qty),
			}));
			rawMaterialsEdited.value = false;
		};

		watch(aggregatedRawMaterials, (bomRows) => {
			const item = planItems.value[0];
			const bomNo = item?.bom_no || null;
			const fgQty = Number(item?.qty) || 0;
			if (rawMaterialsLoading.value) return;

			if (planItems.value.length !== 1 || !rawMaterialsEdited.value || bomNo !== rawSourceBom) {
				loadRawMaterialsFromBom(bomRows);
			} else {
				const ratio = rawSourceQty > 0 ? fgQty / rawSourceQty : 1;
				const bomQtyByCode = Object.fromEntries(bomRows.map((rm) => [rm.item_code, roundQty(rm.qty)]));
				rawMaterials.value.forEach((rm) => {
					rm.qty = roundQty(rm.qty * ratio);
					if (rm.bom_qty !== null) rm.bom_qty = bomQtyByCode[rm.item_code] ?? rm.bom_qty;
				});
			}
			rawSourceBom = bomNo;
			rawSourceQty = fgQty;
		});

		const isRawMaterialChanged = (rm) => rm.bom_qty === null || roundQty(rm.qty) !== rm.bom_qty;

		const removedBomMaterials = computed(() => {
			if (!rawMaterialsEdited.value) return [];
			const kept = new Set(rawMaterials.value.map((rm) => rm.item_code));
			return aggregatedRawMaterials.value
				.filter((rm) => !kept.has(rm.item_code))
				.map((rm) => rm.item_name || rm.item_code);
		});

		const updateRawMaterialQty = (rm, value) => {
			rm.qty = Math.max(0, Number(value) || 0);
			rawMaterialsEdited.value = true;
		};

		const removeRawMaterial = (index) => {
			rawMaterials.value.splice(index, 1);
			rawMaterialsEdited.value = true;
		};

		const resetRawMaterials = () => {
			loadRawMaterialsFromBom(aggregatedRawMaterials.value);
		};

		const rawSearchQuery = ref('');
		const rawSearchResults = ref([]);
		const rawSearchLoading = ref(false);
		let rawSearchTimeout = null;

		const handleRawSearchUpdate = (term) => {
			if (rawSearchTimeout) clearTimeout(rawSearchTimeout);
			if (!term || term.trim().length < 2) return;
			rawSearchTimeout = setTimeout(async () => {
				rawSearchLoading.value = true;
				try {
					const { message } = await frappe.call({
						method: 'posawesome.posawesome.api.material_transfers.search_items',
						args: { search_text: term.trim(), limit: 20 },
					});
					const productionItem = planItems.value[0]?.item_code;
					rawSearchResults.value = (message || []).filter((row) => row.item_code !== productionItem);
				} catch (e) {
					console.error('Failed to search raw materials', e);
				} finally {
					rawSearchLoading.value = false;
				}
			}, 300);
		};

		const addRawMaterial = (item) => {
			if (!item) return;
			const existing = rawMaterials.value.find((rm) => rm.item_code === item.item_code);
			if (existing) {
				existing.qty = roundQty(existing.qty + 1);
			} else {
				const bomRow = aggregatedRawMaterials.value.find((rm) => rm.item_code === item.item_code);
				rawMaterials.value.push({
					item_code: item.item_code,
					item_name: item.item_name,
					uom: item.stock_uom,
					qty: 1,
					bom_qty: bomRow ? roundQty(bomRow.qty) : null,
				});
			}
			rawMaterialsEdited.value = true;
			rawSearchQuery.value = '';
		};

		const submitPlan = async () => {
			errorMessage.value = '';
			if (!targetWarehouse.value) {
				errorMessage.value = __('Target Warehouse is required.');
				return;
			}
			if (!planItems.value.length) {
				errorMessage.value = __('Add at least one item.');
				return;
			}
			if (planMode.value === 'break') {
				if (!breakSource.value?.item_code) {
					errorMessage.value = __('Select the bulk item.');
					return;
				}
				if (!Number(breakSourceNeeded.value)) {
					errorMessage.value = __('Qty need is required to complete this plan.');
					return;
				}
			}
			if (rawMaterialsEdited.value && !rawMaterials.value.some((rm) => Number(rm.qty) > 0)) {
				errorMessage.value = __('Add at least one raw material with quantity.');
				return;
			}

			submitLoading.value = true;
			try {
				const { message } = await frappe.call({
					method: 'posawesome.posawesome.api.production_plans.create_production_plan',
					args: {
						data: {
							pos_profile: pos_profile.value?.name,
							posting_date: requiredDate.value,
							source_warehouse: sourceWarehouse.value,
							target_warehouse: targetWarehouse.value,
							items: planItems.value.map((row) => ({
								item_code: row.item_code,
								bom_no: row.bom_no,
								qty: row.qty,
								uom: row.uom,
								planned_start_date: requiredDate.value,
							})),
							break_mode: planMode.value === 'break' ? 1 : 0,
							source_item: planMode.value === 'break' ? breakSource.value?.item_code : null,
							source_qty: planMode.value === 'break' ? breakSourceNeeded.value : null,
							raw_materials: planMode.value !== 'break' && rawMaterialsEdited.value
								? rawMaterials.value
										.filter((rm) => Number(rm.qty) > 0)
										.map((rm) => ({ item_code: rm.item_code, qty: rm.qty }))
								: null,
						},
					},
					freeze: true,
					freeze_message: __('Creating production plan...'),
				});
				const workOrders = message?.work_orders || [];
				toastStore.show({
					title: workOrders.length
						? __('Production Plan {0} created with Work Order {1}. Start production from the list when ready.', [
								message?.name || '',
								workOrders.join(', '),
							])
						: __('Production Plan {0} created.', [message?.name || '']),
					color: 'success',
				});
				planItems.value = [];
				await router.push('/production-plans/list');
			} catch (e) {
				errorMessage.value = e?.message || __('Failed to create production plan');
			} finally {
				submitLoading.value = false;
			}
		};

		onMounted(async () => {
			if (uiStore.posProfile?.name) {
				pos_profile.value = uiStore.posProfile;
			}
			if (pos_profile.value?.warehouse) {
				sourceWarehouse.value = pos_profile.value.warehouse;
			}
			await Promise.all([
				loadWarehouses(),
				loadDefaultManufacturableItems(),
				loadDefaultManufacturingWarehouse(),
			]);
		});

		// Errors visible on phones too (the inline alert sits under the bottom bar).
		useMobileErrorToast(errorMessage);

		return {
			pos_profile,
			sourceWarehouse,
			targetWarehouse,
			warehouseOptions,
			warehouseLoading,
			requiredDateDisplay,
			planMode,
			breakSource,
			breakSourceQuery,
			breakSourceResults,
			breakSourceLoading,
			breakSourceQty,
			breakSourceNeeded,
			breakSearchResults,
			searchBreakSource,
			onBreakSourcePicked,
			planItems,
			totalQty,
			submitLoading,
			errorMessage,
			itemSearchQuery,
			selectedSearchItemCode,
			itemSearchResults,
			itemSearchLoading,
			handleItemSearchUpdate,
			handleSearchItemPicked,
			updateItemQty,
			removeItem,
			submitPlan,
			rawMaterialsLoading,
			rawMaterials,
			rawMaterialsEdited,
			removedBomMaterials,
			isRawMaterialChanged,
			updateRawMaterialQty,
			removeRawMaterial,
			resetRawMaterials,
			rawSearchQuery,
			rawSearchResults,
			rawSearchLoading,
			handleRawSearchUpdate,
			addRawMaterial,
			hasReachedItemLimit,
			cameraScanner,
			startCameraScan,
			onBarcodeScanned,
		};
	},
};
</script>

<style scoped>
@import '../invoice-shared-styles.css';

.purchase-item-option__title {
	font-weight: 600;
	line-height: 1.3;
	white-space: normal;
}

.purchase-item-option__meta {
	display: flex;
	flex-wrap: wrap;
	gap: 8px;
	margin-top: 2px;
}

.purchase-item-option__code {
	font-variant-numeric: tabular-nums;
	font-weight: 600;
}

.raw-material-row--changed td {
	background: rgba(var(--v-theme-warning), 0.08);
}

.raw-material-qty :deep(input) {
	text-align: center;
}

.purchase-item-option__stock,
.purchase-item-option__bom {
	font-variant-numeric: tabular-nums;
	opacity: 0.85;
}
</style>
