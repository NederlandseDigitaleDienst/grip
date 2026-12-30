<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, shallowRef, watch } from 'vue';

import { ApiError, type Budget, type Claim, type Grant, type Person, request } from './api';
import ClaimSheet from './ClaimSheet.vue';
import { claimGroups, claimName } from './claims';
import { day, euros } from './format';
import { holdsNothing, nearestYear } from './nearest';
import { askedYear } from './years';
import YearMenu from './YearMenu.vue';
import type { FormState } from './recording';
import { inTurn } from './turn';

const props = defineProps<{ person: Person }>();
const emit = defineEmits<{ 'signed-out': [] }>();

const yearInAddress = () => askedYear() ?? new Date().getFullYear();

const year = ref(yearInAddress());

interface Overview {
  year: number;
  budget: Budget;
  claims: Claim[];
  grants: Grant[];
}

const overview = shallowRef<Overview | null>(null);
const failure = ref('');
const withoutRole = ref(false);
let latest = 0;
// The year to offer when the shown one is empty. Looked for after the answer is shown, once per load, and outside
// the turn of the requests: a year that is slow to answer holds up nothing.
const nearest = ref<number | null>(null);
let searched = 0;
function searchNearby(from: number, turn: number): void {
  if (searched === turn) return;
  searched = turn;
  void nearestYear(from, () => turn !== latest).then((found) => {
    if (turn === latest) nearest.value = found;
  });
}

/** One request at a time, also when the year changes. */
function load(): Promise<void> {
  const asked = year.value;
  const turn = ++latest;
  overview.value = null;
  nearest.value = null;
  failure.value = '';
  withoutRole.value = false;
  document.title = `Budget ${String(asked)} - Grip`;
  return inTurn(() => fetchYear(asked, turn));
}

// Who records needs the people to choose from, and only who may record gets them: the API decides (GDR 0023).
const people = shallowRef<Person[] | null>(null);
const recording = ref(false);
const justRecorded = ref(false);
const known = shallowRef<{ year: number; claims: Claim[] }>({ year: 0, claims: [] });
const form = shallowRef<FormState>({ kind: 'clean' });
const reasonDropped = ref(false);
// Set when Grip could not say whether this person may record.
const peopleFailure = ref('');

async function findPeople(): Promise<void> {
  peopleFailure.value = '';
  try {
    people.value = await request<Person[]>('/personen');
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    // Refused is an answer. The overview itself notices an ended session.
    if (error.status !== 401 && error.status !== 403) peopleFailure.value = error.message;
  }
}

/** An ended session signs out, unless that would throw away a form that was sent. */
function signedOut(): void {
  if (form.value.kind === 'clean') emit('signed-out');
}

function startRecording(): void {
  justRecorded.value = false;
  recording.value = true;
}

function recorded(dropped: boolean): void {
  reasonDropped.value = dropped;
  recording.value = false;
  justRecorded.value = true;
  void load();
}

/** Stops as soon as another year is asked for, so no answer for a year that was left is shown. */
async function fetchYear(asked: number, turn: number): Promise<void> {
  const path = `/begrotingen/${String(asked)}`;
  try {
    if (turn !== latest) return;
    const budget = await request<Budget>(path);
    if (turn !== latest) return;
    const claims = await request<Claim[]>(`${path}/claims`);
    if (turn !== latest) return;
    const grants = await request<Grant[]>(`${path}/toekenningen`);
    if (turn !== latest) return;
    overview.value = { year: asked, budget, claims, grants };
    if (askedYear() === null && holdsNothing(claims, grants)) searchNearby(asked, turn);
    known.value = { year: asked, claims };
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    if (turn !== latest) return;
    if (error.status === 401 && form.value.kind !== 'clean') {
      failure.value = 'Je bent niet meer ingelogd. Log in in een ander tabblad en probeer het hier opnieuw.';
    } else if (error.status === 401) emit('signed-out');
    else if (error.status === 403) withoutRole.value = true;
    else failure.value = error.message;
  }
}

function show(other: number): void {
  history.pushState(null, '', `?jaar=${String(other)}`);
  year.value = other;
}

function followAddress(): void {
  year.value = yearInAddress();
}

watch(year, () => {
  justRecorded.value = false;
  return load();
});
onMounted(() => {
  window.addEventListener('popstate', followAddress);
  const loaded = load();
  void inTurn(findPeople);
  return loaded;
});
onUnmounted(() => {
  latest += 1;
  window.removeEventListener('popstate', followAddress);
});

