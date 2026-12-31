<script setup lang="ts">
import { computed, nextTick, reactive, ref, useTemplateRef } from 'vue';

import { ApiError, type Person } from './api';
import { badDays, type Errors, marked, value } from './fields';
import FormEnd from './FormEnd.vue';
import { day } from './format';
import type { Change } from './mandates';
import { type FormState, useSending, writer } from './recording';

const props = defineProps<{ change: Change; people: Person[] }>();
const emit = defineEmits<{ state: [FormState]; recorded: []; discard: []; abandon: []; outdated: [] }>();

const entry = reactive({ person: '', date: '', source: '' });
const errors = ref<Errors>({});

const write = writer();
const { busy, unsure, stopped, signedOut, failure, send } = useSending((next) => {
  emit('state', next);
});
const locked = computed(() => busy.value || unsure.value);
// The end that was shown is not the one that counts any more, so this form has nothing left to send.
const outdated = ref(false);

const form = useTemplateRef<HTMLFormElement>('form');

const dated = computed(() => props.change.kind === 'persoon' || props.change.kind === 'beeindigen');
const SAVE = {
  persoon: 'Voeg persoon toe',
  beeindigen: 'Beëindig',
  eind_intrekken: 'Trek laatste dag in',
  intrekken: 'Leg vast als vergissing',
};

/** What a withdrawal takes away. */
const explained = computed(() => {
  const { change } = props;
  if (change.kind === 'persoon' || change.kind === 'beeindigen') return '';
  if (change.kind === 'eind_intrekken') {
    return 'Alleen de laatste dag vervalt. Wil je een andere laatste dag, beëindig dan daarna opnieuw.';
  }
  const gone = change.of === 'mandaten' ? 'Het hele mandaat' : 'Deze persoon in de functie';
  return `${gone} vervalt, niet alleen de laatste dag. Kies dit alleen als het nooit had mogen worden vastgelegd. Dat kun je niet terugdraaien.`;
});

function check(): Errors {
  const wrong: Errors = {};
  const { change } = props;
  // Never send what the list does not show.
  if (change.kind === 'persoon' && !props.people.some((other) => other.id === entry.person)) {
    wrong.person = 'Kies een persoon.';
  }
  if (dated.value && !entry.date) {
    wrong.date = change.kind === 'persoon' ? 'Vul de eerste dag in.' : 'Vul de laatste dag in.';
  } else if (change.kind === 'beeindigen' && entry.date < change.vanaf) {
    wrong.date = `De laatste dag kan niet voor de eerste dag liggen, ${day(change.vanaf)}.`;
  }
  if (!entry.source.trim()) wrong.source = 'Vul in waar dit uit blijkt.';
  return { ...wrong, ...(dated.value ? badDays(form.value, ['date']) : {}) };
}

/** What the screen says about a form that is closed before it was finished. */
function notice(): string {
  if (stopped.value) return 'Niet alles van de wijziging is goed gecontroleerd.';
  if (unsure.value) return 'Het is niet zeker of de wijziging is vastgelegd.';
  return 'De wijziging is nog niet vastgelegd.';
}

async function record(bron: string): Promise<void> {
  const { change } = props;
  if (change.kind === 'persoon') {
    await write('/functievervullingen', { functie: change.fn, persoon: entry.person, vanaf: entry.date, bron });
    return;
  }
  const path = `/${change.of}/${change.id}`;
  if (change.kind === 'beeindigen') await write(`${path}/beeindigingen`, { laatste_dag: entry.date, bron });
  else if (change.kind === 'eind_intrekken') {
    await write(`${path}/beeindigingen/intrekkingen`, { laatste_dag: change.last, bron }).catch((error: unknown) => {
      outdated.value = error instanceof ApiError && error.status === 409;
      throw error;
    });
  } else await write(`${path}/intrekkingen`, { bron });
}

async function submit(): Promise<void> {
  if ([busy, stopped, outdated].some((flag) => flag.value)) return;
  errors.value = check();
  const [first] = Object.keys(errors.value);
  if (first) {
    await nextTick();
    form.value?.querySelector<HTMLElement>(`[data-field="${first}"]`)?.focus();
    return;
  }
  const sent = await send(async () => {
    await record(await write('/teksten', { soort: 'bron', inhoud: entry.source.trim() }));
  });
  if (sent) {
    emit('state', { kind: 'clean' });
    emit('recorded');
  } else if (outdated.value) {
    emit('state', { kind: 'clean' });
    emit('outdated');
  } else emit('state', { kind: 'unfinished', notice: notice() });
}

/** After an outcome that is not known the register is read again, so nothing is filled in a second time unseen. */
function giveUp(): void {
  if (!unsure.value && !stopped.value && !outdated.value) {
    emit('discard');
    return;
  }
  emit('state', { kind: 'clean' });
  emit('abandon');
}
</script>

<template>
  <nldd-rich-text>
    <p>{{ change.about }}</p>
    <p v-if="explained">{{ explained }}</p>
  </nldd-rich-text>
  <nldd-spacer size="16"></nldd-spacer>
  <nldd-form novalidate>
    <form ref="form" novalidate @submit.prevent="submit">
      <nldd-form-section>
        <nldd-form-field v-if="change.kind === 'persoon'" label="Persoon">
          <nldd-dropdown v-bind="marked(errors, 'person')" :disabled="locked || undefined">
            <select v-model="entry.person">
              <option value="">Kies een persoon</option>
              <option v-for="other in people" :key="other.id" :value="other.id">{{ other.naam ?? 'Zonder naam' }}</option>
            </select>
          </nldd-dropdown>
          <nldd-validation-list>
            <nldd-validation-item id="fout-person">{{ errors.person }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-form-field v-if="dated" :label="change.kind === 'persoon' ? 'Eerste dag' : 'Laatste dag'">
          <nldd-date-field
            v-bind="marked(errors, 'date')"
            :value="entry.date"
            :readonly="locked || undefined"
            @input="entry.date = value($event)"
          ></nldd-date-field>
          <nldd-validation-list>
            <nldd-validation-item id="fout-date">{{ errors.date }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-form-field label="Bron" supporting-label="Waar dit uit blijkt, met de datum">
          <nldd-text-field
            v-bind="marked(errors, 'source')"
            :value="entry.source"
            :maxlength="2000"
            :readonly="locked || undefined"
            @input="entry.source = value($event)"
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
        :stopped="stopped || outdated"
        :signed-out="signedOut"
        :save="SAVE[change.kind]"
        look="Kijk bij de mandaten wat er staat."
        @discard="giveUp"
      />
    </form>
  </nldd-form>
</template>
