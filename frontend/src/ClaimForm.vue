<script setup lang="ts">
import { computed, nextTick, onUnmounted, reactive, ref, shallowRef, useTemplateRef, watch } from 'vue';

import {
  ApiError,
  type Budget,
  type BudgetLine,
  type Claim,
  type Organisation,
  type Person,
  type Planning,
  type Preview,
  request,
  UNREADABLE,
} from './api';
import { cents, euros } from './format';
import { type FormState, writer } from './recording';
import { inTurn } from './turn';

const props = defineProps<{ year: number; people: Person[]; claims: Claim[] }>();
const emit = defineEmits<{ state: [FormState]; recorded: [reasonDropped: boolean]; discard: []; 'signed-out': [] }>();

const KINDS = [
  { value: 'opdracht', label: 'Opdracht' },
  { value: 'uitgave', label: 'Uitgave' },
];
/** What there is of this kind, in a sentence. */
function basisName(kind: string): string {
  if (kind.endsWith('offerte')) return 'offerte';
  return kind === 'toezegging' || kind === 'opdrachtbrief' ? kind : 'toezegging, offerte of opdrachtbrief';
}

const BASES = [
  { value: '', label: 'Alleen een schatting' },
  { value: 'toezegging', label: 'Toezegging' },
  { value: 'uitgebrachte_offerte', label: 'Offerte uitgebracht' },
  { value: 'aanvaarde_offerte', label: 'Offerte aanvaard' },
  { value: 'opdrachtbrief', label: 'Opdrachtbrief' },
];
// The choice for a claim without a budget line, so that none is never what was not chosen.
const NO_LINE = 'geen';
const AMOUNT = 'Vul een bedrag in, zoals 1.250,50.';
const AMOUNT_HELP = "In euro's, zoals 1.250,50";
// Signing out here would throw away what is being typed.
const SIGNED_OUT = 'Je bent niet meer ingelogd. Log in in een ander tabblad en probeer het hier opnieuw.';

const claim = reactive({
  description: '',
  kind: 'opdracht',
  line: '',
  estimate: '',
  requester: '',
  contractor: '',
  holder: '',
  paidFrom: '',
  source: '',
});
const basis = reactive({ kind: '', amount: '', promised: '', recorded: '', source: '' });
const periods = ref<{ id: number; begin: string; end: string; amount: string }[]>([]);
const reason = ref('');
let lastPeriod = 0;

// Every name a person or a claim came with. The screen does not ask /organisaties yet.
const organisations = computed<Organisation[]>(() => {
  const found = new Map<string, string>();
  for (const person of props.people) {
    for (const role of person.rollen) found.set(role.organisatie.id, role.organisatie.naam);
  }
  for (const other of props.claims) {
    if (other.opdrachtnemer && other.opdrachtnemer_naam) found.set(other.opdrachtnemer, other.opdrachtnemer_naam);
  }
  return [...found].map(([id, naam]) => ({ id, naam })).sort((a, b) => a.naam.localeCompare(b.naam, 'nl'));
});
const assignments = computed(() => props.claims.filter((other) => other.soort === 'opdracht' && other.telt_mee));
const paidFrom = computed(() => (claim.kind === 'uitgave' && claim.paidFrom ? claim.paidFrom : null));

const write = writer();
const busy = ref(false);
// The outcome of the last write is not known, so only the same request may go out again.
const unsure = ref(false);
const recordedClaim = ref<string | null>(null);
// What is recorded is not changed here: other content would be recorded beside it.
const recordedBasis = ref(false);
const recordedPeriods = ref(false);
// The budget says that the reason for a shortfall is missing, after the claim was recorded.
const asksReason = ref(false);
const reasonSent = ref(false);
// A reason that may have arrived has to be sent again, whatever the budget says by then.
const reasonStarted = ref(false);
// Set when Grip says that it recorded something and that it is not to be sent again.
const stopped = ref(false);
const failure = ref('');
const signedOut = ref(false);
const errors = ref<Record<string, string>>({});

const claimLocked = computed(() => busy.value || unsure.value || recordedClaim.value !== null);
const restLocked = computed(() => busy.value || unsure.value || asksReason.value);
const basisLocked = computed(() => restLocked.value || recordedBasis.value);
const periodsLocked = computed(() => restLocked.value || recordedPeriods.value);

/* The budget lines of the year to choose from. */

