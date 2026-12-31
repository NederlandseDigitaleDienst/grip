<script setup lang="ts">
import { computed, nextTick, onUnmounted, reactive, ref, shallowRef, useTemplateRef, watch } from 'vue';

import {
  ApiError,
  type BudgetLine,
  type Claim,
  type Organisation,
  type Person,
  type Planning,
  request,
  UNREADABLE,
} from './api';
import { AMOUNT, AMOUNT_HELP, type Errors, marked, SIGNED_OUT, value } from './fields';
import FormEnd from './FormEnd.vue';
import { cents } from './format';
import { type FormState, useSending, writer } from './recording';
import { inTurn } from './turn';
import { FIRST, LAST } from './years';

const props = defineProps<{
  id: string;
  year: number;
  person: Person;
  reread: () => Promise<unknown>;
  /** Whether everything that was typed in the explanation is stored. */
  settled: () => Promise<boolean>;
}>();
const emit = defineEmits<{ state: [FormState]; submitted: []; discard: []; abandon: [] }>();

// The choice for a request without a budget line, so that none is never what was not chosen.
const NO_LINE = 'geen';

const years = [...new Set([-1, 0, 1, 2].map((step) => props.year + step).concat(new Date().getFullYear()))]
  .filter((year) => year >= FIRST && year <= LAST)
  .sort((one, other) => one - other);

const asked = reactive({ amount: '', year: props.year, contractor: '', line: '', paidFrom: '', colleague: '' });
const errors = ref<Errors>({});

const write = writer();
const { busy, unsure, stopped, signedOut, failure, send } = useSending((next) => {
  emit('state', next);
});
const settling = ref(false);
const locked = computed(() => busy.value || settling.value || unsure.value);

/* What there is to choose from. */

interface OfYear {
  lines: BudgetLine[];
  assignments: Claim[];
  /** Whether this person does not get to see the budget lines. */
  hidden: boolean;
}

const organisations = shallowRef<Organisation[]>([]);
const colleagues = shallowRef<{ id: string; naam: string | null }[]>([]);
const ofYear = shallowRef<OfYear | null>(null);
const choicesFailure = ref('');
let gone = false;
onUnmounted(() => {
  gone = true;
});

/** Refused is an answer: then there is nothing to choose from. */
async function get<Answer>(path: string, refused: Answer): Promise<Answer> {
  try {
    return await request<Answer>(path);
  } catch (error) {
    if (error instanceof ApiError && error.status === 403) return refused;
    throw error;
  }
}

function find(): void {
  const year = asked.year;
  const left = () => gone || year !== asked.year;
  choicesFailure.value = '';
  ofYear.value = null;
  void inTurn(async () => {
    if (left()) return;
    try {
      if (!organisations.value.length) organisations.value = await get<Organisation[]>('/organisaties', []);
      if (!colleagues.value.length) colleagues.value = await get('/aanvragen/collegas', []);
      const path = `/begrotingen/${String(year)}`;
      const planning = await get<Planning | null>(`${path}/planning`, null);
      const claims = await get<Claim[]>(`${path}/claims`, []);
      if (left()) return;
      ofYear.value = {
        lines: planning?.regels ?? [],
        assignments: claims.filter((claim) => claim.soort === 'opdracht' && claim.telt_mee),
        hidden: planning === null,
      };
    } catch (error) {
      if (left()) return;
      if (!(error instanceof ApiError)) console.error(error);
      if (!(error instanceof ApiError)) choicesFailure.value = UNREADABLE;
      else choicesFailure.value = error.status === 401 ? SIGNED_OUT : error.message;
    }
  });
}
find();
watch(
  () => asked.year,
  () => {
    // A line and an assignment are of one year.
    asked.line = '';
    asked.paidFrom = '';
    find();
  },
);

// Without this level some lines are left out, those of functions among them.
const misses = computed(() => !props.person.rollen.some((role) => role.budgetinzage === 'alles'));
const lineName = (line: BudgetLine) => `${line.omschrijving ?? 'Begrotingsregel'}${line.functie ? ' (functie)' : ''}`;
const lineProblem = computed(() => {
  if (choicesFailure.value) return 'De begrotingsregels zijn niet opgehaald. Haal ze eerst opnieuw op.';
  if (!ofYear.value) return 'De begrotingsregels worden nog opgehaald. Dien in als ze er zijn.';
  return 'Kies een begrotingsregel, of Geen begrotingsregel.';
});

/* Sending. */

const form = useTemplateRef<HTMLFormElement>('form');

function check(): Errors {
  const wrong: Errors = {};
  if (cents(asked.amount) === undefined) wrong.amount = AMOUNT;
  if (!asked.line || !ofYear.value) wrong.line = lineProblem.value;
  return wrong;
}

const NOT_STORED = 'De toelichting is nog niet bewaard. Controleer je verbinding en probeer het dan opnieuw.';
const notice = () =>
  unsure.value || stopped.value ? 'Het is niet zeker of de aanvraag is ingediend.' : 'De aanvraag is nog niet ingediend.';

