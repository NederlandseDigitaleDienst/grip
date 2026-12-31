<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, shallowRef, watch } from 'vue';

import AmountList, { type Figure } from './AmountList.vue';
import { ApiError, type Budget, type Claim, type Grant, type Person, request } from './api';
import BasisSheet from './BasisSheet.vue';
import ClaimSheet from './ClaimSheet.vue';
import { claimGroups, claimName, type ClaimRow } from './claims';
import { day, euros } from './format';
import GrantSheet from './GrantSheet.vue';
import { sameAnswer, useLiveRefresh } from './live';
import { holdsNothing, nearestYear } from './nearest';
import { usePeople } from './people';
import type { FormState } from './recording';
import { awaits, type ExpenseRequest, requestAddress } from './requests';
import { inTurn } from './turn';
import { tabAddress, useYear } from './year';
import YearHeader from './YearHeader.vue';
import { askedYear } from './years';

defineProps<{ person: Person }>();
const emit = defineEmits<{ 'signed-out': [] }>();

const { year, show } = useYear('overzicht');

interface Overview {
  year: number;
  budget: Budget;
  claims: Claim[];
  grants: Grant[];
}

const overview = shallowRef<Overview | null>(null);
const failure = ref('');
const withoutRole = ref(false);
// Whether what is shown came in the place of something else, without being asked for.
const updated = ref(false);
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
function load(): Promise<boolean> {
  latest += 1;
  overview.value = null;
  nearest.value = null;
  failure.value = '';
  withoutRole.value = false;
  updated.value = false;
  document.title = `Budget ${String(year.value)} - Grip`;
  return fetchYear((message) => {
    failure.value = message;
  });
}

const { people, peopleFailure, findPeople } = usePeople();

// How many requests wait for this person, and which claims have a request without a decision.
const waiting = ref(0);
const undecided = shallowRef<string[]>([]);
async function findWaiting(): Promise<void> {
  try {
    const requests = await request<ExpenseRequest[]>('/aanvragen');
    waiting.value = requests.filter((one) => one.wacht_op_jou).length;
    undecided.value = requests.filter(awaits).map((one) => one.claim);
  } catch (error) {
    // The line is extra, so without an answer the overview stands as it is.
    if (!(error instanceof ApiError)) throw error;
  }
}
const waitingText = computed(() =>
  waiting.value === 1 ? 'Er wacht 1 aanvraag op je' : `Er wachten ${String(waiting.value)} aanvragen op je`,
);
const recording = ref(false);
const justRecorded = ref(false);
const known = shallowRef<{ year: number; claims: Claim[] }>({ year: 0, claims: [] });
const form = shallowRef<FormState>({ kind: 'clean' });
const reasonDropped = ref(false);
// The claim that a basis is added to, with a panel of its own.
const basisClaim = shallowRef<Claim | null>(null);
// The year that the claim was chosen in, which is not the one on the screen while a form is kept.
const basisYear = ref(0);
const addingBasis = ref(false);
const basisForm = shallowRef<FormState>({ kind: 'clean' });
const basisRecorded = ref(false);
const granting = ref(false);
const grantForm = shallowRef<FormState>({ kind: 'clean' });
// The year of the grant that was just recorded, which is not the one on the screen when its form was kept.
const grantRecorded = ref<number | null>(null);
// Whether something is being filled in that may not be thrown away, and whether a panel is open.
const atRisk = () => [form, basisForm, grantForm].some((one) => one.value.kind !== 'clean');
const inPanel = () => recording.value || addingBasis.value || granting.value;

/** An ended session signs out, unless that would throw away a form that was sent. */
function signedOut(): void {
  if (!atRisk()) emit('signed-out');
}

function forgetOutcomes(): void {
  justRecorded.value = false;
  basisRecorded.value = false;
  grantRecorded.value = null;
}

function startGrant(): void {
  forgetOutcomes();
  granting.value = true;
}

function recordedGrant(of: number): void {
  granting.value = false;
  grantRecorded.value = of;
  void load();
}

function startRecording(): void {
  forgetOutcomes();
  recording.value = true;
}

function recorded(dropped: boolean): void {
  reasonDropped.value = dropped;
  recording.value = false;
  justRecorded.value = true;
  void load();
}

