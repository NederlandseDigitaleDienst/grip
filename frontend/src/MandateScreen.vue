<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, shallowRef } from 'vue';

import { ApiError, type Organisation, type Person, request } from './api';
import { SIGNED_OUT } from './fields';
import { day } from './format';
import { sameAnswer, useLiveRefresh } from './live';
import MandateChangeSheet from './MandateChangeSheet.vue';
import {
  type Change,
  type Fn,
  functions,
  type Holding,
  type Mandate,
  maximum,
  named,
  period,
  type Register,
} from './mandates';
import MandateSheet from './MandateSheet.vue';
import PartTabs from './PartTabs.vue';
import type { FormState } from './recording';
import { inTurn } from './turn';
import { yearInAddress } from './year';

defineProps<{ person: Person }>();
const emit = defineEmits<{ 'signed-out': [] }>();

const NOT_ALLOWED = 'Alleen de beheerder ziet de mandaten.';
const EMPTY = 'Er is nog geen mandaat vastgelegd.';

const year = yearInAddress();
const data = shallowRef<{ register: Register; organisations: Organisation[]; people: Person[] } | null>(null);
const failure = ref('');
const forbidden = ref(false);
// Whether what is shown came in the place of something else, without being asked for.
const updated = ref(false);
let latest = 0;

/** Tells whether what is shown is up to date now, also when a newer load takes care of that. */
function read(failed: (message: string) => void, stop = () => false): Promise<boolean> {
  const turn = latest;
  const left = () => turn !== latest || stop();
  return inTurn(async () => {
    try {
      await started;
      if (left()) return turn !== latest;
      const register = await request<Register>('/mandaten');
      const organisations = await request<Organisation[]>('/organisaties');
      const people = await request<Person[]>('/personen');
      if (left()) return turn !== latest;
      failure.value = '';
      forbidden.value = false;
      const answer = { register, organisations, people };
      if (sameAnswer(data.value, answer)) return true;
      updated.value = data.value !== null;
      data.value = answer;
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      if (left()) return turn !== latest;
      if (error.status === 401) signedOut();
      else if (error.status === 403) {
        data.value = null;
        forbidden.value = true;
      } else {
        failed(error.message);
        return false;
      }
    }
    return true;
  });
}

function load(): Promise<boolean> {
  latest += 1;
  failure.value = '';
  updated.value = false;
  return read((message) => {
    failure.value = message;
  });
}

/* The panels. */

const adding = ref(false);
const changing = ref(false);
const change = shallowRef<Change | null>(null);
const newForm = shallowRef<FormState>({ kind: 'clean' });
const changeForm = shallowRef<FormState>({ kind: 'clean' });
/** What went well just now, and about what. */
const done = shallowRef<{ text: string; about: string } | null>(null);
const paused = () => adding.value || changing.value;

/** An ended session signs out, unless that would throw away a form that was sent. */
function signedOut(): void {
  if (newForm.value.kind === 'clean' && changeForm.value.kind === 'clean') emit('signed-out');
  else failure.value = SIGNED_OUT;
}

function add(): void {
  done.value = null;
  adding.value = true;
}

/** While a form is kept, only its own change opens the panel: another one would show that form. */
function offers(next: Change): boolean {
  const kept = change.value;
  if (changeForm.value.kind === 'clean' || !kept) return true;
  if (next.kind === 'persoon') return kept.kind === 'persoon' && kept.fn === next.fn;
  return kept.kind === next.kind && kept.id === next.id;
}

function start(next: Change): void {
  if (!offers(next)) return;
  done.value = null;
  change.value = next;
  changing.value = true;
}

function added(name: string): void {
  adding.value = false;
  done.value = { text: 'Het mandaat is vastgelegd', about: name };
  void load();
}

const SAID = {
  persoon: 'De persoon is toegevoegd',
  beeindigen: 'De laatste dag is vastgelegd',
  eind_intrekken: 'De laatste dag is ingetrokken',
  intrekken: 'De vergissing is vastgelegd',
};

function changed(made: Change): void {
  changing.value = false;
  done.value = { text: SAID[made.kind], about: made.about };
  void load();
}

const started = useLiveRefresh(() => read(() => undefined, paused), paused);
onMounted(() => {
  document.title = 'Mandaten - Grip';
  return load();
});
onUnmounted(() => {
  latest += 1;
});

