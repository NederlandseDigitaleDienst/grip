<script setup lang="ts">
import { computed } from 'vue';

import {
  ApiError,
  type Claim,
  type Entry,
  type Organisation,
  type Person,
  type Planning,
  request,
} from './api';
import { type History, historyRows } from './history';
import type { ExpenseRequest } from './requests';
import { useYearData } from './year';
import YearHeader from './YearHeader.vue';

defineProps<{ person: Person }>();
const emit = defineEmits<{ 'signed-out': [] }>();

/** Not everyone gets every list. What it would name then stays unnamed. */
async function findAll<T>(path: string): Promise<T[]> {
  try {
    return await request<T[]>(path);
  } catch (error) {
    if (error instanceof ApiError && error.status === 403) return [];
    throw error;
  }
}

/** What was recorded, and then what the identifiers in it stand for. Each only when there is something to name. */
async function read(asked: number, left: () => boolean): Promise<History | undefined> {
  const path = `/begrotingen/${String(asked)}`;
  const history: History = { entries: [], claims: [], requests: [], lines: [], organisations: [], people: [] };
  history.entries = await request<Entry[]>(`${path}/geschiedenis`);
  if (!history.entries.length) return history;
  if (history.entries.some((entry) => entry.claim)) {
    if (left()) return undefined;
    history.claims = await request<Claim[]>(`${path}/claims`);
  }
  const listed = new Set(history.claims.map((claim) => claim.claim));
  const referred = history.entries.flatMap((entry) => [entry.claim, entry.gegevens.betaald_uit]);
  if (referred.some((id) => id && !listed.has(id))) {
    if (left()) return undefined;
    history.requests = await findAll<ExpenseRequest>('/aanvragen');
  }
  if (left()) return undefined;
  history.lines = (await request<Planning>(`${path}/planning`)).regels;
  if (left()) return undefined;
  history.organisations = await request<Organisation[]>('/organisaties');
  history.people = await findAll<Person>('/personen');
  return history;
}

const { year, show, data, failure, withoutRole, updated, load } = useYearData(
  'geschiedenis',
  'Geschiedenis',
  read,
  () => {
    emit('signed-out');
  },
);

// The API refuses someone without a role, and someone who sees only totals.
const NOT_ALLOWED = 'De geschiedenis is voor jou niet te zien.';

const rows = computed(() => (data.value ? historyRows(data.value.data, data.value.year) : []));
const nothing = computed(() =>
  data.value && !rows.value.length ? `Voor ${String(data.value.year)} staat er niets in de geschiedenis` : '',
);

const announcement = computed(() => {
  if (withoutRole.value) return NOT_ALLOWED;
  if (!data.value) return '';
  return nothing.value || `Geschiedenis ${String(data.value.year)} is ${updated.value ? 'bijgewerkt' : 'opgehaald'}`;
});
</script>

<template>
  <nldd-simple-section>
    <YearHeader part="geschiedenis" title="Geschiedenis" :year="year" @show="show" />

    <nldd-inline-dialog v-if="withoutRole" :text="NOT_ALLOWED"></nldd-inline-dialog>
    <nldd-banner v-else-if="failure" variant="critical" :text="failure">
      <nldd-button slot="actions" text="Probeer opnieuw" @click="load"></nldd-button>
    </nldd-banner>
    <nldd-inline-dialog v-else-if="!data" variant="loading" text="De geschiedenis wordt opgehaald"></nldd-inline-dialog>
    <nldd-inline-dialog v-else-if="nothing" :text="nothing"></nldd-inline-dialog>
    <nldd-list v-else accessible-label="Geschiedenis">
      <nldd-list-item v-for="row in rows" :key="row.id">
        <nldd-text-cell min-width="120px">
          <p>{{ row.subject }}</p>
          <p slot="supporting-text">{{ row.what }}</p>
          <p v-for="detail in row.details" :key="detail" slot="supporting-text">{{ detail }}</p>
          <p slot="supporting-text">{{ row.when }}</p>
        </nldd-text-cell>
      </nldd-list-item>
    </nldd-list>
  </nldd-simple-section>

  <nldd-visually-hidden role="status">{{ announcement }}</nldd-visually-hidden>
</template>
