<script setup lang="ts">
import { computed, onMounted, ref, shallowRef, watch } from 'vue';

import AmountList from './AmountList.vue';
import { type Grant, type Person, type Planning, request } from './api';
import { SIGNED_OUT } from './fields';
import { euros } from './format';
import LineSheet from './LineSheet.vue';
import NewLineSheet from './NewLineSheet.vue';
import { usePeople } from './people';
import { functionTotals, leftOver, lineColumns, linesLeftOut, planningFigures } from './planning';
import type { FormState } from './recording';
import { inTurn } from './turn';
import { tabAddress, useYearData } from './year';
import YearHeader from './YearHeader.vue';

defineProps<{ person: Person }>();
const emit = defineEmits<{ 'signed-out': [] }>();

const { people, peopleFailure, findPeople } = usePeople();
const changing = ref(false);
const changed = ref(false);
const form = shallowRef<FormState>({ kind: 'clean' });
const adding = ref(false);
const added = ref(false);
const newForm = shallowRef<FormState>({ kind: 'clean' });

/** Without a budget line the grants say what comes first. Each is a computation of the year, so only then. */
async function read(asked: number, left: () => boolean) {
  const path = `/begrotingen/${String(asked)}`;
  const planning = await request<Planning>(`${path}/planning`);
  if (planning.regels.length || planning.activiteiten.length) return { planning, granted: true };
  if (left()) return undefined;
  const grants = await request<Grant[]>(`${path}/toekenningen`);
  return { planning, granted: grants.some((grant) => grant.telt_mee) };
}

const { year, show, data, failure, withoutRole, updated, load } = useYearData(
  'planning',
  'Planning',
  read,
  signedOut,
  () => changing.value || adding.value,
);

/** An ended session signs out, unless that would throw away a form that was sent. */
function signedOut(): void {
  if (form.value.kind === 'clean' && newForm.value.kind === 'clean') emit('signed-out');
  else failure.value = SIGNED_OUT;
}

onMounted(() => inTurn(findPeople));
watch(year, forgetOutcomes);

function forgetOutcomes(): void {
  changed.value = false;
  added.value = false;
}

function startChanging(): void {
  forgetOutcomes();
  changing.value = true;
}

function startAdding(): void {
  forgetOutcomes();
  adding.value = true;
}

function recorded(): void {
  changing.value = false;
  changed.value = true;
  void load();
}

function recordedLine(): void {
  adding.value = false;
  added.value = true;
  void load();
}

const NO_ROLE = 'Je hebt nog geen rol. Vraag de beheerder om een rol.';

const planning = computed(() => data.value?.data.planning);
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
  if (empty.value && !leftOver(data.value.data.planning)) return `Voor ${String(data.value.year)} is nog geen planning vastgelegd`;
  return hidden.value ? `Van de planning van ${String(data.value.year)} is voor jou niets te zien` : '';
});

// Without a budget line, what comes first: the grant, or then the lines.
const step = computed(() => {
  if (!people.value || !planning.value || lines.value.length || planning.value.activiteiten.length) return undefined;
  return data.value?.data.granted ? 'line' : 'grant';
});
const SECOND_STEP = 'De tweede stap is het budget verdelen over begrotingsregels.';
const FIRST_STEP = 'De eerste stap is de toekenning. Die leg je vast bij het overzicht.';
const stepText = computed(() => {
  if (!step.value) return undefined;
  return step.value === 'grant' ? FIRST_STEP : SECOND_STEP;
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
  if (form.value.kind === 'unfinished' && !changing.value) return form.value.notice;
  if (newForm.value.kind === 'unfinished' && !adding.value) return newForm.value.notice;
  if (!data.value) return '';
  const fetched = `Planning ${String(data.value.year)} is ${updated.value ? 'bijgewerkt' : 'opgehaald'}`;
  if (added.value) return `De begrotingsregel is vastgelegd. ${fetched}`;
  return nothing.value || (changed.value ? `De wijziging is vastgelegd. ${fetched}` : fetched);
});

// An amount never breaks: its column is as wide as the widest one, and the table scrolls when that does not fit.
function track(name: string): string {
  return [`minmax(${name}, 2fr)`, ...columns.value.map(() => 'minmax(max-content, 1fr)')].join(' ');
}
</script>