const groups = computed(() => claimGroups(overview.value?.claims ?? []));
// Grants of other years come along without counting.
const grants = computed(() => (overview.value?.grants ?? []).filter((grant) => grant.telt_mee));
const empty = computed(() => grants.value.length === 0 && overview.value?.claims.length === 0);
const NO_ROLE = 'Je hebt nog geen rol. Vraag de beheerder om een rol.';
const nothingRecorded = (of: number) => `Voor ${String(of)} is nog niets vastgelegd`;
// What people come for, as the API gave it. Without an amount for this reader the heading only names the year.
const headline = computed(() => {
  const budget = empty.value ? undefined : overview.value?.budget;
  if (budget?.tekort) return `Tekort van ${euros(budget.tekort)} in ${String(year.value)}`;
  // Nothing to spend and nothing left is what a year with only an expected grant gives.
  const nothingToSay = budget?.budget === 0 && budget.beschikbaar === 0;
  if (budget?.beschikbaar === undefined || nothingToSay) return `Budget ${String(year.value)}`;
  return `Nog ${euros(budget.beschikbaar)} beschikbaar in ${String(year.value)}`;
});
// The API leaves an amount out without saying so, so the screen says it.
const partial = computed(() => {
  if (!overview.value || empty.value) return false;
  const { budget, claims } = overview.value;
  return [
    budget.budget,
    budget.geclaimd,
    budget.voorzien,
    budget.beschikbaar,
    ...claims.flatMap((claim) => [claim.geclaimd, claim.voorzien]),
    ...grants.value.map((grant) => grant.bedrag),
  ].includes(undefined);
});
const firstStep = computed(() =>
  props.person.rol === 'beheerder'
    ? `De eerste stap is de toekenning en de begrotingsregels van ${String(year.value)} vastleggen. Daar is nog geen scherm voor.`
    : undefined,
);

// A failure is a banner that announces itself. The rest is said here, in a region that is always there.
const announcement = computed(() => {
  if (withoutRole.value) return NO_ROLE;
  if (form.value.kind === 'unfinished' && !recording.value) return form.value.notice;
  if (!overview.value) return '';
  if (empty.value) return nothingRecorded(overview.value.year);
  const fetched = `Budget ${String(overview.value.year)} is opgehaald`;
  return justRecorded.value ? `De opdracht of uitgave is vastgelegd. ${fetched}` : fetched;
});
const reasons = computed(() =>
  (overview.value?.budget.redenen ?? []).flatMap((reason) => {
    if (reason.toelichting === undefined) return [];
    const claim = overview.value?.claims.find((other) => other.claim === reason.claim);
    return [{ id: `${reason.claim} ${reason.reden}`, text: reason.toelichting, claim: claim && claimName(claim) }];
  }),
);

interface Figure {
  label: string;
  amount: string;
  behind: string | undefined;
}

/** The totals of the API, each with where to find what is behind it. A missing one has no row. */
const figures = computed<Figure[]>(() => {
  const budget = overview.value?.budget;
  if (!budget) return [];
  const anchor = (id: string) => (groups.value.some((group) => group.id === id) ? `#${id}` : undefined);
  const rows = [
    { label: 'Budget', cents: budget.budget, behind: grants.value.length ? '#toekenningen' : undefined },
    { label: 'Geclaimd', cents: budget.geclaimd, behind: anchor('geclaimd') },
    { label: 'Voorzien', cents: budget.voorzien, behind: anchor('voorzien') },
  ];
  return rows.flatMap(({ label, cents, behind }) =>
    cents === undefined ? [] : [{ label, amount: euros(cents), behind }],
  );
});

function grantDetails(grant: Grant): string {
  const details = [grant.incidenteel ? 'Eenmalig' : 'Structureel'];
  if (grant.einddatum) details.push(`tot en met ${day(grant.einddatum)}`);
  // An indicative amount stands apart from the one that counts.
  if (grant.indicatief_bedrag) details.push(`indicatief ${euros(grant.indicatief_bedrag)}, telt niet mee`);
  return details.join(', ');
}
</script>