const lines = shallowRef<BudgetLine[] | null>(null);
const linesFailure = ref('');
const dropdown = useTemplateRef<HTMLElement>('dropdown');
const fetching = useTemplateRef<HTMLElement>('fetching');
const retry = useTemplateRef<HTMLElement>('retry');
let gone = false;

function findLines(): void {
  linesFailure.value = '';
  void inTurn(async () => {
    if (gone) return;
    let found: BudgetLine[] | null = null;
    let failed = '';
    try {
      found = (await request<Planning>(`/begrotingen/${String(props.year)}/planning`)).regels;
    } catch (error) {
      if (!(error instanceof ApiError)) {
        console.error(error);
        failed = UNREADABLE;
      } else failed = error.status === 401 ? SIGNED_OUT : error.message;
    }
    // The message that has the focus goes away now, and the focus would go with it.
    const waitedOn = fetching.value !== null && document.activeElement === fetching.value;
    lines.value = found;
    linesFailure.value = failed;
    // Not before the next frame: a banner that was just added still hides its button.
    if (waitedOn) requestAnimationFrame(() => (retry.value ?? dropdown.value)?.focus());
  });
}
findLines();

/** The button that was pressed goes away with its banner, so the focus goes to what comes in its place. */
async function findLinesAgain(): Promise<void> {
  findLines();
  await nextTick();
  fetching.value?.focus();
}

const lineName = (line: BudgetLine) => `${line.omschrijving ?? 'Begrotingsregel'}${line.functie ? ' (functie)' : ''}`;
const noLines = computed(() => (linesFailure.value ? 'Niet opgehaald' : 'Wordt opgehaald'));
const lineProblem = computed(() => {
  if (linesFailure.value) return 'De begrotingsregels zijn niet opgehaald. Haal ze eerst opnieuw op.';
  if (!lines.value) return 'De begrotingsregels worden nog opgehaald. Leg het vast als ze er zijn.';
  return 'Kies een begrotingsregel, of Geen begrotingsregel.';
});

/* What the claim would do to the budget. */

const preview = shallowRef<Preview | null>(null);
const previewFailure = ref('');
const previewing = ref(false);
let question = 0;
let timer: ReturnType<typeof setTimeout> | undefined;

const asked = computed(() => {
  const estimate = cents(claim.estimate);
  if (estimate === undefined) return null;
  return JSON.stringify({ begrotingsjaar: props.year, soort: claim.kind, schatting: estimate, betaald_uit: paidFrom.value });
});

watch(asked, (body) => {
  clearTimeout(timer);
  const turn = ++question;
  preview.value = null;
  previewFailure.value = '';
  previewing.value = body !== null;
  if (body === null || recordedClaim.value !== null) return;
  // Not for every key that is pressed: each answer takes a computation of the whole year.
  timer = setTimeout(() => {
    void inTurn(async () => {
      // A save can have gone first, and then the claim can be in the budget already.
      if (turn !== question || recordedClaim.value !== null || unsure.value) return;
      try {
        const answer = await request<Preview>('/claims/voorvertoning', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body,
        });
        if (turn === question) preview.value = answer;
      } catch (error) {
        if (turn !== question) return;
        if (!(error instanceof ApiError)) {
          console.error(error);
          previewFailure.value = UNREADABLE;
        } else if (error.status === 401) emit('signed-out');
        else previewFailure.value = error.message;
      }
      if (turn === question) previewing.value = false;
    });
  }, 500);
});
onUnmounted(() => {
  gone = true;
  clearTimeout(timer);
  question += 1;
});

const outcome = computed(() => {
  const answer = preview.value;
  if (!answer) return '';
  if (!answer.telt_mee) return 'Deze uitgave telt niet apart mee, omdat ze uit een opdracht wordt betaald.';
  if (answer.tekort) return `Daarna is er een tekort van ${euros(answer.tekort)}.`;
  return answer.beschikbaar === undefined ? '' : `Daarna is ${euros(answer.beschikbaar)} beschikbaar.`;
});
const showReason = computed(() => asksReason.value || preview.value?.reden_nodig === true || reason.value !== '');

/* Saving. */