async function save(): Promise<void> {
  if (busy.value || settling.value || stopped.value) return;
  // After an unknown outcome the same goes out again, whatever could be fetched since.
  errors.value = unsure.value ? {} : check();
  const [first] = Object.keys(errors.value);
  if (first) {
    await nextTick();
    form.value?.querySelector<HTMLElement>(`[data-field="${first}"]`)?.focus();
    return;
  }
  // Sending fixes the text, so what was typed has to be there first.
  settling.value = true;
  failure.value = '';
  emit('state', { kind: 'busy' });
  const stored = await props.settled();
  settling.value = false;
  if (!stored) {
    failure.value = NOT_STORED;
    emit('state', { kind: 'unfinished', notice: notice() });
    return;
  }
  const sent = await send(() =>
    write('/aanvragen', {
      concept: props.id,
      begrotingsjaar: asked.year,
      schatting: cents(asked.amount),
      opdrachtnemer: asked.contractor || null,
      begrotingsregel: asked.line === NO_LINE ? null : asked.line,
      betaald_uit: asked.paidFrom || null,
      ten_gunste_van: asked.colleague || null,
    }),
  );
  if (sent) {
    emit('state', { kind: 'clean' });
    emit('submitted');
  } else {
    emit('state', { kind: 'unfinished', notice: notice() });
    // Grip refused it, so the draft can be submitted or gone by now.
    if (!unsure.value) await props.reread();
  }
}

function giveUp(): void {
  if (!unsure.value && !stopped.value) {
    emit('discard');
    return;
  }
  emit('state', { kind: 'clean' });
  emit('abandon');
}
</script>

<template>
  <nldd-form novalidate>
    <form ref="form" novalidate @submit.prevent="save">
      <nldd-form-section>
        <nldd-form-field label="Bedrag" :supporting-label="AMOUNT_HELP">
          <nldd-text-field
            v-bind="marked(errors, 'amount')"
            :value="asked.amount"
            keyboard="decimal"
            :readonly="locked || undefined"
            @input="asked.amount = value($event)"
          ></nldd-text-field>
          <nldd-validation-list>
            <nldd-validation-item id="fout-amount">{{ errors.amount }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-form-field label="Begrotingsjaar">
          <nldd-dropdown :disabled="locked || undefined">
            <select v-model="asked.year">
              <option v-for="choice in years" :key="choice" :value="choice">{{ choice }}</option>
            </select>
          </nldd-dropdown>
        </nldd-form-field>
        <nldd-form-field label="Bij wie?">
          <nldd-dropdown :disabled="locked || undefined">
            <select v-model="asked.contractor">
              <option value="">Nog niet bekend</option>
              <option v-for="one in organisations" :key="one.id" :value="one.id">{{ one.naam }}</option>
            </select>
          </nldd-dropdown>
        </nldd-form-field>
        <nldd-form-field label="Waar hoort dit bij?" :supporting-label="ofYear?.hidden ? 'De begrotingsregels zijn voor jou niet te zien' : undefined">
          <nldd-dropdown v-bind="marked(errors, 'line')" :disabled="locked || !ofYear || undefined">
            <select v-model="asked.line">
              <option value="">{{ ofYear ? 'Kies een begrotingsregel' : 'Wordt opgehaald' }}</option>
              <template v-if="ofYear">
                <option :value="NO_LINE">Geen begrotingsregel</option>
                <option v-for="line in ofYear.lines" :key="line.begrotingsregel" :value="line.begrotingsregel">
                  {{ lineName(line) }}
                </option>
              </template>
            </select>
          </nldd-dropdown>
          <nldd-validation-list>
            <nldd-validation-item id="fout-line">{{ errors.line ? lineProblem : '' }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-banner
          v-if="misses"
          variant="warning"
          text="Niet alle begrotingsregels staan hier"
          supporting-text="Gaat deze uitgave over een functie, dan mag die niet zonder die regel binnenkomen. Vraag dan iemand die alle regels ziet om in te dienen."
        ></nldd-banner>
        <nldd-banner v-if="choicesFailure" variant="critical" :text="choicesFailure">
          <nldd-button slot="actions" type="button" text="Probeer opnieuw" @click="find"></nldd-button>
        </nldd-banner>
        <nldd-form-field v-if="ofYear?.assignments.length" label="Betaald uit een opdracht" optional>
          <nldd-dropdown :disabled="locked || undefined">
            <select v-model="asked.paidFrom">
              <option value="">Niet uit een opdracht</option>
              <option v-for="one in ofYear.assignments" :key="one.claim" :value="one.claim">
                {{ one.omschrijving ?? 'Opdracht' }}
              </option>
            </select>
          </nldd-dropdown>
        </nldd-form-field>
        <nldd-form-field label="Is dit voor één collega, zoals een reis?" optional>
          <nldd-dropdown :disabled="locked || undefined">
            <select v-model="asked.colleague">
              <option value="">Nee</option>
              <option v-for="one in colleagues" :key="one.id" :value="one.id">{{ one.naam ?? 'Zonder naam' }}</option>
            </select>
          </nldd-dropdown>
        </nldd-form-field>
      </nldd-form-section>
      <nldd-rich-text>
        <p>Na het indienen kun je de tekst niet meer aanpassen.</p>
      </nldd-rich-text>
      <FormEnd
        :failure="failure"
        :busy="busy || settling"
        :unsure="unsure"
        :stopped="stopped"
        :signed-out="signedOut"
        save="Dien in"
        look="Kijk bij Aanvragen wat er staat."
        @discard="giveUp"
      />
    </form>
  </nldd-form>
</template>