<template>
  <nldd-simple-section>
    <nldd-title slot="header" :heading-level="1" :text="headline"></nldd-title>
    <YearMenu :year="year" @show="show" />
    <nldd-spacer size="24"></nldd-spacer>
    <template v-if="people && !withoutRole">
      <nldd-button :appearance="empty ? 'secondary' : 'primary'" start-icon="plus" text="Opdracht of uitgave vastleggen" @click="startRecording"></nldd-button>
      <nldd-spacer size="24"></nldd-spacer>
    </template>
    <template v-if="peopleFailure && overview">
      <nldd-banner variant="warning" text="Grip kan nu niet nagaan of je opdrachten en uitgaven kunt vastleggen.">
        <nldd-button slot="actions" text="Probeer opnieuw" @click="inTurn(findPeople)"></nldd-button>
      </nldd-banner>
      <nldd-spacer size="24"></nldd-spacer>
    </template>
    <template v-if="form.kind === 'unfinished' && !recording">
      <nldd-banner variant="warning" :text="form.notice">
        <nldd-button slot="actions" text="Ga verder met de opdracht of uitgave" @click="startRecording"></nldd-button>
      </nldd-banner>
      <nldd-spacer size="24"></nldd-spacer>
    </template>
    <template v-if="justRecorded">
      <nldd-banner
        variant="success"
        text="De opdracht of uitgave is vastgelegd"
        :supporting-text="reasonDropped ? 'Een reden was niet nodig, die is niet bewaard.' : undefined"
      ></nldd-banner>
      <nldd-spacer size="24"></nldd-spacer>
    </template>

    <nldd-inline-dialog v-if="withoutRole" :text="NO_ROLE"></nldd-inline-dialog>
    <nldd-banner v-else-if="failure" variant="critical" :text="failure">
      <nldd-button slot="actions" text="Probeer opnieuw" @click="load"></nldd-button>
    </nldd-banner>
    <nldd-inline-dialog v-else-if="!overview" variant="loading" text="Het budget wordt opgehaald"></nldd-inline-dialog>
    <nldd-inline-dialog v-else-if="empty" :text="nothingRecorded(overview.year)" :supporting-text="firstStep">
      <nldd-button
        v-if="nearest"
        slot="actions"
        appearance="primary"
        :text="`Bekijk ${nearest}`"
        @click="show(nearest)"
      ></nldd-button>
    </nldd-inline-dialog>
    <template v-else>
      <template v-if="overview.budget.tekort">
        <nldd-banner
          variant="critical"
          :text="overview.budget.reden_ontbreekt ? 'De reden van het tekort ontbreekt nog' : 'Meer geclaimd en voorzien dan het budget'"
        >
          <nldd-rich-text v-if="reasons.length">
            <p v-for="reason in reasons" :key="reason.id">
              <template v-if="reason.claim">{{ reason.claim }}: </template>{{ reason.text }}
            </p>
          </nldd-rich-text>
        </nldd-banner>
        <nldd-spacer size="24"></nldd-spacer>
      </template>

      <template v-if="partial">
        <nldd-rich-text>
          <p>Niet alle bedragen worden aan je getoond.</p>
        </nldd-rich-text>
        <nldd-spacer size="12"></nldd-spacer>
      </template>

      <nldd-list v-if="figures.length" appearance="box-tinted" accessible-label="Totalen">
        <nldd-list-item v-for="figure in figures" :key="figure.label" :href="figure.behind">
          <nldd-text-cell min-width="min-content" :text="figure.label"></nldd-text-cell>
          <nldd-spacer-cell size="12"></nldd-spacer-cell>
          <nldd-text-cell
            width="fit-content"
            horizontal-alignment="right"
            :text="figure.amount"
          ></nldd-text-cell>
          <nldd-spacer-cell size="12"></nldd-spacer-cell>
          <nldd-icon-cell :icon="figure.behind ? 'chevron-down' : undefined" size="20" color="secondary"></nldd-icon-cell>
        </nldd-list-item>
      </nldd-list>
    </template>
  </nldd-simple-section>

  <template v-if="overview && !empty">
    <nldd-simple-section v-for="group in groups" :key="group.id">
      <nldd-title slot="header" :id="group.id" :heading-level="2" size="display-4" :text="group.title"></nldd-title>
      <nldd-list :accessible-label="group.title">
        <nldd-list-item v-for="row in group.rows" :key="row.id">
          <nldd-text-cell min-width="120px">
            <p>{{ row.title }}</p>
            <p slot="supporting-text">
              {{ row.details }}
              <template v-if="row.orderToFollow">
                <br />
                <nldd-badge color="warning" text="Opdracht volgt nog"></nldd-badge>
              </template>
              <template v-if="row.recordedLate">
                <br />
                <nldd-badge color="neutral" text="Vastgelegd na het jaar"></nldd-badge>
              </template>
            </p>
          </nldd-text-cell>
          <template v-if="row.amount">
            <nldd-spacer-cell size="12"></nldd-spacer-cell>
            <nldd-text-cell width="fit-content" horizontal-alignment="right" :text="row.amount"></nldd-text-cell>
          </template>
        </nldd-list-item>
      </nldd-list>
    </nldd-simple-section>

    <nldd-simple-section v-if="grants.length">
      <nldd-title slot="header" id="toekenningen" :heading-level="2" size="display-4" text="Toekenningen"></nldd-title>
      <nldd-list accessible-label="Toekenningen">
        <nldd-list-item v-for="grant in grants" :key="grant.toekenning">
          <nldd-text-cell min-width="120px" :supporting-text="grantDetails(grant)">
            <p>{{ grant.omschrijving ?? 'Toekenning' }}</p>
          </nldd-text-cell>
          <nldd-spacer-cell size="12"></nldd-spacer-cell>
          <nldd-text-cell
            v-if="grant.bedrag !== undefined"
            width="fit-content"
            horizontal-alignment="right"
            :text="euros(grant.bedrag)"
          ></nldd-text-cell>
        </nldd-list-item>
      </nldd-list>
      <template v-if="overview.budget.vervalt_na_dit_jaar">
        <nldd-spacer size="12"></nldd-spacer>
        <nldd-rich-text>
          <p>Na {{ overview.year }} vervalt {{ euros(overview.budget.vervalt_na_dit_jaar) }}.</p>
        </nldd-rich-text>
      </template>
    </nldd-simple-section>
  </template>

  <ClaimSheet
    v-if="people"
    :open="recording"
    :year="year"
    :people="people"
    :claims="known.claims"
    :claims-year="known.year"
    @state="form = $event"
    @close="recording = false"
    @recorded="recorded"
    @changed="load"
    @signed-out="signedOut"
  />

  <nldd-visually-hidden role="status">{{ announcement }}</nldd-visually-hidden>
</template>
