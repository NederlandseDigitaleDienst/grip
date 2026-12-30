<script setup lang="ts">
import { computed, nextTick, reactive, ref, shallowRef, useTemplateRef } from 'vue';

import { activityChoices } from './activities';
import type { BudgetLine } from './api';
import { type Errors, marked, value } from './fields';
import FormEnd from './FormEnd.vue';
import { cents } from './format';
import { type FormState, useSending, writer } from './recording';
import { emptyYear, missingAmounts } from './yearAmounts';
import YearAmounts from './YearAmounts.vue';

const props = defineProps<{ year: number; lines: BudgetLine[] }>();
const emit = defineEmits<{ state: [FormState]; recorded: []; discard: []; abandon: [] }>();

// The choice for an activity that is not there yet.
const NEW = 'nieuw';
const FUNCTION = [
  { value: 'ja', label: 'Ja, een functie' },
  { value: 'nee', label: 'Nee' },
];

const line = reactive({ name: '', activity: '', activityName: '', function: '', source: '' });
const years = ref([emptyYear()]);
const errors = ref<Errors>({});

// Fixed once the form was sent: a planning that is read again can hold this very line, with its activity, and the
// same request has to go out again.
const sentWith = shallowRef<ReturnType<typeof activityChoices> | null>(null);
const activities = computed(() => sentWith.value ?? activityChoices(props.lines));
const isNew = computed(() => activities.value.length === 0 || line.activity === NEW);

const write = writer();
const { busy, unsure, stopped, signedOut, failure, send } = useSending((next) => {
  emit('state', next);
});
const locked = computed(() => busy.value || unsure.value);

const form = useTemplateRef<HTMLFormElement>('form');

function check(): Errors {
  const wrong: Errors = {};
  if (!line.name.trim()) wrong.name = 'Vul een naam in.';
  if (!isNew.value && !line.activity) wrong.activity = 'Kies een activiteit.';
  if (isNew.value && !line.activityName.trim()) wrong.activityName = 'Vul de naam van de activiteit in.';
  if (!line.function) wrong.function = 'Kies of de regel een functie is.';
  Object.assign(wrong, missingAmounts(props.year, years.value));
  if (!line.source.trim()) wrong.source = 'Vul in waar de regel uit blijkt.';
  return wrong;
}

/** What the planning says about a form that is closed before it was finished. */
function notice(): string {
  if (stopped.value) return 'Niet alles van de begrotingsregel is goed gecontroleerd.';
  if (unsure.value) return 'Het is niet zeker of de begrotingsregel is vastgelegd.';
  return 'De begrotingsregel is nog niet vastgelegd.';
}

const text = (soort: 'begrotingsregel' | 'activiteit' | 'bron', inhoud: string) =>
  write('/teksten', { soort, inhoud: inhoud.trim() });

async function save(): Promise<void> {
  if (busy.value || stopped.value) return;
  errors.value = check();
  const [first] = Object.keys(errors.value);
  if (first) {
    await nextTick();
    form.value?.querySelector<HTMLElement>(`[data-field="${first}"]`)?.focus();
    return;
  }
  sentWith.value = activities.value;
  const sent = await send(async () => {
    await write('/begrotingsregels', {
      begrotingsregel: await text('begrotingsregel', line.name),
      activiteit: isNew.value ? await text('activiteit', line.activityName) : line.activity,
      functie: line.function === 'ja',
      jaren: years.value.map((row, index) => ({ jaar: props.year + index, bedrag: cents(row.amount) })),
      bron: await text('bron', line.source),
    });
  });
  if (sent) {
    emit('state', { kind: 'clean' });
    emit('recorded');
    return;
  }
  // After a refusal the form is filled in further, with what the planning holds by then.
  if (!unsure.value) sentWith.value = null;
  emit('state', { kind: 'unfinished', notice: notice() });
}

/** An empty form would invite a second line, so it is only given when nothing can have been recorded. */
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
        <nldd-form-field label="Naam" supporting-label="Het werk of de functie, niet de naam van een persoon">
          <nldd-text-field
            v-bind="marked(errors, 'name')"
            :value="line.name"
            :maxlength="2000"
            :readonly="locked || undefined"
            @input="line.name = value($event)"
          ></nldd-text-field>
          <nldd-validation-list>
            <nldd-validation-item id="fout-name">{{ errors.name }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-form-field v-if="activities.length" label="Activiteit">
          <nldd-dropdown v-bind="marked(errors, 'activity')" :disabled="locked || undefined">
            <select v-model="line.activity">
              <option value="">Kies een activiteit</option>
              <option :value="NEW">Een nieuwe activiteit</option>
              <option v-for="activity in activities" :key="activity.id" :value="activity.id">
                {{ activity.label }}
              </option>
            </select>
          </nldd-dropdown>
          <nldd-validation-list>
            <nldd-validation-item id="fout-activity">{{ errors.activity }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-form-field
          v-if="isNew"
          :label="activities.length ? 'Naam van de nieuwe activiteit' : 'Activiteit'"
          supporting-label="Waar de regel onder valt, zoals Beheer"
        >
          <nldd-text-field
            v-bind="marked(errors, 'activityName')"
            :value="line.activityName"
            :maxlength="2000"
            :readonly="locked || undefined"
            @input="line.activityName = value($event)"
          ></nldd-text-field>
          <nldd-validation-list>
            <nldd-validation-item id="fout-activityName">{{ errors.activityName }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-form-field
          label="Is de regel een functie die iemand vervult?"
          supporting-label="Niet iedereen mag zien wat een functie kost"
        >
          <nldd-radio-button-group
            v-bind="marked(errors, 'function')"
            name="functie"
            :disabled="locked || undefined"
            @change="line.function = value($event)"
          >
            <nldd-radio-button-field
              v-for="choice in FUNCTION"
              :key="choice.value"
              :value="choice.value"
              :label="choice.label"
              :checked="line.function === choice.value || undefined"
            ></nldd-radio-button-field>
          </nldd-radio-button-group>
          <nldd-validation-list>
            <nldd-validation-item id="fout-function">{{ errors.function }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <YearAmounts v-model="years" :first="year" :errors="errors" :locked="locked" />
        <nldd-form-field label="Bron" supporting-label="Waar de regel uit blijkt, zoals een voorstel of een besluit">
          <nldd-text-field
            v-bind="marked(errors, 'source')"
            :value="line.source"
            :maxlength="2000"
            :readonly="locked || undefined"
            @input="line.source = value($event)"
          ></nldd-text-field>
          <nldd-validation-list>
            <nldd-validation-item id="fout-source">{{ errors.source }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
      </nldd-form-section>

      <nldd-rich-text>
        <p>Of de regel een functie is, kun je in Grip nog niet wijzigen. Kijk dat na voordat je de regel vastlegt.</p>
      </nldd-rich-text>
      <FormEnd
        :failure="failure"
        :busy="busy"
        :unsure="unsure"
        :stopped="stopped"
        :signed-out="signedOut"
        save="Leg regel vast"
        look="Kijk in de planning wat er staat."
        @discard="giveUp"
      />
    </form>
  </nldd-form>
</template>
