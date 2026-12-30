<script setup lang="ts">
import { computed, nextTick, reactive, ref, useTemplateRef } from 'vue';

import { badDays, type Errors, marked, value } from './fields';
import FormEnd from './FormEnd.vue';
import { cents } from './format';
import { type FormState, useSending, writer } from './recording';
import { emptyYear, missingAmounts } from './yearAmounts';
import YearAmounts from './YearAmounts.vue';

const props = defineProps<{ year: number }>();
const emit = defineEmits<{ state: [FormState]; recorded: []; discard: []; abandon: [] }>();

const KINDS = [
  { value: 'structureel', label: 'Structureel' },
  { value: 'eenmalig', label: 'Eenmalig' },
];
const BASES = [
  { value: 'toezegging', label: 'Toezegging' },
  { value: 'brief', label: 'Toekenningsbrief' },
];

const grant = reactive({ name: '', kind: '', end: '', basis: '', source: '' });
const years = ref([emptyYear()]);
const errors = ref<Errors>({});
const once = computed(() => grant.kind === 'eenmalig');

const write = writer();
const { busy, unsure, stopped, signedOut, failure, send } = useSending((next) => {
  emit('state', next);
});
const locked = computed(() => busy.value || unsure.value);

const form = useTemplateRef<HTMLFormElement>('form');

function check(): Errors {
  const wrong: Errors = {};
  if (!grant.name.trim()) wrong.name = 'Vul een naam in.';
  if (!grant.kind) wrong.kind = 'Kies structureel of eenmalig.';
  if (once.value && !grant.end) wrong.end = `Vul de einddatum in, zoals 31-12-${String(props.year)}.`;
  Object.assign(wrong, missingAmounts(props.year, years.value));
  if (!grant.basis) wrong.basis = 'Kies een toezegging of een toekenningsbrief.';
  if (!grant.source.trim()) wrong.source = 'Vul in waar de toekenning uit blijkt.';
  return { ...wrong, ...(once.value ? badDays(form.value, ['end']) : {}) };
}

/** What the overview says about a form that is closed before it was finished. */
function notice(): string {
  if (stopped.value) return 'Niet alles van de toekenning is goed gecontroleerd.';
  if (unsure.value) return 'Het is niet zeker of de toekenning is vastgelegd.';
  return 'De toekenning is nog niet vastgelegd.';
}

const text = (soort: 'toekenning' | 'bron', inhoud: string) => write('/teksten', { soort, inhoud: inhoud.trim() });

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
    await write('/toekenningen', {
      toekenning: await text('toekenning', grant.name),
      basis: grant.basis,
      incidenteel: once.value,
      einddatum: once.value ? grant.end : null,
      jaren: years.value.map((row, index) => ({
        jaar: props.year + index,
        bedrag: cents(row.amount),
        indicatief: row.indicative,
      })),
      bron: await text('bron', grant.source),
    });
  });
  if (sent) {
    emit('state', { kind: 'clean' });
    emit('recorded');
  } else emit('state', { kind: 'unfinished', notice: notice() });
}

/** An empty form would invite a second grant, so it is only given when nothing can have been recorded. */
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
        <nldd-form-field label="Naam" supporting-label="Zoals Programmabudget">
          <nldd-text-field
            v-bind="marked(errors, 'name')"
            :value="grant.name"
            :maxlength="2000"
            :readonly="locked || undefined"
            @input="grant.name = value($event)"
          ></nldd-text-field>
          <nldd-validation-list>
            <nldd-validation-item id="fout-name">{{ errors.name }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-form-field label="Hoe vaak" supporting-label="Een toekenning telt alleen in de jaren waarvoor je een bedrag invult">
          <nldd-radio-button-group
            v-bind="marked(errors, 'kind')"
            name="hoe-vaak"
            :disabled="locked || undefined"
            @change="grant.kind = value($event)"
          >
            <nldd-radio-button-field
              v-for="kind in KINDS"
              :key="kind.value"
              :value="kind.value"
              :label="kind.label"
              :checked="grant.kind === kind.value || undefined"
            ></nldd-radio-button-field>
          </nldd-radio-button-group>
          <nldd-validation-list>
            <nldd-validation-item id="fout-kind">{{ errors.kind }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-form-field
          v-if="once"
          label="Einddatum"
          supporting-label="Wat over is, vervalt na het jaar van de einddatum, en bedragen voor latere jaren tellen niet mee"
        >
          <nldd-date-field
            v-bind="marked(errors, 'end')"
            :value="grant.end"
            :readonly="locked || undefined"
            @input="grant.end = value($event)"
          ></nldd-date-field>
          <nldd-validation-list>
            <nldd-validation-item id="fout-end">{{ errors.end }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <YearAmounts v-model="years" :first="year" :errors="errors" :locked="locked" indicative />
        <nldd-form-field label="Toezegging of toekenningsbrief">
          <nldd-radio-button-group
            v-bind="marked(errors, 'basis')"
            name="toekenning-grondslag"
            :disabled="locked || undefined"
            @change="grant.basis = value($event)"
          >
            <nldd-radio-button-field
              v-for="basis in BASES"
              :key="basis.value"
              :value="basis.value"
              :label="basis.label"
              :checked="grant.basis === basis.value || undefined"
            ></nldd-radio-button-field>
          </nldd-radio-button-group>
          <nldd-validation-list>
            <nldd-validation-item id="fout-basis">{{ errors.basis }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-form-field label="Bron" supporting-label="Waar de toekenning uit blijkt, zoals een brief of een mail">
          <nldd-text-field
            v-bind="marked(errors, 'source')"
            :value="grant.source"
            :maxlength="2000"
            :readonly="locked || undefined"
            @input="grant.source = value($event)"
          ></nldd-text-field>
          <nldd-validation-list>
            <nldd-validation-item id="fout-source">{{ errors.source }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
      </nldd-form-section>

      <nldd-rich-text>
        <p>Een toekenning kun je in Grip nog niet herstellen. Kijk alles na voordat je haar vastlegt.</p>
      </nldd-rich-text>
      <FormEnd
        :failure="failure"
        :busy="busy"
        :unsure="unsure"
        :stopped="stopped"
        :signed-out="signedOut"
        save="Leg toekenning vast"
        look="Kijk in het overzicht wat er staat."
        @discard="giveUp"
      />
    </form>
  </nldd-form>
</template>
