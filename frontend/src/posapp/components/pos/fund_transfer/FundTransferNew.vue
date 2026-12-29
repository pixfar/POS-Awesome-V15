<template>
	<div class="pa-0 h-100 invoice-shell txn-shell">
		<v-row class="h-100 ma-0 justify-center">
			<!-- Full width, same layout as the other screens. -->
			<v-col cols="12" class="h-100 pa-0">
				<v-card class="h-100 d-flex flex-column pos-themed-card purchase-invoice-card" flat>
					<v-card-text class="flex-grow-1 overflow-y-auto pa-3 pa-md-4">
						<div class="invoice-sections">
							<v-card flat class="invoice-section-card pos-themed-card create-header-card">
								<div class="create-header">
									<div class="create-header__grid">
										<div class="create-header__field">
											<v-select
												v-model="paidFrom"
												:items="accountOptions"
												item-title="name"
												item-value="name"
												:label="__('Account Paid From')"
												density="compact"
												variant="outlined"
												color="primary"
												hide-details
												:loading="paidFromLoading || paidToLoading"
												prepend-inner-icon="mdi-bank-outline"
												class="pos-themed-input"
											/>
										</div>
										<div class="create-header__metric">
											<v-text-field
												:model-value="paidFromBalanceLoading ? '…' : (paidFromBalance === null ? '—' : formatCurrency(paidFromBalance))"
												:label="__('Paid From Closing Balance')"
												readonly
												density="compact"
												variant="outlined"
												hide-details
												class="pos-themed-input create-header__metric-field"
												:class="{
													'create-header__metric-field--due': paidFromBalance !== null && paidFromBalance < 0,
													'create-header__metric-field--clear': paidFromBalance === null || paidFromBalance >= 0,
												}"
											/>
										</div>
										<div class="create-header__field">
											<DateFilterField
												v-model="postingDate"
												:label="__('Posting Date')"
												:clearable="false"
												field-class="pos-themed-input"
											/>
										</div>
										<div class="create-header__metric">
											<v-text-field
												:model-value="closingBalanceLoading ? '…' : (closingBalance === null ? '—' : formatCurrency(closingBalance))"
												:label="__('Paid To Closing Balance')"
												readonly
												density="compact"
												variant="outlined"
												hide-details
												class="pos-themed-input create-header__metric-field"
												:class="{
													'create-header__metric-field--due': closingBalance !== null && closingBalance < 0,
													'create-header__metric-field--clear': closingBalance === null || closingBalance >= 0,
												}"
											/>
										</div>
									</div>
								</div>
							</v-card>
							<v-card flat class="invoice-section-card pos-themed-card">
								<div class="invoice-section-heading">
									<h3 class="invoice-section-heading__title">{{ __("Transfer Details") }}</h3>
								</div>
								<div class="sale-options-body transfer-details-grid">
									<v-select
										v-model="paidTo"
										:items="paidToOptions"
										item-title="name"
										item-value="name"
										:label="__('Account Paid To')"
										density="compact"
										variant="outlined"
										color="primary"
										hide-details
										:loading="paidToLoading"
										class="pos-themed-input"
									/>
									<v-select
										v-model="modeOfPayment"
										:items="modeOfPaymentOptions"
										item-title="name"
										item-value="name"
										:label="__('Mode of Payment')"
										density="compact"
										variant="outlined"
										color="primary"
										hide-details
										:loading="modeOfPaymentLoading"
										class="pos-themed-input"
									/>
									<v-text-field
										v-model.number="amount"
										type="number"
										min="0"
										:label="__('Amount')"
										density="compact"
										variant="outlined"
										color="primary"
										hide-details
										class="pos-themed-input"
									/>
									<v-text-field
										v-model="remarks"
										:label="__('Remarks')"
										density="compact"
										variant="outlined"
										color="primary"
										hide-details
										class="pos-themed-input"
									/>
								</div>
							</v-card>

							<v-alert v-if="errorMessage" type="error" density="compact">
								{{ errorMessage }}
							</v-alert>
						</div>
					</v-card-text>

					<div class="purchase-bottom-bar">
						<div class="purchase-bottom-bar__summary">
							<span class="purchase-bottom-bar__label">{{ __("Amount") }}</span>
							<strong class="purchase-bottom-bar__amount">{{ formatCurrency(amount) }}</strong>
						</div>
						<v-btn
							:loading="submitLoading"
							:disabled="submitLoading || !amount || !paidFrom || !paidTo || !modeOfPayment"
							size="large"
							color="primary"
							class="text-none purchase-pay-btn"
							prepend-icon="mdi-bank-transfer"
							@click="submitTransfer"
						>
							{{ __("Submit Transfer") }}
						</v-btn>
					</div>
				</v-card>
			</v-col>
		</v-row>

		<FundTransferVoucherDialog
			v-model="voucherDialog"
			:loading="voucherLoading"
			:detail="voucherDetail"
			@print="printVoucher"
			@view="viewVoucher"
		/>
	</div>
