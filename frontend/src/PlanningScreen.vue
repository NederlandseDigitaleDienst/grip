<script setup lang="ts">
import { computed } from 'vue';

import AmountList from './AmountList.vue';
import { type Person, type Planning, request } from './api';
import { euros } from './format';
import { functionTotals, leftOver, lineColumns, linesLeftOut, planningFigures } from './planning';
import { useYearData } from './year';
import YearHeader from './YearHeader.vue';

defineProps<{ person: Person }>();
const emit = defineEmits<{ 'signed-out': [] }>();

const { year, show, data, failure, withoutRole, updated, load } = useYearData(
  'planning',
  'Planning',
  (asked) => request<Planning>(`/begrotingen/${String(asked)}/planning`),
  () => {
    emit('signed-out');
  },
);

const NO_ROLE = 'Je hebt nog geen rol. Vraag de beheerder om een rol.';

const planning = computed(() => data.value?.data);
const lines = computed(() => planning.value?.regels ?? []);
const columns = computed(() => lineColumns(lines.value));
const figures = computed(() => (planning.value ? planningFigures(planning.value) : []));
const totals = computed(() => (planning.value ? functionTotals(planning.value) : []));
// Activities are there also when this person gets none of their lines.
const empty = computed(() => planning.value?.regels.length === 0 && planning.value.activiteiten.length === 0);
const hidden = computed(
  () => !empty.value && lines.value.length === 0 && figures.value.length === 0 && totals.value.length === 0,
);

const nothing = computed(() => {
  if (!data.value) return '';
  if (empty.value && !leftOver(data.value.data)) return `Voor ${String(data.value.year)} is nog geen planning vastgelegd`;
  return hidden.value ? `Van de planning van ${String(data.value.year)} is voor jou niets te zien` : '';
});

const leftOut = computed(() => planning.value !== undefined && linesLeftOut(planning.value));

// The API leaves an amount out without saying so, so the screen says it.
const partial = computed(() => {
  if (!planning.value || nothing.value) return false;
  const { ingediend, gepland, verschil_met_budget } = planning.value;
  const ofLines = lines.value.flatMap((line) => [
    line.ingediend,
    line.huidig,
    line.verschil,
    line.geclaimd,
    line.voorzien,
  ]);
  return [ingediend, gepland, verschil_met_budget, ...ofLines].includes(undefined);
});

const announcement = computed(() => {
  if (withoutRole.value) return NO_ROLE;
  if (!data.value) return '';
  return nothing.value || `Planning ${String(data.value.year)} is ${updated.value ? 'bijgewerkt' : 'opgehaald'}`;
});

// An amount never breaks: its column is as wide as the widest one, and the table scrolls when that does not fit.
function track(name: string): string {
  return [`minmax(${name}, 2fr)`, ...columns.value.map(() => 'minmax(max-content, 1fr)')].join(' ');
}
</script>

<template>
  <nldd-simple-section>
    <YearHeader part="planning" title="Planning" :year="year" @show="show" />

    <nldd-inline-dialog v-if="withoutRole" :text="NO_ROLE"></nldd-inline-dialog>
    <nldd-banner v-else-if="failure" variant="critical" :text="failure">
      <nldd-button slot="actions" text="Probeer opnieuw" @click="load"></nldd-button>
    </nldd-banner>
    <nldd-inline-dialog v-else-if="!data" variant="loading" text="De planning wordt opgehaald"></nldd-inline-dialog>
    <nldd-inline-dialog v-else-if="nothing" :text="nothing"></nldd-inline-dialog>
    <template v-else>
      <template v-if="partial">
        <nldd-rich-text>
          <p>Niet alle bedragen worden aan je getoond.</p>
        </nldd-rich-text>
        <nldd-spacer size="12"></nldd-spacer>
      </template>
      <AmountList v-if="figures.length" :figures="figures" />
      <template v-if="leftOut">
        <nldd-spacer size="12"></nldd-spacer>
        <nldd-rich-text>
          <p>Niet alle begrotingsregels worden getoond.</p>
        </nldd-rich-text>
      </template>
    </template>
  </nldd-simple-section>

  <nldd-simple-section v-if="data && lines.length">
    <nldd-title slot="header" :heading-level="2" size="display-4" text="Begrotingsregels"></nldd-title>
    <!-- On a narrow screen the submitted and the current amount still fit beside each other. -->
    <nldd-table
      :columns="track('12rem')"
      :sm-columns="track('8rem')"
      accessible-label="Begrotingsregels"
    >
      <nldd-table-row slot="header">
        <nldd-text-cell text="Regel"></nldd-text-cell>
        <nldd-text-cell
          v-for="column in columns"
          :key="column.field"
          min-width="max-content"
          horizontal-alignment="right"
          :text="column.label"
        ></nldd-text-cell>
      </nldd-table-row>
      <nldd-table-row v-for="line in lines" :key="line.begrotingsregel">
        <nldd-text-cell row-header :supporting-text="line.functie ? 'Functie' : undefined">
          <p>{{ line.omschrijving ?? 'Begrotingsregel' }}</p>
        </nldd-text-cell>
        <nldd-text-cell
          v-for="column in columns"
          :key="column.field"
          min-width="max-content"
          horizontal-alignment="right"
          :text="line[column.field] === undefined ? '' : euros(line[column.field]!)"
        ></nldd-text-cell>
      </nldd-table-row>
    </nldd-table>
  </nldd-simple-section>

  <nldd-simple-section v-if="data && totals.length">
    <nldd-title slot="header" :heading-level="2" size="display-4" text="Functieregels, opgeteld"></nldd-title>
    <nldd-list accessible-label="Functieregels, opgeteld">
      <nldd-list-item v-for="(total, index) in totals" :key="index">
        <nldd-text-cell min-width="120px" :text="total.title"></nldd-text-cell>
        <nldd-spacer-cell size="12"></nldd-spacer-cell>
        <nldd-text-cell
          width="fit-content"
          min-width="max-content"
          horizontal-alignment="right"
          :text="total.amount"
        ></nldd-text-cell>
      </nldd-list-item>
    </nldd-list>
  </nldd-simple-section>

  <nldd-visually-hidden role="status">{{ announcement }}</nldd-visually-hidden>
</template>
