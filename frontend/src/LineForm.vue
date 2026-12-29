<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref, useTemplateRef, watch } from 'vue';

import { ApiError, type BudgetLine, type Entry, type Planning, request, UNREADABLE } from './api';
import { AMOUNT, AMOUNT_HELP, type Errors, marked, SIGNED_OUT, value } from './fields';
import { cents, typed } from './format';
import { type FormState, useSending, writer } from './recording';
import { inTurn } from './turn';

const props = defineProps<{ year: number; lines: BudgetLine[] }>();
const emit = defineEmits<{ state: [FormState]; recorded: []; discard: [] }>();

const line = ref('');
const reason = ref('');
const source = ref('');
const errors = ref<Errors>({});

const write = writer();
const { busy, unsure, stopped, signedOut, failure, send } = useSending((next) => {
  emit('state', next);
});
const locked = computed(() => busy.value || unsure.value);

/* The amounts of the chosen line. A change names every year of it again (GDR 0019). */

const amounts = ref<{ year: number; amount: string }[] | null>(null);
const amountsFailure = ref('');
let latest = 0;

/** What was recorded says which years the line can be in, and the planning of each says what holds now. */
async function read(id: string, left: () => boolean): Promise<{ year: number; amount: string }[] | undefined> {
  const years = new Set([props.year]);
  for (const entry of await request<Entry[]>(`/begrotingen/${String(props.year)}/geschiedenis`)) {
    if (entry.begrotingsregel === id) for (const row of entry.gegevens.jaren ?? []) years.add(row.jaar);
  }
  const found: { year: number; amount: string }[] = [];
  for (const year of [...years].sort((one, other) => one - other)) {
    if (left()) return undefined;
    const planning = await request<Planning>(`/begrotingen/${String(year)}/planning`);
    const now = planning.regels.find((other) => other.begrotingsregel === id);
    if (!now) continue;
    // Without it the change would name this year with another amount than it has.
    if (now.huidig === undefined) throw new ApiError(403, 'Je mag de bedragen van deze regel niet zien.');
    found.push({ year, amount: typed(now.huidig) });
  }
  return found;
}

function findAmounts(): void {
  const turn = ++latest;
  const left = () => turn !== latest;
  const id = line.value;
  amounts.value = null;
  amountsFailure.value = '';
  if (!id) return;
  void inTurn(async () => {
    if (left()) return;
    try {
      const found = await read(id, left);
      if (left() || !found) return;
      if (found.length) amounts.value = found;
      else amountsFailure.value = 'Deze begrotingsregel staat niet meer in de planning.';
    } catch (error) {
      if (!(error instanceof ApiError)) console.error(error);
      if (left()) return;
      if (!(error instanceof ApiError)) amountsFailure.value = UNREADABLE;
      else amountsFailure.value = error.status === 401 ? SIGNED_OUT : error.message;
    }
  });
}
watch(line, findAmounts);
onUnmounted(() => {
  latest += 1;
});

const fetching = computed(() => line.value !== '' && !amounts.value && !amountsFailure.value);
const lineName = (one: BudgetLine) => `${one.omschrijving ?? 'Begrotingsregel'}${one.functie ? ' (functie)' : ''}`;

/* Saving. */

const form = useTemplateRef<HTMLFormElement>('form');

function check(): Errors {
  const wrong: Errors = {};
  if (!line.value) wrong.line = 'Kies een begrotingsregel.';
  else if (amountsFailure.value) wrong.line = 'De bedragen zijn niet opgehaald.';
  else if (!amounts.value) wrong.line = 'De bedragen worden nog opgehaald.';
  for (const row of amounts.value ?? []) {
    if (cents(row.amount) === undefined) wrong[`amount-${String(row.year)}`] = AMOUNT;
  }
  if (!reason.value.trim()) wrong.reason = 'Vul de reden in.';
  if (!source.value.trim()) wrong.source = 'Vul in waar de wijziging uit blijkt.';
  return wrong;
}

/** What the planning says about a form that is closed before it was finished. */
function notice(): string {
  if (stopped.value) return 'Niet alles van de wijziging is goed gecontroleerd.';
  if (unsure.value) return 'Het is niet zeker of de wijziging is vastgelegd.';
  return 'De wijziging is nog niet vastgelegd.';
}