<template>
  <nldd-simple-section>
    <YearHeader part="planning" title="Planning" :year="year" @show="show" />
    <template v-if="people && !withoutRole && lines.length">
      <nldd-button-group>
        <nldd-button appearance="primary" start-icon="pencil" text="Regel wijzigen" @click="startChanging"></nldd-button>
        <nldd-button appearance="secondary" start-icon="plus" text="Regel toevoegen" @click="startAdding"></nldd-button>
      </nldd-button-group>
      <nldd-spacer size="24"></nldd-spacer>
    </template>
    <!-- Without a line, the button is here when no step of an empty year offers it. -->
    <template v-else-if="people && planning && !step">
      <nldd-button appearance="secondary" start-icon="plus" text="Regel toevoegen" @click="startAdding"></nldd-button>
      <nldd-spacer size="24"></nldd-spacer>
    </template>
    <template v-if="peopleFailure && data">
      <nldd-banner variant="warning" text="Grip kan nu niet nagaan of je de planning kunt wijzigen.">
        <nldd-button slot="actions" text="Probeer opnieuw" @click="inTurn(findPeople)"></nldd-button>
      </nldd-banner>
      <nldd-spacer size="24"></nldd-spacer>
    </template>
    <template v-if="form.kind === 'unfinished' && !changing">
      <nldd-banner variant="warning" :text="form.notice">
        <nldd-button slot="actions" text="Ga verder met de wijziging" @click="startChanging"></nldd-button>
      </nldd-banner>
      <nldd-spacer size="24"></nldd-spacer>
    </template>
    <template v-if="newForm.kind === 'unfinished' && !adding">
      <nldd-banner variant="warning" :text="newForm.notice">
        <nldd-button slot="actions" text="Ga verder met de nieuwe regel" @click="startAdding"></nldd-button>
      </nldd-banner>
      <nldd-spacer size="24"></nldd-spacer>
    </template>
    <template v-if="added">
      <nldd-banner variant="success" text="De begrotingsregel is vastgelegd"></nldd-banner>
      <nldd-spacer size="24"></nldd-spacer>
    </template>
    <template v-if="changed">
      <nldd-banner variant="success" text="De wijziging is vastgelegd"></nldd-banner>
      <nldd-spacer size="24"></nldd-spacer>
    </template>

    <nldd-inline-dialog v-if="withoutRole" :text="NO_ROLE"></nldd-inline-dialog>
    <nldd-banner v-else-if="failure" variant="critical" :text="failure">
      <nldd-button slot="actions" text="Probeer opnieuw" @click="load"></nldd-button>
    </nldd-banner>
    <nldd-inline-dialog v-else-if="!data" variant="loading" text="De planning wordt opgehaald"></nldd-inline-dialog>
    <nldd-inline-dialog v-else-if="nothing && !step" :text="nothing"></nldd-inline-dialog>
    <template v-else-if="!nothing">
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

    <template v-if="step && !withoutRole && !failure">
      <nldd-spacer v-if="!nothing" size="24"></nldd-spacer>
      <nldd-inline-dialog :text="nothing || (step === 'grant' ? 'Nog geen toekenning' : 'Nog geen begrotingsregels')" :supporting-text="stepText">
        <nldd-button v-if="step === 'grant'" slot="actions" appearance="primary" text="Naar het overzicht" :href="tabAddress('overzicht', year)"></nldd-button>
        <nldd-button
          slot="actions"
          :appearance="step === 'grant' ? 'secondary' : 'primary'"
          start-icon="plus"
          text="Regel toevoegen"
          @click="startAdding"
        ></nldd-button>
      </nldd-inline-dialog>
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

  <LineSheet
    v-if="people"
    :open="changing"
    :year="year"
    :lines="lines"
    :lines-year="data?.year"
    @state="form = $event"
    @close="changing = false"
    @recorded="recorded"
    @changed="load"
  />
  <NewLineSheet
    v-if="people"
    :open="adding"
    :year="year"
    :lines="lines"
    :lines-year="data?.year"
    @state="newForm = $event"
    @close="adding = false"
    @recorded="recordedLine"
    @changed="load"
  />

  <nldd-visually-hidden role="status">{{ announcement }}</nldd-visually-hidden>
</template>