</template>

<script>
import { useMobileErrorToast } from '../../../composables/core/useMobileErrorToast';
import { ref, computed, onMounted, watch } from 'vue';
import { useRouter } from 'vue-router';
import format from '../../../format';
import { useUIStore } from '../../../stores/uiStore.js';
import { useToastStore } from '../../../stores/toastStore';
import DateFilterField from '../shared/DateFilterField.vue';
import FundTransferVoucherDialog from './FundTransferVoucherDialog.vue';
import { openDocumentPdfPrint } from '../../../utils/openDocumentPdfPrint';
import { openDocumentPrintView } from '../../../utils/openDocumentPrintView';

const getTodayDate = () =>
	frappe?.datetime?.nowdate?.() || new Date().toISOString().slice(0, 10);

export default {
	name: 'FundTransferNew',
	mixins: [format],
	components: { DateFilterField, FundTransferVoucherDialog },
	setup() {
		const router = useRouter();
		const uiStore = useUIStore();
		const toastStore = useToastStore();
		const pos_profile = ref(uiStore.posProfile || {});
		const company = pos_profile.value?.company || null;

		const paidFrom = ref(null);
		const defaultPaidFrom = ref(null);
		const paidFromLoading = ref(false);

		const accountOptions = ref([]);
		const paidToOptions = computed(() =>
			accountOptions.value.filter((row) => row.name !== paidFrom.value),
		);
		const paidToLoading = ref(false);
		const paidTo = ref(null);

		const modeOfPaymentOptions = ref([]);
		const modeOfPaymentLoading = ref(false);
		const modeOfPayment = ref(null);

		const postingDate = ref(getTodayDate());
		const amount = ref(null);
		const remarks = ref('');

		const submitLoading = ref(false);
		const errorMessage = ref('');

		// Closing balance of whichever account `selected` holds.
		const useClosingBalance = (selected) => {
			const balance = ref(null);
			const loading = ref(false);
			const load = async (account) => {
				balance.value = null;
				loading.value = Boolean(account);
				if (!account) return;
				try {
					const { message } = await frappe.call({
						method: 'posawesome.posawesome.api.fund_transfer.get_account_closing_balance',
						args: { account, company },
					});
					// Ignore a late answer for an account that's no longer selected.
					if (selected.value === account) balance.value = Number(message?.balance || 0);
				} catch (e) {
					console.error('Failed to load closing balance', e);
				} finally {
					if (selected.value === account) loading.value = false;
				}
			};
			watch(selected, load);
			return { balance, loading, load };
		};
		const {
			balance: paidFromBalance,
			loading: paidFromBalanceLoading,
			load: loadPaidFromBalance,
		} = useClosingBalance(paidFrom);
		const { balance: closingBalance, loading: closingBalanceLoading } = useClosingBalance(paidTo);

		watch(paidFrom, (account) => {
			if (account && account === paidTo.value) paidTo.value = null;
		});

		// "Fund Receive Voucher" popup shown after submit.
		const voucherDialog = ref(false);
		const voucherLoading = ref(false);
		const voucherDetail = ref({});
		const showVoucher = async (name) => {
			voucherDetail.value = { name };
			voucherLoading.value = true;
			voucherDialog.value = true;
			try {
				const { message } = await frappe.call({
					method: 'posawesome.posawesome.api.fund_transfer.get_fund_transfer_detail',
					args: { name },
				});
				voucherDetail.value = message || { name };
			} catch (e) {
				console.error('Failed to load fund transfer voucher', e);
			} finally {
				voucherLoading.value = false;
			}
		};
		const printVoucher = async (name) => {
			try {
				await openDocumentPdfPrint({
					doctype: 'Payment Entry',
					name,
					printFormat: 'BSP Fundtransfer',
					noLetterhead: true,
				});
			} catch (error) {
				console.warn('PDF print failed, falling back to printview', error);
				openDocumentPrintView('Payment Entry', name, 'BSP Fundtransfer');
			}
		};
		const viewVoucher = (name) => {
			voucherDialog.value = false;
			if (name) router.push(`/fund-transfer/${name}`);
		};

		const loadPaidFrom = async () => {
			paidFromLoading.value = true;
			try {
				const { message } = await frappe.call({
					method: 'posawesome.posawesome.api.fund_transfer.get_paid_from_account',
					args: { company },
				});
				defaultPaidFrom.value = message?.account || null;
			if (!paidFrom.value) paidFrom.value = defaultPaidFrom.value;
			} catch (e) {
				errorMessage.value = e?.message || __('Failed to load the source account');
			} finally {
				paidFromLoading.value = false;
			}
		};

		const loadPaidToOptions = async () => {
			paidToLoading.value = true;
			try {
				const { message } = await frappe.call({
					method: 'posawesome.posawesome.api.fund_transfer.get_paid_to_account_options',
					args: { company },
				});
				accountOptions.value = message || [];
			} catch (e) {
				errorMessage.value = e?.message || __('Failed to load Cash In Hand accounts');
			} finally {
				paidToLoading.value = false;
			}
		};

		const loadModeOfPaymentOptions = async () => {
			modeOfPaymentLoading.value = true;
			try {
				const { message } = await frappe.call({
					method: 'posawesome.posawesome.api.fund_transfer.get_mode_of_payment_options',
				});
				modeOfPaymentOptions.value = message || [];
			} catch (e) {
				errorMessage.value = e?.message || __('Failed to load Modes of Payment');
			} finally {
				modeOfPaymentLoading.value = false;
			}
		};

		const resetForm = () => {
			postingDate.value = getTodayDate();
			if (paidFrom.value === defaultPaidFrom.value) loadPaidFromBalance(paidFrom.value);
			paidFrom.value = defaultPaidFrom.value;
			paidTo.value = null;
			modeOfPayment.value = null;
			amount.value = null;
			remarks.value = '';
		};

		const submitTransfer = async () => {
			errorMessage.value = '';

			if (!paidFrom.value) {
				errorMessage.value = __('Select an Account Paid From.');
				return;
			}
			if (!paidTo.value) {
				errorMessage.value = __('Select an Account Paid To.');
				return;
			}
			if (paidFrom.value === paidTo.value) {
				errorMessage.value = __('Account Paid From and Account Paid To must be different.');
				return;
			}
			if (!modeOfPayment.value) {
				errorMessage.value = __('Select a Mode of Payment.');
				return;
			}
			if (!Number(amount.value) || Number(amount.value) <= 0) {
				errorMessage.value = __('Enter an Amount greater than zero.');
				return;
			}

			submitLoading.value = true;
			try {
				const { message } = await frappe.call({
					method: 'posawesome.posawesome.api.fund_transfer.create_fund_transfer',
					args: {
						data: {
							company,
							posting_date: postingDate.value,
							paid_from: paidFrom.value,
							paid_to: paidTo.value,
							mode_of_payment: modeOfPayment.value,
							amount: amount.value,
							remarks: remarks.value,
						},
					},
					freeze: true,
					freeze_message: __('Submitting transfer...'),
				});
				toastStore.show({
					title: __('Fund Transfer {0} submitted', [message?.name || '']),
					color: 'success',
				});
				resetForm();
				if (message?.name) showVoucher(message.name);
			} catch (e) {
				errorMessage.value = e?.message || __('Failed to submit transfer');
			} finally {
				submitLoading.value = false;
			}
		};

		onMounted(async () => {
			await Promise.all([loadPaidFrom(), loadPaidToOptions(), loadModeOfPaymentOptions()]);
		});

		// Errors visible on phones too (the inline alert sits under the bottom bar).
		useMobileErrorToast(errorMessage);

		return {
			paidFrom,
			paidFromLoading,
			accountOptions,
			paidFromBalance,
			paidFromBalanceLoading,
			paidToOptions,
			paidToLoading,
			paidTo,
			modeOfPaymentOptions,
			modeOfPaymentLoading,
			modeOfPayment,
			postingDate,
			amount,
			remarks,
			submitLoading,
			errorMessage,
			submitTransfer,
			closingBalance,
			closingBalanceLoading,
			voucherDialog,
			voucherLoading,
			voucherDetail,
			printVoucher,
			viewVoucher,
		};
	},
};
</script>

<style scoped>
@import '../invoice-shared-styles.css';

.transfer-details-grid {
	display: grid;
	grid-template-columns: repeat(2, minmax(0, 1fr));
	gap: 12px;
}

@media (max-width: 600px) {
	.transfer-details-grid {
		grid-template-columns: 1fr;
	}
}
</style>