const text = (soort: 'bron' | 'reden', inhoud: string) => write('/teksten', { soort, inhoud: inhoud.trim() });

async function save(): Promise<void> {
  if (busy.value || stopped.value) return;
  errors.value = check();
  const [first] = Object.keys(errors.value);
  if (first) {
    await nextTick();
    form.value?.querySelector<HTMLElement>(`[data-field="${first}"]`)?.focus();
    return;
  }
  const sent = await send(async () => {
    const reden = await text('reden', reason.value);
    const bron = await text('bron', source.value);
    const jaren = (amounts.value ?? []).map((row) => ({ jaar: row.year, bedrag: cents(row.amount) }));
    await write(`/begrotingsregels/${line.value}/wijzigingen`, { reden, jaren, bron });
  });
  if (sent) {
    emit('state', { kind: 'clean' });
    emit('recorded');
  } else emit('state', { kind: 'unfinished', notice: notice() });
}

const afterFailure = computed(() => {
  if (stopped.value) return 'Kijk in de planning wat er staat.';
  if (signedOut.value) return 'Log in in een ander tabblad en probeer het hier opnieuw.';
  return unsure.value ? 'Probeer je het hier opnieuw, dan komt er niets dubbel in.' : undefined;
});
</script>

<template>
  <nldd-form novalidate>
    <form ref="form" novalidate @submit.prevent="save">
      <nldd-form-section>
        <nldd-form-field label="Begrotingsregel">
          <nldd-dropdown v-bind="marked(errors, 'line')" :disabled="locked || undefined">
            <select v-model="line">
              <option value="">Kies een begrotingsregel</option>
              <option v-for="one in lines" :key="one.begrotingsregel" :value="one.begrotingsregel">
                {{ lineName(one) }}
              </option>
            </select>
          </nldd-dropdown>
          <nldd-validation-list>
            <nldd-validation-item id="fout-line">{{ errors.line }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-inline-dialog v-if="fetching" variant="loading" text="De bedragen worden opgehaald"></nldd-inline-dialog>
        <nldd-banner v-if="amountsFailure" variant="critical" :text="amountsFailure">
          <nldd-button slot="actions" type="button" text="Probeer opnieuw" @click="findAmounts"></nldd-button>
        </nldd-banner>
        <nldd-form-field
          v-for="row in amounts"
          :key="row.year"
          :label="`Bedrag in ${row.year}`"
          :supporting-label="AMOUNT_HELP"
        >
          <nldd-text-field
            v-bind="marked(errors, `amount-${row.year}`)"
            :value="row.amount"
            keyboard="decimal"
            :readonly="locked || undefined"
            @input="row.amount = value($event)"
          ></nldd-text-field>
          <nldd-validation-list>
            <nldd-validation-item :id="`fout-amount-${row.year}`">{{ errors[`amount-${row.year}`] }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-form-field label="Reden van de wijziging">
          <nldd-multi-line-text-field
            v-bind="marked(errors, 'reason')"
            :value="reason"
            :maxlength="2000"
            :readonly="locked || undefined"
            @input="reason = value($event)"
          ></nldd-multi-line-text-field>
          <nldd-validation-list>
            <nldd-validation-item id="fout-reason">{{ errors.reason }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-form-field label="Bron" supporting-label="Waar de wijziging uit blijkt, zoals een verslag of een besluit">
          <nldd-text-field
            v-bind="marked(errors, 'source')"
            :value="source"
            :maxlength="2000"
            :readonly="locked || undefined"
            @input="source = value($event)"
          ></nldd-text-field>
          <nldd-validation-list>
            <nldd-validation-item id="fout-source">{{ errors.source }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
      </nldd-form-section>

      <nldd-banner v-if="failure" variant="critical" :text="failure" :supporting-text="afterFailure">
        <nldd-button slot="actions" type="button" text="Begin opnieuw" @click="emit('discard')"></nldd-button>
      </nldd-banner>
      <nldd-form-actions v-if="!stopped">
        <nldd-button-group>
          <nldd-button
            type="submit"
            appearance="primary"
            :text="unsure ? 'Probeer opnieuw' : 'Leg wijziging vast'"
            :loading="busy || undefined"
            loading-text="Aan het vastleggen"
          ></nldd-button>
        </nldd-button-group>
      </nldd-form-actions>
    </form>
  </nldd-form>
</template>