/* What is shown. */

const all = computed(() => (data.value ? functions(data.value.register) : []));

/** What can be done with a row. */
function actions(of: 'mandaten' | 'functievervullingen', id: string, held: Mandate | Holding, about: string) {
  const row = { of, id, vanaf: held.vanaf, about };
  const last = held.laatste_dag;
  return [
    last === null
      ? { text: 'Beëindigen', change: { ...row, kind: 'beeindigen' as const } }
      : {
          text: 'Laatste dag intrekken',
          change: { ...row, kind: 'eind_intrekken' as const, last, about: `${about}, tot en met ${day(last)}` },
        },
    { text: 'Ingevoerd per vergissing', change: { ...row, kind: 'intrekken' as const } },
  ].filter((action) => offers(action.change));
}

const mandateRow = (fn: Fn, mandate: Mandate) => {
  const organisation = named(mandate.organisatie_naam);
  const amount = maximum(mandate);
  const said = `${amount.toLocaleLowerCase('nl')} namens ${organisation}`;
  const from = `vanaf ${day(mandate.vanaf)}`;
  return {
    key: mandate.mandaat,
    title: mandate.maximum === null ? `${amount}, namens ${organisation}` : `${amount} namens ${organisation}`,
    lines: [
      period(mandate),
      mandate.zelf_beslissen
        ? 'Mag over de eigen aanvraag beslissen'
        : 'Mag niet over de eigen aanvraag beslissen',
    ],
    label: `Acties voor het mandaat van ${fn.naam}, ${said}, ${from}`,
    actions: actions('mandaten', mandate.mandaat, mandate, `Het mandaat van ${fn.naam}: ${said}, ${from}`),
  };
};

const holdingRow = (fn: Fn, holding: Holding) => {
  const name = named(holding.persoon_naam);
  const from = `vanaf ${day(holding.vanaf)}`;
  return {
    key: holding.functievervulling,
    title: `Vervuld door ${name}`,
    lines: [period(holding)],
    label: `Acties voor ${name} als ${fn.naam}, ${from}`,
    actions: actions('functievervullingen', holding.functievervulling, holding, `${name} als ${fn.naam}, ${from}`),
  };
};

const shown = computed(() =>
  all.value.map((fn) => {
    const rows = (holds: boolean) => ({
      mandates: fn.mandates.filter((one) => one.geldt === holds).map((one) => mandateRow(fn, one)),
      holdings: fn.holdings.filter((one) => one.geldt === holds).map((one) => holdingRow(fn, one)),
    });
    const now = rows(true);
    const other = rows(false);
    const person: Change = { kind: 'persoon', fn: fn.id, about: `Functie: ${fn.naam}` };
    return {
      ...fn,
      person: offers(person) ? person : null,
      lists: [
        { label: `Mandaat en personen van ${fn.naam}`, heading: '', ...now },
        ...(other.mandates.length || other.holdings.length
          ? [{ label: `Wat nu niet geldt bij ${fn.naam}`, heading: 'Geldt nu niet', ...other }]
          : []),
      ],
    };
  }),
);

const announcement = computed(() => {
  if (forbidden.value) return NOT_ALLOWED;
  if (newForm.value.kind === 'unfinished' && !adding.value) return newForm.value.notice;
  if (changeForm.value.kind === 'unfinished' && !changing.value) return changeForm.value.notice;
  if (!data.value || failure.value) return '';
  if (done.value) return done.value.text;
  if (!all.value.length) return EMPTY;
  return `De mandaten zijn ${updated.value ? 'bijgewerkt' : 'opgehaald'}`;
});
</script>