/** While a form is kept, only its own claim opens the panel: another one would show that form. */
function opensBasis(row: ClaimRow): boolean {
  if (!people.value || !row.extendable) return false;
  return basisForm.value.kind === 'clean' || row.id === basisClaim.value?.claim;
}

function startBasis(row: ClaimRow): void {
  if (!opensBasis(row)) return;
  forgetOutcomes();
  basisClaim.value = overview.value?.claims.find((claim) => claim.claim === row.id) ?? null;
  basisYear.value = year.value;
  addingBasis.value = basisClaim.value !== null;
}

function addedBasis(): void {
  addingBasis.value = false;
  basisRecorded.value = true;
  void load();
}

/**
 * Stops as soon as another year is asked for, so no answer for a year that was left is shown. Tells whether what is
 * shown is up to date now, also when a newer load takes care of that.
 */
function fetchYear(failed: (message: string) => void, stop = () => false): Promise<boolean> {
  const asked = year.value;
  const turn = latest;
  const left = () => turn !== latest || stop();
  const path = `/begrotingen/${String(asked)}`;
  return inTurn(async () => {
    try {
      await started;
      if (left()) return turn !== latest;
      const budget = await request<Budget>(path);
      if (left()) return turn !== latest;
      const claims = await request<Claim[]>(`${path}/claims`);
      if (left()) return turn !== latest;
      const grants = await request<Grant[]>(`${path}/toekenningen`);
      if (left()) return turn !== latest;
      failure.value = '';
      withoutRole.value = false;
      // Its own turn, after what the screen itself asks.
      void inTurn(findWaiting);
      if (askedYear() === null && holdsNothing(claims, grants)) searchNearby(asked, turn);
      const answer = { year: asked, budget, claims, grants };
      if (sameAnswer(overview.value, answer)) return true;
      updated.value = overview.value !== null;
      overview.value = answer;
      known.value = { year: asked, claims };
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      if (left()) return turn !== latest;
      if (error.status === 401 && atRisk()) {
        failure.value = 'Je bent niet meer ingelogd. Log in in een ander tabblad en probeer het hier opnieuw.';
      } else if (error.status === 401) emit('signed-out');
      else if (error.status === 403) {
        overview.value = null;
        withoutRole.value = true;
      } else {
        failed(error.message);
        return false;
      }
    }
    return true;
  });
}

