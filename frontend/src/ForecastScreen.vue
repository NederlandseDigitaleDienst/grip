<script setup lang="ts">
import { computed } from 'vue';

import AmountList from './AmountList.vue';
import { type Claim, type Forecast, type Person, request } from './api';
import { forecastFigures, paymentGroups } from './forecast';
import { useYearData } from './year';
import YearHeader from './YearHeader.vue';

defineProps<{ person: Person }>();
const emit = defineEmits<{ 'signed-out': [] }>();

/** The forecast names a claim by its identifier, so the claims come along for their descriptions. */
async function fetchForecast(asked: number, left: () => boolean) {
  const forecast = await request<Forecast>(`/begrotingen/${String(asked)}/prognose`);
  const years = new Set(forecast.claims_op_ander_budget.map((paid) => paid.begrotingsjaar));
  if (forecast.claims_met_periode.length || forecast.claims_zonder_periode.length) years.add(asked);
  const claims: Claim[] = [];
  for (const year of years) {
    if (left()) return undefined;
    claims.push(...(await request<Claim[]>(`/begrotingen/${String(year)}/claims`)));
  }
  return { forecast, claims };
}

const { year, show, data, failure, withoutRole, updated, load } = useYearData('prognose', 'Prognose', fetchForecast, () => {
  emit('signed-out');
});

const NO_ROLE = 'Je hebt nog geen rol. Vraag de beheerder om een rol.';

const groups = computed(() => (data.value ? paymentGroups(data.value.data.forecast, data.value.data.claims) : []));
const figures = computed(() => (data.value ? forecastFigures(data.value.data.forecast, data.value.year) : []));
const nothing = computed(() =>
  data.value && groups.value.length === 0 ? `Voor ${String(data.value.year)} is nog niets te betalen vastgelegd` : '',
);

// The API leaves an amount out without saying so, so the screen says it.
const partial = computed(() => {
  if (!data.value || nothing.value) return false;
  const { forecast } = data.value.data;
  return [
    forecast.betaald_in_het_jaar,
    forecast.blijft_over,
    ...forecast.claims_met_periode.flatMap((paid) => [
      paid.bedrag,
      paid.in_het_jaar,
      ...paid.perioden.map((period) => period.bedrag),
    ]),
    ...forecast.claims_zonder_periode.map((paid) => paid.bedrag),
    ...forecast.claims_op_ander_budget.flatMap((paid) => [
      paid.in_het_jaar,
      ...paid.perioden.map((period) => period.bedrag),
    ]),
  ].includes(undefined);
});

const announcement = computed(() => {
  if (withoutRole.value) return NO_ROLE;
  if (!data.value) return '';
  return nothing.value || `Prognose ${String(data.value.year)} is ${updated.value ? 'bijgewerkt' : 'opgehaald'}`;
});
</script>

<template>
  <nldd-simple-section>
    <YearHeader part="prognose" title="Prognose" :year="year" @show="show" />

    <nldd-inline-dialog v-if="withoutRole" :text="NO_ROLE"></nldd-inline-dialog>
    <nldd-banner v-else-if="failure" variant="critical" :text="failure">
      <nldd-button slot="actions" text="Probeer opnieuw" @click="load"></nldd-button>
    </nldd-banner>
    <nldd-inline-dialog v-else-if="!data" variant="loading" text="De prognose wordt opgehaald"></nldd-inline-dialog>
    <nldd-inline-dialog v-else-if="nothing" :text="nothing"></nldd-inline-dialog>
    <template v-else>
      <template v-if="partial">
        <nldd-rich-text>
          <p>Niet alle bedragen worden aan je getoond.</p>
        </nldd-rich-text>
        <nldd-spacer size="12"></nldd-spacer>
      </template>
      <AmountList v-if="figures.length" :figures="figures" />
    </template>
  </nldd-simple-section>

  <nldd-simple-section v-for="group in groups" :key="group.id">
    <nldd-title slot="header" :heading-level="2" size="display-4" :text="group.title"></nldd-title>
    <nldd-list :accessible-label="group.title">
      <nldd-list-item v-for="paid in group.rows" :key="paid.id">
        <nldd-text-cell min-width="120px">
          <p>{{ paid.title }}</p>
          <p v-if="paid.details.length" slot="supporting-text">
            <template v-for="(detail, index) in paid.details" :key="index">
              <br v-if="index" />
              {{ detail }}
            </template>
          </p>
        </nldd-text-cell>
        <template v-if="paid.amount">
          <nldd-spacer-cell size="12"></nldd-spacer-cell>
          <nldd-text-cell
            width="fit-content"
            min-width="max-content"
            horizontal-alignment="right"
            :text="paid.amount"
          ></nldd-text-cell>
        </template>
      </nldd-list-item>
    </nldd-list>
  </nldd-simple-section>

  <nldd-visually-hidden role="status">{{ announcement }}</nldd-visually-hidden>
</template>