function check(): Record<string, string> {
  const wrong: Record<string, string> = {};
  const need = (field: string, filled: unknown, message: string) => {
    if (!filled) wrong[field] = message;
  };
  if (asksReason.value) {
    need('reason', reason.value.trim(), 'Vul de reden in.');
    return wrong;
  }
  need('description', claim.description.trim(), 'Vul een omschrijving in.');
  need('line', claim.line, lineProblem.value);
  need('estimate', cents(claim.estimate) !== undefined, AMOUNT);
  need('requester', claim.requester, 'Kies een aanvrager.');
  need('contractor', claim.contractor, 'Kies een opdrachtnemer.');
  need('holder', claim.holder, 'Kies een budgethouder.');
  need('source', claim.source.trim(), 'Vul in waar de opdracht of uitgave uit blijkt.');
  if (basis.kind) {
    need('basisAmount', cents(basis.amount) !== undefined, AMOUNT);
    need('basisSource', basis.source.trim(), `Vul in waar de ${basisName(basis.kind)} uit blijkt.`);
    if (basis.kind === 'toezegging') need('promised', basis.promised, 'Vul de dag van de toezegging in, zoals 01-03-2027.');
    if (basis.kind === 'aanvaarde_offerte' || basis.kind === 'opdrachtbrief') {
      need('recorded', basis.recorded, 'Vul de dag van vastlegging in, zoals 01-03-2027.');
    }
  }
  for (const period of periods.value) {
    need(`begin-${String(period.id)}`, period.begin, 'Vul de eerste dag in, zoals 01-03-2027.');
    need(`end-${String(period.id)}`, period.end, 'Vul de laatste dag in, zoals 01-03-2027.');
    need(`amount-${String(period.id)}`, cents(period.amount) !== undefined, AMOUNT);
  }
  const days = ['promised', 'recorded'];
  for (const period of periods.value) days.push(`begin-${String(period.id)}`, `end-${String(period.id)}`);
  for (const field of days) {
    // The field gives no value for a day that does not exist, which would pass for no day at all.
    const input = form.value?.querySelector<HTMLElement & { validity?: ValidityState }>(`[data-field="${field}"]`);
    if (input?.validity?.badInput) wrong[field] = 'Deze dag bestaat niet. Vul een dag in zoals 01-03-2027.';
  }
  return wrong;
}

const text = (soort: 'claim' | 'bron' | 'reden', inhoud: string) => write('/teksten', { soort, inhoud: inhoud.trim() });

async function recordReason(id: string): Promise<void> {
  const reden = await text('reden', reason.value);
  const bron = await text('bron', claim.source);
  await write(`/claims/${id}/redenen`, { begrotingsjaar: props.year, reden, bron });
  reasonSent.value = true;
}

/** The claim, its basis and its periods, one write after another. What succeeded before is not sent again. */
async function record(): Promise<string> {
  let id = recordedClaim.value;
  if (id === null) {
    const identifier = await text('claim', claim.description);
    await write('/claims', {
      claim: identifier,
      soort: claim.kind,
      begrotingsjaar: props.year,
      schatting: cents(claim.estimate),
      aanvrager: claim.requester,
      opdrachtnemer: claim.contractor,
      budgethouder: claim.holder,
      begrotingsregel: claim.line === NO_LINE ? null : claim.line,
      betaald_uit: paidFrom.value,
      bron: await text('bron', claim.source),
    });
    id = recordedClaim.value = identifier;
  }
  if (basis.kind && !recordedBasis.value) {
    const content: Record<string, unknown> = {
      soort: basis.kind,
      bedrag: cents(basis.amount),
      bron: await text('bron', basis.source),
    };
    if (basis.kind === 'toezegging') {
      content.dag_van_toezegging = basis.promised;
      content.dag_van_vastlegging = basis.recorded || null;
    } else if (basis.kind !== 'uitgebrachte_offerte') content.dag_van_vastlegging = basis.recorded;
    await write(`/claims/${id}/grondslagen`, content);
    recordedBasis.value = true;
  }
  if (periods.value.length && !recordedPeriods.value) {
    await write(`/claims/${id}/betaalperioden`, {
      perioden: periods.value.map((period) => ({ begin: period.begin, eind: period.end, bedrag: cents(period.amount) })),
      bron: await text('bron', basis.kind ? basis.source : claim.source),
    });
    recordedPeriods.value = true;
  }
  return id;
}

/** Whether the budget still lacks the reason, or nothing when Grip cannot tell. A claim that does not count cannot have one. */
async function reasonMissing(): Promise<boolean | undefined> {
  if (preview.value?.telt_mee === false) return false;
  try {
    return (await request<Budget>(`/begrotingen/${String(props.year)}`)).reden_ontbreekt === true;
  } catch (error) {
    console.error(error);
    return undefined;
  }
}