// What is shown stays when this fails. Nothing is read behind the panel, because an ended session would close it.
const started = useLiveRefresh(
  () =>
    fetchYear(
      () => undefined,
      inPanel,
    ),
  inPanel,
);
watch(year, () => {
  forgetOutcomes();
  return load();
});
onMounted(() => {
  const loaded = load();
  void inTurn(findPeople);
  return loaded;
});
onUnmounted(() => {
  latest += 1;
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
const FIRST_STEP = 'De eerste stap is de toekenning vastleggen. Daarna verdeel je het budget in de planning.';

// Named with the claim, because the panel is closed by now.
const basisDone = computed(() => {
  const to = basisClaim.value ? ` bij ${claimName(basisClaim.value)}` : '';
  return `Toezegging, offerte of opdrachtbrief vastgelegd${to}`;
});

// A failure is a banner that announces itself. The rest is said here, in a region that is always there.
const announcement = computed(() => {
  if (withoutRole.value) return NO_ROLE;
  if (form.value.kind === 'unfinished' && !recording.value) return form.value.notice;
  if (basisForm.value.kind === 'unfinished' && !addingBasis.value) return basisForm.value.notice;
  if (grantForm.value.kind === 'unfinished' && !granting.value) return grantForm.value.notice;
  if (!overview.value) return '';
  if (empty.value) return nothingRecorded(overview.value.year);
  const fetched = `Budget ${String(overview.value.year)} is ${updated.value ? 'bijgewerkt' : 'opgehaald'}`;
  if (grantRecorded.value) return `De toekenning is vastgelegd. ${fetched}`;
  if (basisRecorded.value) return `${basisDone.value}. ${fetched}`;
  return justRecorded.value ? `De opdracht of uitgave is vastgelegd. ${fetched}` : fetched;
});
const reasons = computed(() =>
  (overview.value?.budget.redenen ?? []).flatMap((reason) => {
    if (reason.toelichting === undefined) return [];
    const claim = overview.value?.claims.find((other) => other.claim === reason.claim);
    return [{ id: `${reason.claim} ${reason.reden}`, text: reason.toelichting, claim: claim && claimName(claim) }];
  }),
);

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
    <YearHeader part="overzicht" title="Budget" :heading="headline" :year="year" @show="show">
      <template v-if="waiting">
        <nldd-banner variant="accent" :text="waitingText">
          <nldd-button slot="actions" text="Bekijk aanvragen" :href="tabAddress('aanvragen', year)"></nldd-button>
        </nldd-banner>
        <nldd-spacer size="24"></nldd-spacer>
      </template>
    </YearHeader>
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
    <template v-if="basisForm.kind === 'unfinished' && !addingBasis">
      <nldd-banner variant="warning" :text="basisForm.notice">
        <nldd-button slot="actions" text="Ga verder met vastleggen" @click="addingBasis = true"></nldd-button>
      </nldd-banner>
      <nldd-spacer size="24"></nldd-spacer>
    </template>
    <template v-if="grantForm.kind === 'unfinished' && !granting">
      <nldd-banner variant="warning" :text="grantForm.notice">
        <nldd-button slot="actions" text="Ga verder met de toekenning" @click="startGrant"></nldd-button>
      </nldd-banner>
      <nldd-spacer size="24"></nldd-spacer>
    </template>
    <template v-if="grantRecorded">
      <nldd-banner variant="success" text="De toekenning is vastgelegd">
        <nldd-button slot="actions" text="Naar de planning" :href="tabAddress('planning', grantRecorded)"></nldd-button>
      </nldd-banner>
      <nldd-spacer size="24"></nldd-spacer>
    </template>
    <template v-if="basisRecorded">
      <nldd-banner variant="success" :text="basisDone"></nldd-banner>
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
    <nldd-inline-dialog
      v-else-if="empty"
      :text="nothingRecorded(overview.year)"
      :supporting-text="people ? FIRST_STEP : undefined"
    >
      <nldd-button
        v-if="people"
        slot="actions"
        appearance="primary"
        start-icon="plus"
        text="Toekenning vastleggen"
        @click="startGrant"
      ></nldd-button>
      <nldd-button
        v-if="nearest"
        slot="actions"
        :appearance="people ? 'secondary' : 'primary'"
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

      <AmountList v-if="figures.length" :figures="figures" />
    </template>
  </nldd-simple-section>

  <template v-if="overview && !empty">
    <nldd-simple-section v-for="group in groups" :key="group.id">
      <nldd-title slot="header" :id="group.id" :heading-level="2" size="display-4" :text="group.title"></nldd-title>
      <nldd-list :accessible-label="group.title">
        <nldd-list-item
          v-for="row in group.rows"
          :key="row.id"
          :button="opensBasis(row) || undefined"
          @click="startBasis(row)"
        >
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
          <template v-if="people">
            <nldd-spacer-cell size="12"></nldd-spacer-cell>
            <nldd-icon-cell
              :icon="opensBasis(row) ? 'chevron-right' : undefined"
              size="20"
              color="secondary"
            ></nldd-icon-cell>
          </template>
        </nldd-list-item>
      </nldd-list>
    </nldd-simple-section>

    <nldd-simple-section v-if="grants.length || people">
      <nldd-title slot="header" id="toekenningen" :heading-level="2" size="display-4" text="Toekenningen"></nldd-title>
      <nldd-list v-if="grants.length" accessible-label="Toekenningen">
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
      <template v-if="people">
        <nldd-spacer size="12"></nldd-spacer>
        <nldd-button appearance="secondary" start-icon="plus" text="Toekenning vastleggen" @click="startGrant"></nldd-button>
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
  <GrantSheet
    v-if="people"
    :open="granting"
    :year="year"
    @state="grantForm = $event"
    @close="granting = false"
    @recorded="recordedGrant"
    @changed="load"
  />
  <BasisSheet
    v-if="people && basisClaim"
    :open="addingBasis"
    :year="basisYear"
    :claim="basisClaim"
    :waits-for="
      undecided.includes(basisClaim.claim)
        ? requestAddress(basisYear, { kind: 'aanvraag', id: basisClaim.claim })
        : ''
    "
    @state="basisForm = $event"
    @close="addingBasis = false"
    @recorded="addedBasis"
    @changed="load"
    @signed-out="signedOut"
  />

  <nldd-visually-hidden role="status">{{ announcement }}</nldd-visually-hidden>
</template>
