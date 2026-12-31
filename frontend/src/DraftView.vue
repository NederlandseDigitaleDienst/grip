<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, useTemplateRef, watch } from 'vue';

import { ApiError, type Person, request } from './api';
import ConfirmDialog from './ConfirmDialog.vue';
import { SIGNED_OUT } from './fields';
import type { FormState } from './recording';
import {
  type Draft,
  type ExpenseRequest,
  localDay,
  requestAddress,
  type Shown,
  SUBMITTED_ALREADY,
  useRead,
  writeOnce,
} from './requests';
import SharedText from './SharedText.vue';
import SubmitSheet from './SubmitSheet.vue';

const props = defineProps<{
  id: string;
  year: number;
  person: Person;
  arrived: boolean;
  /** Whether this is the view on the screen, and not one that is held for its form. */
  active: boolean;
  /** Whether a form is kept somewhere on this tab, which signing out would drop. */
  keeping: boolean;
}>();
const emit = defineEmits<{
  open: [shown: Shown, done?: string, replace?: boolean];
  holds: [held: boolean];
  'signed-out': [];
}>();

const path = `/concepten/${encodeURIComponent(props.id)}`;
const submitting = ref(false);
const form = shallowRef<FormState>({ kind: 'clean' });
const asking = ref(false);
const deleting = ref(false);
const deleteFailure = ref('');
// What the shared text said when it ended: whether words are only on this screen. Nothing while it has not ended.
const unsent = ref<boolean>();
watch(
  () => form.value.kind !== 'clean' || unsent.value === true,
  (held) => {
    emit('holds', held);
  },
);
// Set while this view itself takes the draft away, which the text and the signals notice too.
let leaving = false;

/** The draft, or that it was submitted, or neither when it is gone. */
async function find(): Promise<{ draft: Draft | null; submitted: boolean }> {
  try {
    return { draft: await request<Draft>(path), submitted: false };
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 404) throw error;
    const requests = await request<ExpenseRequest[]>('/aanvragen');
    return { draft: null, submitted: requests.some((one) => one.claim === props.id) };
  }
}

const { data, failure, withoutRole, load } = useRead(find, signedOut, () => !props.active || submitting.value);

function signedOut(): void {
  if (props.keeping) failure.value = SIGNED_OUT;
  else emit('signed-out');
}

// The last draft that was there, so that a panel with something in it does not go away with it.
const draft = shallowRef<Draft | null>(null);
watch([data, unsent], ([now]) => {
  if (!now) return;
  if (now.draft) draft.value = now.draft;
  // The request has the id of the draft. A form kept for this draft has nothing left to do, but words that were
  // typed and not stored have to stay on the screen until it is known that there are none.
  else if (now.submitted && !leaving && (!draft.value || unsent.value === false)) {
    submitting.value = false;
    emit('open', { kind: 'aanvraag', id: props.id }, SUBMITTED_ALREADY, true);
  }
});
watch([draft, () => props.active], ([now, active]) => {
  if (active) document.title = now ? `${now.omschrijving} - Grip` : 'Aanvragen - Grip';
});
watch(
  () => props.active,
  (active) => {
    // A panel or a dialog does not stay over another view.
    if (!active) {
      submitting.value = asking.value = false;
      return;
    }
    void load();
    // Coming back by a button, the focus was on that button, which is gone now.
    if (props.arrived) void nextTick(() => heading.value?.focus());
  },
);

const there = computed(() => Boolean(data.value?.draft));
const stuck = computed(() => data.value?.draft?.vastgezet === true);
const submittedAlready = computed(() => Boolean(data.value && !data.value.draft && data.value.submitted));
const gone = computed(() => {
  if (!data.value || data.value.draft) return '';
  return data.value.submitted ? SUBMITTED_ALREADY : 'Dit concept is er niet meer';
});

// Coming from within the screen, the focus was on a button of a panel that is gone now.
const heading = useTemplateRef<HTMLElement>('heading');
watch(
  () => draft.value?.id,
  async () => {
    if (!props.arrived) return;
    await nextTick();
    heading.value?.focus();
  },
);

function changed(): void {
  if (!leaving) void load();
}

/* The shared text. Its connection ends for good once the text is fixed. */

const text = useTemplateRef<{ settled: () => Promise<boolean> }>('text');
const fixed = ref(false);
// Another number is another connection.
const connections = ref(0);

function textGone(withUnsent: boolean): void {
  unsent.value = withUnsent;
  changed();
}

async function textFixed(withUnsent: boolean): Promise<void> {
  fixed.value = true;
  unsent.value = withUnsent;
  // The server can give the text back after this, when the request is refused. A text with words that were not
  // stored is left as it is, so they can be copied.
  if (leaving || !(await load()) || data.value?.draft?.vastgezet !== false || withUnsent) return;
  fixed.value = false;
  unsent.value = undefined;
  connections.value += 1;
}