/** What is left after the claim and its parts. True when the form is finished. */
async function finish(id: string): Promise<{ done: boolean; reasonDropped: boolean }> {
  const filled = reason.value.trim() !== '';
  if (reasonSent.value) return { done: true, reasonDropped: false };
  // Asked before the reason is sent: one that is not needed would be refused.
  const missing = reasonStarted.value ? true : await reasonMissing();
  if (filled && missing !== false) {
    reasonStarted.value = true;
    await recordReason(id);
    return { done: true, reasonDropped: false };
  }
  asksReason.value = !filled && missing === true;
  return { done: !asksReason.value, reasonDropped: filled };
}

const form = useTemplateRef<HTMLFormElement>('form');

/** What the overview says about a form that is closed before it was finished. */
function notice(): string {
  if (asksReason.value) return 'De opdracht of uitgave is vastgelegd. De reden van het tekort ontbreekt nog.';
  if (stopped.value) return 'Niet alles van de opdracht of uitgave is goed gecontroleerd.';
  if (unsure.value) return 'Het is niet zeker of de opdracht of uitgave helemaal is vastgelegd.';
  if (recordedClaim.value !== null) return 'De opdracht of uitgave is vastgelegd, maar nog niet alles erbij.';
  return 'De opdracht of uitgave is nog niet vastgelegd.';
}

async function save(): Promise<void> {
  if (busy.value || stopped.value) return;
  errors.value = check();
  const [first] = Object.keys(errors.value);
  if (first) {
    await nextTick();
    // A dropdown without lines is disabled and takes no focus.
    if (first === 'line' && !lines.value) {
      const there = retry.value ?? fetching.value;
      there?.focus();
      there?.scrollIntoView({ block: 'center' });
    } else form.value?.querySelector<HTMLElement>(`[data-field="${first}"]`)?.focus();
    return;
  }
  busy.value = true;
  failure.value = '';
  emit('state', { kind: 'busy' });
  let outcome = { done: false, reasonDropped: false };
  try {
    outcome = await inTurn(async () => {
      if (asksReason.value) {
        await recordReason(recordedClaim.value ?? '');
        return { done: true, reasonDropped: false };
      }
      return finish(await record());
    });
    unsure.value = false;
  } catch (error) {
    const status = error instanceof ApiError ? error.status : 0;
    if (!(error instanceof ApiError)) console.error(error);
    failure.value = error instanceof ApiError ? error.message : UNREADABLE;
    signedOut.value = status === 401 || status === 403;
    // Signing in or a role says nothing about what an earlier attempt did.
    if (status !== 401 && status !== 403) unsure.value = status === 0 || status >= 500;
    // Grip says so itself, and then there is nothing to send again (see problems.py).
    stopped.value = status === 502 && failure.value.startsWith('Dit is vastgelegd');
    if (!unsure.value) reasonStarted.value = false;
  } finally {
    busy.value = false;
  }
  if (outcome.done) {
    emit('state', { kind: 'clean' });
    emit('recorded', outcome.reasonDropped);
  } else emit('state', { kind: 'unfinished', notice: notice() });
}

function addPeriod(): void {
  periods.value.push({ id: ++lastPeriod, begin: '', end: '', amount: '' });
}

function removePeriod(id: number): void {
  periods.value = periods.value.filter((period) => period.id !== id);
}

/** A field of the design system gives its value in the detail of the event. */
function value(event: Event): string {
  const detail = (event as CustomEvent<{ value?: string } | null>).detail;
  return detail?.value ?? (event.target as HTMLInputElement).value;
}

/** What a field needs to show what is wrong with it. */
function marked(field: string): Record<string, unknown> {
  const wrong = field in errors.value;
  return { 'data-field': field, invalid: wrong || undefined, unmet: wrong ? `fout-${field}` : undefined };
}

const afterFailure = computed(() => {
  const said: string[] = [];
  const claimStands = recordedClaim.value !== null && !asksReason.value;
  if (claimStands) said.push('De opdracht of uitgave zelf is al vastgelegd.');
  if (stopped.value) said.push('Kijk in het overzicht wat er staat.');
  else if (signedOut.value) said.push('Log in in een ander tabblad en probeer het hier opnieuw.');
  else if (unsure.value) said.push('Probeer je het hier opnieuw, dan komt er niets dubbel in.');
  else if (claimStands) said.unshift('Deze melding gaat over de rest.');
  return said.join(' ') || undefined;
});
// Something went out and did not end well, so the form stays until it is finished or given up.
const unfinished = computed(() => !busy.value && (failure.value !== '' || asksReason.value));
const saveText = computed(() => {
  if (unsure.value) return 'Probeer opnieuw';
  if (asksReason.value) return 'Leg reden vast';
  return recordedClaim.value === null ? 'Leg vast' : 'Leg de rest vast';
});
</script>

