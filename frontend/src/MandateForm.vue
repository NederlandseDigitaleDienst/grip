<script setup lang="ts">
import { computed, nextTick, reactive, ref, shallowRef, useTemplateRef } from 'vue';

import type { Organisation } from './api';
import { AMOUNT, AMOUNT_HELP, badDays, type Errors, marked, value } from './fields';
import FormEnd from './FormEnd.vue';
import { cents } from './format';
import type { Fn } from './mandates';
import { type FormState, useSending, writer } from './recording';

const props = defineProps<{ functions: Fn[]; organisations: Organisation[] }>();
const emit = defineEmits<{ state: [FormState]; recorded: [name: string]; discard: []; abandon: [] }>();

// The choice for a function that is not there yet.
const NEW = 'nieuw';
const LIMITS = [
  { value: 'bedrag', label: 'Tot een bedrag' },
  { value: 'geen', label: 'Geen maximum' },
];

const mandate = reactive({
  fn: '',
  fnName: '',
  organisation: '',
  limit: '',
  amount: '',
  start: '',
  own: false,
  source: '',
});
const errors = ref<Errors>({});

// Fixed once the form was sent: a register that is read again can hold this very function, and the same request has
// to go out again.
const sentWith = shallowRef<Fn[] | null>(null);
const choices = computed(() => sentWith.value ?? props.functions);
const isNew = computed(() => choices.value.length === 0 || mandate.fn === NEW);

const write = writer();
const { busy, unsure, stopped, signedOut, failure, send } = useSending((next) => {
  emit('state', next);
});
const locked = computed(() => busy.value || unsure.value);

const form = useTemplateRef<HTMLFormElement>('form');

/** Typing a name is choosing a new function, also when a function appears in the register later. */
function nameFunction(event: Event): void {
  mandate.fnName = value(event);
  mandate.fn = NEW;
}

const same = (name: string) => name.trim().toLocaleLowerCase('nl');

function check(): Errors {
  const wrong: Errors = {};
  // Never send what the list does not show.
  if (!isNew.value && !choices.value.some((fn) => fn.id === mandate.fn)) wrong.fn = 'Kies een functie.';
  if (isNew.value && !mandate.fnName.trim()) wrong.fnName = 'Vul de naam van de functie in.';
  // Two functions with one name would each need their own people.
  else if (isNew.value && !unsure.value && choices.value.some((fn) => same(fn.naam) === same(mandate.fnName))) {
    wrong.fnName = 'Deze functie bestaat al. Kies haar in de lijst.';
  }
  if (!props.organisations.some((other) => other.id === mandate.organisation)) {
    wrong.organisation = 'Kies een organisatie.';
  }
  if (!mandate.limit) wrong.limit = 'Kies een bedrag of geen maximum.';
  if (mandate.limit === 'bedrag' && cents(mandate.amount) === undefined) wrong.amount = AMOUNT;
  if (!mandate.start) wrong.start = 'Vul de eerste dag in.';
  if (!mandate.source.trim()) wrong.source = 'Vul in waar het mandaat uit blijkt.';
  return { ...wrong, ...badDays(form.value, ['start']) };
}

/** What the screen says about a form that is closed before it was finished. */
function notice(): string {
  if (stopped.value) return 'Niet alles van het mandaat is goed gecontroleerd.';
  if (unsure.value) return 'Het is niet zeker of het mandaat is vastgelegd.';
  return 'Het mandaat is nog niet vastgelegd.';
}

const text = (soort: 'functie' | 'bron', inhoud: string) => write('/teksten', { soort, inhoud: inhoud.trim() });

async function save(): Promise<void> {
  if (busy.value || stopped.value) return;
  errors.value = check();
  const [first] = Object.keys(errors.value);
  if (first) {
    await nextTick();
    form.value?.querySelector<HTMLElement>(`[data-field="${first}"]`)?.focus();
    return;
  }
  sentWith.value = choices.value;
  const name = isNew.value ? mandate.fnName.trim() : (choices.value.find((fn) => fn.id === mandate.fn)?.naam ?? '');
  const sent = await send(async () => {
    await write('/mandaten', {
      functie: isNew.value ? await text('functie', mandate.fnName) : mandate.fn,
      organisatie: mandate.organisation,
      maximum: mandate.limit === 'geen' ? null : cents(mandate.amount),
      zelf_beslissen: mandate.own,
      vanaf: mandate.start,
      bron: await text('bron', mandate.source),
    });
  });
  if (sent) {
    emit('state', { kind: 'clean' });
    emit('recorded', name);
    return;
  }
  // After a refusal the form is filled in further, with what the register holds by then.
  if (!unsure.value) sentWith.value = null;
  emit('state', { kind: 'unfinished', notice: notice() });
}