/** Whether everything that was typed is stored. There is nothing left to store once the text is fixed. */
async function settled(): Promise<boolean> {
  if (fixed.value || stuck.value) return true;
  return (await text.value?.settled()) ?? false;
}

function submitted(): void {
  leaving = true;
  submitting.value = false;
  emit('open', { kind: 'aanvraag', id: props.id }, 'De aanvraag is ingediend', true);
}

const remove = writeOnce(path, 'DELETE');

async function deleteDraft(): Promise<void> {
  if (deleting.value) return;
  deleting.value = leaving = true;
  deleteFailure.value = '';
  try {
    await remove();
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    // Gone already is what was asked for.
    if (error.status !== 404) {
      deleting.value = leaving = false;
      if (error.status !== 401) {
        deleteFailure.value = error.message;
        void load();
      } else if (props.keeping) deleteFailure.value = SIGNED_OUT;
      else emit('signed-out');
      return;
    }
  }
  emit('open', null, 'Het concept is verwijderd', true);
}
</script>

<template>
  <nldd-link :href="requestAddress(year, null)" text="Alle aanvragen"></nldd-link>
  <nldd-spacer size="16"></nldd-spacer>

  <nldd-inline-dialog v-if="withoutRole" text="Dit concept is voor jou niet te zien."></nldd-inline-dialog>
  <nldd-banner v-else-if="failure" variant="critical" :text="failure">
    <nldd-button slot="actions" text="Probeer opnieuw" @click="load"></nldd-button>
  </nldd-banner>
  <nldd-inline-dialog v-else-if="!data" variant="loading" text="Het concept wordt opgehaald"></nldd-inline-dialog>
  <nldd-inline-dialog v-else-if="gone && !draft" :text="gone"></nldd-inline-dialog>

  <template v-if="draft && !withoutRole">
    <template v-if="gone">
      <nldd-banner variant="warning" :text="gone">
        <nldd-button
          v-if="submittedAlready"
          slot="actions"
          text="Naar de aanvraag"
          @click="emit('open', { kind: 'aanvraag', id })"
        ></nldd-button>
      </nldd-banner>
      <nldd-spacer size="16"></nldd-spacer>
    </template>
    <nldd-title ref="heading" tabindex="-1">
      <h1>{{ draft.omschrijving }}</h1>
    </nldd-title>
    <nldd-spacer size="8"></nldd-spacer>
    <nldd-rich-text>
      <p>
        Concept<template v-if="draft.aangemaakt_door_naam">, begonnen door {{ draft.aangemaakt_door_naam }}</template>
        op
        {{ localDay(draft.aangemaakt_op) }}
      </p>
    </nldd-rich-text>
    <nldd-spacer size="24"></nldd-spacer>

    <template v-if="form.kind === 'unfinished' && !submitting">
      <nldd-banner variant="warning" :text="form.notice">
        <nldd-button slot="actions" text="Ga verder met indienen" @click="submitting = true"></nldd-button>
      </nldd-banner>
      <nldd-spacer size="24"></nldd-spacer>
    </template>
    <template v-if="deleteFailure">
      <nldd-banner variant="critical" :text="deleteFailure"></nldd-banner>
      <nldd-spacer size="24"></nldd-spacer>
    </template>

    <template v-if="stuck && form.kind !== 'busy'">
      <nldd-banner
        variant="warning"
        text="Het indienen is niet afgerond"
        supporting-text="De toelichting ligt vast en er is nog geen aanvraag. Dient een collega nu in, dan verschijnt de aanvraag vanzelf. Anders kun je opnieuw indienen."
      ></nldd-banner>
      <nldd-spacer size="24"></nldd-spacer>
    </template>

    <SharedText
      v-if="there || unsent !== false"
      ref="text"
      :key="connections"
      :draft="id"
      :person="person.id"
      @fixed="textFixed"
      @gone="textGone"
      @signed-out="signedOut"
    />
    <nldd-spacer size="32"></nldd-spacer>

    <nldd-button-group v-if="there">
      <nldd-button appearance="primary" :text="stuck ? 'Dien opnieuw in' : 'Indienen'" @click="submitting = true"></nldd-button>
      <nldd-button
        v-if="!stuck && !fixed"
        appearance="secondary"
        text="Concept verwijderen"
        :loading="deleting || undefined"
        loading-text="Aan het verwijderen"
        @click="asking = true"
      ></nldd-button>
    </nldd-button-group>

    <SubmitSheet
      :id="id"
      :open="submitting"
      :year="year"
      :person="person"
      :reread="load"
      :settled="settled"
      @state="form = $event"
      @close="submitting = false"
      @submitted="submitted"
      @changed="changed"
    />
    <ConfirmDialog
      :open="asking"
      text="Concept verwijderen?"
      supporting-text="De omschrijving en de toelichting zijn daarna weg, ook voor je collega's."
      keep="Bewaar het concept"
      confirm="Verwijder"
      @close="asking = false"
      @confirmed="deleteDraft"
    />
  </template>

  <nldd-visually-hidden role="status">{{ gone }}</nldd-visually-hidden>
</template>