<template>
  <nldd-form novalidate>
    <form ref="form" novalidate @submit.prevent="save">
      <nldd-form-section>
        <nldd-form-field label="Omschrijving">
          <nldd-text-field
            v-bind="marked('description')"
            :value="claim.description"
            :maxlength="2000"
            :readonly="claimLocked || undefined"
            @input="claim.description = value($event)"
          ></nldd-text-field>
          <nldd-validation-list>
            <nldd-validation-item id="fout-description">{{ errors.description }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-form-field label="Soort">
          <nldd-radio-button-group name="soort" :disabled="claimLocked || undefined" @change="claim.kind = value($event)">
            <nldd-radio-button-field
              v-for="kind in KINDS"
              :key="kind.value"
              :value="kind.value"
              :label="kind.label"
              :checked="claim.kind === kind.value || undefined"
            ></nldd-radio-button-field>
          </nldd-radio-button-group>
        </nldd-form-field>
        <nldd-form-field
          label="Waar hoort dit bij?"
          supporting-label="Gaat het om een functie, kies dan de regel van die functie"
        >
          <nldd-dropdown ref="dropdown" v-bind="marked('line')" :disabled="claimLocked || !lines || undefined">
            <select v-model="claim.line">
              <option value="">{{ lines ? 'Kies een begrotingsregel' : noLines }}</option>
              <template v-if="lines">
                <option :value="NO_LINE">Geen begrotingsregel</option>
                <option v-for="line in lines" :key="line.begrotingsregel" :value="line.begrotingsregel">
                  {{ lineName(line) }}
                </option>
              </template>
            </select>
          </nldd-dropdown>
          <nldd-validation-list>
            <nldd-validation-item id="fout-line">{{ errors.line ? lineProblem : '' }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-inline-dialog
          v-if="!lines && !linesFailure"
          ref="fetching"
          tabindex="-1"
          variant="loading"
          text="De begrotingsregels worden opgehaald"
        ></nldd-inline-dialog>
        <nldd-banner v-if="linesFailure" variant="critical" :text="linesFailure">
          <nldd-button ref="retry" slot="actions" type="button" text="Probeer opnieuw" @click="findLinesAgain"></nldd-button>
        </nldd-banner>
        <nldd-form-field label="Schatting" :supporting-label="AMOUNT_HELP">
          <nldd-text-field
            v-bind="marked('estimate')"
            :value="claim.estimate"
            keyboard="decimal"
            :readonly="claimLocked || undefined"
            @input="claim.estimate = value($event)"
          ></nldd-text-field>
          <nldd-validation-list>
            <nldd-validation-item id="fout-estimate">{{ errors.estimate }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-form-field label="Aanvrager">
          <nldd-dropdown v-bind="marked('requester')" :disabled="claimLocked || undefined">
            <select v-model="claim.requester">
              <option value="">Kies een persoon</option>
              <option v-for="person in people" :key="person.id" :value="person.id">
                {{ person.naam ?? 'Zonder naam' }}
              </option>
            </select>
          </nldd-dropdown>
          <nldd-validation-list>
            <nldd-validation-item id="fout-requester">{{ errors.requester }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-form-field label="Opdrachtnemer">
          <nldd-dropdown v-bind="marked('contractor')" :disabled="claimLocked || undefined">
            <select v-model="claim.contractor">
              <option value="">Kies een organisatie</option>
              <option v-for="organisation in organisations" :key="organisation.id" :value="organisation.id">
                {{ organisation.naam }}
              </option>
            </select>
          </nldd-dropdown>
          <nldd-validation-list>
            <nldd-validation-item id="fout-contractor">{{ errors.contractor }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-form-field label="Budgethouder">
          <nldd-dropdown v-bind="marked('holder')" :disabled="claimLocked || undefined">
            <select v-model="claim.holder">
              <option value="">Kies een persoon</option>
              <option v-for="person in people" :key="person.id" :value="person.id">
                {{ person.naam ?? 'Zonder naam' }}
              </option>
            </select>
          </nldd-dropdown>
          <nldd-validation-list>
            <nldd-validation-item id="fout-holder">{{ errors.holder }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-form-field v-if="claim.kind === 'uitgave' && assignments.length" label="Betaald uit opdracht" optional>
          <nldd-dropdown :disabled="claimLocked || undefined">
            <select v-model="claim.paidFrom">
              <option value="">Niet uit een opdracht</option>
              <option v-for="other in assignments" :key="other.claim" :value="other.claim">
                {{ other.omschrijving ?? 'Opdracht' }}
              </option>
            </select>
          </nldd-dropdown>
        </nldd-form-field>
        <nldd-form-field label="Bron" supporting-label="Waar de opdracht of uitgave uit blijkt, zoals een mail of een notitie">
          <nldd-text-field
            v-bind="marked('source')"
            :value="claim.source"
            :maxlength="2000"
            :readonly="claimLocked || undefined"
            @input="claim.source = value($event)"
          ></nldd-text-field>
          <nldd-validation-list>
            <nldd-validation-item id="fout-source">{{ errors.source }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
      </nldd-form-section>

      <nldd-form-section>
        <nldd-title slot="header" :heading-level="2" size="display-5" text="Toezegging, offerte of opdrachtbrief"></nldd-title>
        <nldd-form-field label="Wat er ligt">
          <nldd-radio-button-group name="grondslag" :disabled="basisLocked || undefined" @change="basis.kind = value($event)">
            <nldd-radio-button-field
              v-for="kind in BASES"
              :key="kind.value"
              :value="kind.value"
              :label="kind.label"
              :checked="basis.kind === kind.value || undefined"
            ></nldd-radio-button-field>
          </nldd-radio-button-group>
        </nldd-form-field>
        <template v-if="basis.kind">
          <nldd-form-field :label="`Bedrag van de ${basisName(basis.kind)}`" :supporting-label="AMOUNT_HELP">
            <nldd-text-field
              v-bind="marked('basisAmount')"
              :value="basis.amount"
              keyboard="decimal"
              :readonly="basisLocked || undefined"
              @input="basis.amount = value($event)"
            ></nldd-text-field>
            <nldd-validation-list>
              <nldd-validation-item id="fout-basisAmount">{{ errors.basisAmount }}</nldd-validation-item>
            </nldd-validation-list>
          </nldd-form-field>
          <nldd-form-field v-if="basis.kind === 'toezegging'" label="Dag van toezegging">
            <nldd-date-field
              v-bind="marked('promised')"
              :value="basis.promised"
              :readonly="basisLocked || undefined"
              @input="basis.promised = value($event)"
            ></nldd-date-field>
            <nldd-validation-list>
              <nldd-validation-item id="fout-promised">{{ errors.promised }}</nldd-validation-item>
            </nldd-validation-list>
          </nldd-form-field>
          <nldd-form-field
            v-if="basis.kind !== 'uitgebrachte_offerte'"
            label="Dag van vastlegging"
            supporting-label="De dag waarop het op schrift kwam"
            :optional="basis.kind === 'toezegging' || undefined"
          >
            <nldd-date-field
              v-bind="marked('recorded')"
              :value="basis.recorded"
              :readonly="basisLocked || undefined"
              @input="basis.recorded = value($event)"
            ></nldd-date-field>
            <nldd-validation-list>
              <nldd-validation-item id="fout-recorded">{{ errors.recorded }}</nldd-validation-item>
            </nldd-validation-list>
          </nldd-form-field>
          <nldd-form-field :label="`Bron van de ${basisName(basis.kind)}`" supporting-label="Zoals een brief of een offerte">
            <nldd-text-field
              v-bind="marked('basisSource')"
              :value="basis.source"
              :maxlength="2000"
              :readonly="basisLocked || undefined"
              @input="basis.source = value($event)"
            ></nldd-text-field>
            <nldd-validation-list>
              <nldd-validation-item id="fout-basisSource">{{ errors.basisSource }}</nldd-validation-item>
            </nldd-validation-list>
          </nldd-form-field>
        </template>
      </nldd-form-section>

      <nldd-form-section v-if="periods.length || !basisLocked">
        <nldd-title slot="header" :heading-level="2" size="display-5" text="Betaalperioden"></nldd-title>
        <template v-for="(period, index) in periods" :key="period.id">
          <nldd-form-field :label="`Eerste dag van periode ${index + 1}`">
            <nldd-date-field
              v-bind="marked(`begin-${period.id}`)"
              :value="period.begin"
              :readonly="periodsLocked || undefined"
              @input="period.begin = value($event)"
            ></nldd-date-field>
            <nldd-validation-list>
              <nldd-validation-item :id="`fout-begin-${period.id}`">{{ errors[`begin-${period.id}`] }}</nldd-validation-item>
            </nldd-validation-list>
          </nldd-form-field>
          <nldd-form-field :label="`Laatste dag van periode ${index + 1}`">
            <nldd-date-field
              v-bind="marked(`end-${period.id}`)"
              :value="period.end"
              :readonly="periodsLocked || undefined"
              @input="period.end = value($event)"
            ></nldd-date-field>
            <nldd-validation-list>
              <nldd-validation-item :id="`fout-end-${period.id}`">{{ errors[`end-${period.id}`] }}</nldd-validation-item>
            </nldd-validation-list>
          </nldd-form-field>
          <nldd-form-field :label="`Bedrag van periode ${index + 1}`" :supporting-label="AMOUNT_HELP">
            <nldd-text-field
              v-bind="marked(`amount-${period.id}`)"
              :value="period.amount"
              keyboard="decimal"
              :readonly="periodsLocked || undefined"
              @input="period.amount = value($event)"
            ></nldd-text-field>
            <nldd-validation-list>
              <nldd-validation-item :id="`fout-amount-${period.id}`">{{ errors[`amount-${period.id}`] }}</nldd-validation-item>
            </nldd-validation-list>
          </nldd-form-field>
          <nldd-button
            v-if="!periodsLocked"
            type="button"
            appearance="neutral-tinted"
            size="sm"
            :text="`Verwijder periode ${index + 1}`"
            @click="removePeriod(period.id)"
          ></nldd-button>
        </template>
        <nldd-button
          v-if="!periodsLocked"
          type="button"
          appearance="secondary"
          start-icon="plus"
          text="Voeg een periode toe"
          @click="addPeriod"
        ></nldd-button>
      </nldd-form-section>

      <nldd-form-section v-if="recordedClaim === null && !unsure">
        <nldd-title slot="header" :heading-level="2" size="display-5" text="Wat de opdracht of uitgave met het budget doet"></nldd-title>
        <nldd-rich-text role="status">
          <p v-if="outcome">{{ outcome }}</p>
          <p v-else-if="previewFailure">{{ previewFailure }}</p>
          <p v-else-if="previewing">Grip rekent het uit.</p>
          <p v-else>Vul een schatting in om dit te zien.</p>
          <p v-if="outcome && basis.kind">Gerekend met de schatting, niet met het bedrag van de {{ basisName(basis.kind) }}.</p>
        </nldd-rich-text>
      </nldd-form-section>

      <nldd-banner
        v-if="asksReason"
        variant="warning"
        text="De opdracht of uitgave is vastgelegd. De reden van het tekort ontbreekt nog."
      >
        <nldd-button v-if="!failure" slot="actions" type="button" text="Begin opnieuw" @click="emit('discard')"></nldd-button>
      </nldd-banner>
      <nldd-form-field v-if="showReason" label="Reden van het tekort" :optional="!asksReason || undefined">
        <nldd-multi-line-text-field
          v-bind="marked('reason')"
          :value="reason"
          :maxlength="2000"
          :readonly="busy || unsure || undefined"
          @input="reason = value($event)"
        ></nldd-multi-line-text-field>
        <nldd-validation-list>
          <nldd-validation-item id="fout-reason">{{ errors.reason }}</nldd-validation-item>
        </nldd-validation-list>
      </nldd-form-field>

      <nldd-banner
        v-if="failure"
        variant="critical"
        :text="failure"
        :supporting-text="afterFailure"
      >
        <nldd-button v-if="unfinished" slot="actions" type="button" text="Begin opnieuw" @click="emit('discard')"></nldd-button>
      </nldd-banner>
      <nldd-form-actions v-if="!stopped">
        <nldd-button-group>
          <nldd-button
            type="submit"
            appearance="primary"
            :text="saveText"
            :loading="busy || undefined"
            loading-text="Aan het vastleggen"
          ></nldd-button>
        </nldd-button-group>
      </nldd-form-actions>
    </form>
  </nldd-form>
</template>