<template>
  <nldd-simple-section>
    <PartTabs :key="String(forbidden)" part="mandaten" :year="year" />
    <nldd-title :heading-level="1" text="Mandaten"></nldd-title>
    <nldd-spacer size="24"></nldd-spacer>

    <template v-if="done">
      <nldd-banner variant="success" :text="done.text">
        <nldd-rich-text>
          <p>{{ done.about }}</p>
        </nldd-rich-text>
      </nldd-banner>
      <nldd-spacer size="24"></nldd-spacer>
    </template>

    <template v-if="newForm.kind === 'unfinished' && !adding">
      <nldd-banner variant="warning" :text="newForm.notice">
        <nldd-button slot="actions" text="Ga verder met het mandaat" @click="add"></nldd-button>
      </nldd-banner>
      <nldd-spacer size="24"></nldd-spacer>
    </template>
    <template v-if="changeForm.kind === 'unfinished' && !changing">
      <nldd-banner variant="warning" :text="changeForm.notice">
        <nldd-button slot="actions" text="Ga verder met de wijziging" @click="changing = true"></nldd-button>
      </nldd-banner>
      <nldd-spacer size="24"></nldd-spacer>
    </template>

    <nldd-inline-dialog v-if="forbidden" :text="NOT_ALLOWED"></nldd-inline-dialog>
    <nldd-banner v-else-if="failure" variant="critical" :text="failure">
      <nldd-button slot="actions" text="Probeer opnieuw" @click="load"></nldd-button>
    </nldd-banner>
    <nldd-inline-dialog v-else-if="!data" variant="loading" text="De mandaten worden opgehaald"></nldd-inline-dialog>
    <template v-else>
      <nldd-button-group>
        <nldd-button appearance="primary" start-icon="plus" text="Mandaat toevoegen" @click="add"></nldd-button>
      </nldd-button-group>

      <template v-if="!shown.length">
        <nldd-spacer size="24"></nldd-spacer>
        <nldd-inline-dialog :text="EMPTY"></nldd-inline-dialog>
      </template>

      <template v-for="fn in shown" :key="fn.id">
        <nldd-spacer size="32"></nldd-spacer>
        <nldd-title size="display-5">
          <h2>{{ fn.naam }}</h2>
        </nldd-title>
        <template v-for="list in fn.lists" :key="list.label">
          <nldd-spacer size="12"></nldd-spacer>
          <template v-if="list.heading">
            <nldd-title size="display-6">
              <h3>{{ list.heading }}</h3>
            </nldd-title>
            <nldd-spacer size="8"></nldd-spacer>
          </template>
          <nldd-list type="form" appearance="box-tinted" :accessible-label="list.label">
            <nldd-list-item v-if="!list.heading && !list.mandates.length">
              <nldd-text-cell>
                <p>Geen mandaat dat nu geldt</p>
              </nldd-text-cell>
            </nldd-list-item>
            <nldd-list-item v-for="row in [...list.mandates, ...list.holdings]" :key="row.key">
              <nldd-text-cell>
                <p>{{ row.title }}</p>
                <p v-for="line in row.lines" :key="line" slot="supporting-text">{{ line }}</p>
              </nldd-text-cell>
              <template v-if="row.actions.length">
                <nldd-spacer-cell size="12"></nldd-spacer-cell>
                <nldd-cell>
                  <nldd-icon-button
                    appearance="neutral-transparent"
                    icon="ellipsis"
                    popup-type="menu"
                    text="Acties"
                    :accessible-label="row.label"
                  >
                    <nldd-menu slot="popup">
                      <nldd-menu-item
                        v-for="action in row.actions"
                        :key="action.text"
                        :text="action.text"
                        @select="start(action.change)"
                      ></nldd-menu-item>
                    </nldd-menu>
                  </nldd-icon-button>
                </nldd-cell>
              </template>
            </nldd-list-item>
            <nldd-list-item v-if="!list.heading && !list.holdings.length">
              <nldd-text-cell>
                <p>Niemand vervult deze functie nu</p>
              </nldd-text-cell>
            </nldd-list-item>
          </nldd-list>
        </template>
        <template v-if="fn.person">
          <nldd-spacer size="12"></nldd-spacer>
          <nldd-button-group>
            <nldd-button
              size="sm"
              start-icon="plus"
              text="Persoon toevoegen"
              :accessible-label="`Persoon toevoegen aan ${fn.naam}`"
              @click="start(fn.person)"
            ></nldd-button>
          </nldd-button-group>
        </template>
      </template>
    </template>
  </nldd-simple-section>

  <MandateSheet
    :open="adding"
    :functions="all"
    :organisations="data?.organisations ?? []"
    @close="adding = false"
    @recorded="added"
    @changed="load"
    @state="newForm = $event"
  />
  <MandateChangeSheet
    v-if="change"
    :open="changing"
    :change="change"
    :people="data?.people ?? []"
    @close="changing = false"
    @recorded="changed"
    @changed="load"
    @state="changeForm = $event"
  />

  <nldd-visually-hidden role="status">{{ announcement }}</nldd-visually-hidden>
</template>
