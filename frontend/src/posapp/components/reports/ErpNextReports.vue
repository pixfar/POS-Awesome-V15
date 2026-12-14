<template>
	<div class="pa-0 h-100 invoice-shell pos-list-page erp-reports-page">
		<v-card flat class="invoice-section-card pos-themed-card erp-reports-card">
			<div v-if="activeGroup" class="erp-reports-hero">
				<div class="erp-reports-hero__icon">
					<v-icon size="28">{{ activeGroup.icon }}</v-icon>
				</div>
				<div class="erp-reports-hero__copy">
					<p class="erp-reports-hero__eyebrow">{{ __('Reports') }}</p>
					<h3 class="erp-reports-hero__title">{{ __(activeGroup.title) }}</h3>
					<p class="erp-reports-hero__subtitle">
						{{ __('Choose a report to open it inside POS Awesome') }}
					</p>
				</div>
			</div>

			<div class="erp-reports-groups">
				<section
					v-for="group in visibleReportGroups"
					:key="group.title"
					class="erp-reports-group"
					:class="{ 'erp-reports-group--solo': !!activeGroup }"
				>
					<div v-if="!activeGroup" class="erp-reports-group__header">
						<v-icon size="20" class="mr-2">{{ group.icon }}</v-icon>
						<h4 class="erp-reports-group__title">{{ __(group.title) }}</h4>
					</div>
					<div class="erp-reports-grid">
						<a
							v-for="report in group.reports"
							:key="report.name"
							class="erp-report-card"
							:href="reportHref(report)"
							@click="onReportClick($event, report)"
						>
							<div class="erp-report-card__icon">
								<v-icon size="22">{{ report.icon }}</v-icon>
							</div>
							<div class="erp-report-card__body">
								<p class="erp-report-card__title">{{ __(report.title) }}</p>
							</div>
							<v-icon size="18" class="erp-report-card__arrow">mdi-arrow-right</v-icon>
						</a>
					</div>
				</section>

				<div v-if="!visibleReportGroups.length" class="erp-reports-empty">
					{{ __('No reports available in this group.') }}
				</div>
			</div>
		</v-card>
	</div>
</template>

<script setup>
import { computed } from 'vue';
import { useRoute } from 'vue-router';
import { useErpReports } from './useErpReports';

const route = useRoute();
const groupSlug = computed(() => route.params.groupSlug || null);
const { __, visibleReportGroups, reportHref, onReportClick } = useErpReports(groupSlug);
const activeGroup = computed(() =>
	groupSlug.value && visibleReportGroups.value.length === 1
		? visibleReportGroups.value[0]
		: null,
);
</script>

<style scoped>
@import './erp-reports-grid.css';

.erp-reports-page {
	height: 100%;
	overflow-y: auto;
	overflow-x: hidden;
	-webkit-overflow-scrolling: touch;
}

.erp-reports-hero {
	display: flex;
	align-items: center;
	gap: 16px;
	margin: 8px 16px 4px;
	padding: 18px 20px;
	border-radius: 16px;
	background:
		linear-gradient(
			135deg,
			color-mix(in srgb, var(--pos-primary) 12%, transparent),
			color-mix(in srgb, var(--pos-primary) 4%, transparent)
		);
	border: 1px solid color-mix(in srgb, var(--pos-primary) 18%, transparent);
}

.erp-reports-hero__icon {
	display: flex;
	align-items: center;
	justify-content: center;
	width: 56px;
	height: 56px;
	border-radius: 14px;
	background: color-mix(in srgb, var(--pos-primary) 14%, #fff);
	color: var(--pos-primary);
	flex-shrink: 0;
}

.erp-reports-hero__eyebrow {
	margin: 0;
	font-size: 0.75rem;
	font-weight: 600;
	letter-spacing: 0.04em;
	text-transform: uppercase;
	color: var(--pos-text-secondary, #666);
}

.erp-reports-hero__title {
	margin: 2px 0 0;
	font-size: 1.25rem;
	font-weight: 700;
	color: var(--pos-text-primary, #212121);
}

.erp-reports-hero__subtitle {
	margin: 4px 0 0;
	font-size: 0.85rem;
	color: var(--pos-text-secondary, #666);
}

.erp-reports-group--solo .erp-reports-grid {
	grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
	gap: 14px;
}

.erp-reports-empty {
	padding: 48px 16px;
	text-align: center;
	color: var(--pos-text-secondary, #666);
}
</style>