/** An empty form would invite a second mandate, so it is only given when nothing can have been recorded. */
function giveUp(): void {
  if (!unsure.value && !stopped.value) {
    emit('discard');
    return;
  }
  emit('state', { kind: 'clean' });
  emit('abandon');
}

const checked = (event: Event) => (event as CustomEvent<{ checked: boolean }>).detail.checked;
</script>

<template>
  <nldd-form novalidate>
    <form ref="form" novalidate @submit.prevent="save">
      <nldd-form-section>
        <nldd-form-field v-if="choices.length" label="Functie">
          <nldd-dropdown v-bind="marked(errors, 'fn')" :disabled="locked || undefined">
            <select v-model="mandate.fn">
              <option value="">Kies een functie</option>
              <option :value="NEW">Een nieuwe functie</option>
              <option v-for="fn in choices" :key="fn.id" :value="fn.id">{{ fn.naam }}</option>
            </select>
          </nldd-dropdown>
          <nldd-validation-list>
            <nldd-validation-item id="fout-fn">{{ errors.fn }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-form-field
          v-if="isNew"
          :label="choices.length ? 'Naam van de nieuwe functie' : 'Functie'"
          supporting-label="Zoals Directeur, niet de naam van een persoon"
        >
          <nldd-text-field
            v-bind="marked(errors, 'fnName')"
            :value="mandate.fnName"
            :maxlength="2000"
            :readonly="locked || undefined"
            @input="nameFunction($event)"
          ></nldd-text-field>
          <nldd-validation-list>
            <nldd-validation-item id="fout-fnName">{{ errors.fnName }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-form-field label="Namens">
          <nldd-dropdown v-bind="marked(errors, 'organisation')" :disabled="locked || undefined">
            <select v-model="mandate.organisation">
              <option value="">Kies een organisatie</option>
              <option v-for="other in organisations" :key="other.id" :value="other.id">{{ other.naam }}</option>
            </select>
          </nldd-dropdown>
          <nldd-validation-list>
            <nldd-validation-item id="fout-organisation">{{ errors.organisation }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-form-field label="Maximum per uitgave">
          <nldd-radio-button-group
            v-bind="marked(errors, 'limit')"
            name="maximum"
            :disabled="locked || undefined"
            @change="mandate.limit = value($event)"
          >
            <nldd-radio-button-field
              v-for="limit in LIMITS"
              :key="limit.value"
              :value="limit.value"
              :label="limit.label"
              :checked="mandate.limit === limit.value || undefined"
            ></nldd-radio-button-field>
          </nldd-radio-button-group>
          <nldd-validation-list>
            <nldd-validation-item id="fout-limit">{{ errors.limit }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-form-field v-if="mandate.limit === 'bedrag'" label="Bedrag" :supporting-label="AMOUNT_HELP">
          <nldd-text-field
            v-bind="marked(errors, 'amount')"
            :value="mandate.amount"
            keyboard="decimal"
            :readonly="locked || undefined"
            @input="mandate.amount = value($event)"
          ></nldd-text-field>
          <nldd-validation-list>
            <nldd-validation-item id="fout-amount">{{ errors.amount }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-form-field label="Eerste dag">
          <nldd-date-field
            v-bind="marked(errors, 'start')"
            :value="mandate.start"
            :readonly="locked || undefined"
            @input="mandate.start = value($event)"
          ></nldd-date-field>
          <nldd-validation-list>
            <nldd-validation-item id="fout-start">{{ errors.start }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-checkbox-field
          label="Mag over de eigen aanvraag beslissen"
          :checked="mandate.own || undefined"
          :disabled="locked || undefined"
          @change="mandate.own = checked($event)"
        ></nldd-checkbox-field>
        <nldd-form-field
          label="Bron"
          supporting-label="Met de datum, zoals Mandaatbesluit, bijlage 1, van 23 februari 2026"
        >
          <nldd-text-field
            v-bind="marked(errors, 'source')"
            :value="mandate.source"
            :maxlength="2000"
            :readonly="locked || undefined"
            @input="mandate.source = value($event)"
          ></nldd-text-field>
          <nldd-validation-list>
            <nldd-validation-item id="fout-source">{{ errors.source }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
      </nldd-form-section>

      <FormEnd
        :failure="failure"
        :busy="busy"
        :unsure="unsure"
        :stopped="stopped"
        :signed-out="signedOut"
        save="Leg mandaat vast"
        look="Kijk bij de mandaten wat er staat."
        @discard="giveUp"
      />
    </form>
  </nldd-form>
</template>
