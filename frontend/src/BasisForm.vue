<script setup lang="ts">
import { computed, nextTick, reactive, ref, useTemplateRef } from 'vue';

import { type Budget, type Claim, request } from './api';
import { basisContent, basisName, emptyBasis, heavierBases, missingOfBasis } from './basis';
import BasisFields from './BasisFields.vue';
import { claimName, standingBasis } from './claims';
import { badDays, type Errors, marked, value } from './fields';
import { type FormState, useSending, writer } from './recording';

const props = defineProps<{ claim: Claim; year: number; waitsFor: string }>();
const emit = defineEmits<{ state: [FormState]; recorded: []; discard: []; abandon: []; 'signed-out': [] }>();

const basis = reactive(emptyBasis());
const reason = ref('');
const errors = ref<Errors>({});

const write = writer();
const { busy, unsure, stopped, signedOut, failure, send } = useSending((next) => {
  emit('state', next);
});
const recordedBasis = ref(false);
// The budget says that the reason for a shortfall is missing, after the basis was recorded.
const asksReason = ref(false);
const locked = computed(() => busy.value || unsure.value || recordedBasis.value);
// While a request waits for its decision, only a quote that was issued can be recorded with its claim.
const kinds = computed(() =>
  heavierBases(props.claim.grondslag).filter(
    (kind) => !props.waitsFor || locked.value || kind.value === 'uitgebrachte_offerte',
  ),
);

const text = (soort: 'bron' | 'reden', inhoud: string) => write('/teksten', { soort, inhoud: inhoud.trim() });

async function recordReason(): Promise<void> {
  const reden = await text('reden', reason.value);
  const bron = await text('bron', basis.source);
  await write(`/claims/${props.claim.claim}/redenen`, { begrotingsjaar: props.year, reden, bron });
}

/** A claim that does not count cannot have a reason. */
async function reasonMissing(): Promise<boolean> {
  if (!props.claim.telt_mee) return false;
  try {
    return (await request<Budget>(`/begrotingen/${String(props.year)}`)).reden_ontbreekt === true;
  } catch (error) {
    console.error(error);
    return false;
  }
}

const form = useTemplateRef<HTMLFormElement>('form');

function check(): Errors {
  if (asksReason.value) return reason.value.trim() ? {} : { reason: 'Vul de reden in.' };
  if (!kinds.value.some((kind) => kind.value === basis.kind)) return { basisKind: 'Kies wat er ligt.' };
  return { ...missingOfBasis(basis), ...badDays(form.value, ['promised', 'recorded']) };
}

/** What the overview says about a form that is closed before it was finished. */
function notice(): string {
  const what = basisName(basis.kind);
  if (asksReason.value) return `De ${what} is vastgelegd. De reden van het tekort ontbreekt nog.`;
  if (stopped.value) return `Niet alles van de ${what} is goed gecontroleerd.`;
  if (unsure.value) return `Het is niet zeker of de ${what} is vastgelegd.`;
  return `De ${what} is nog niet vastgelegd.`;
}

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
    if (asksReason.value) {
      await recordReason();
      return true;
    }
    if (!recordedBasis.value) {
      const content = basisContent(basis, await text('bron', basis.source));
      await write(`/claims/${props.claim.claim}/grondslagen`, content);
      recordedBasis.value = true;
    }
    asksReason.value = await reasonMissing();
    return !asksReason.value;
  });
  if (sent?.outcome) {
    emit('state', { kind: 'clean' });
    emit('recorded');
  } else emit('state', { kind: 'unfinished', notice: notice() });
}

/** An empty form would show what counted before, so it is only given when nothing can have been recorded. */
function giveUp(): void {
  if (!recordedBasis.value && !unsure.value && !stopped.value) {
    emit('discard');
    return;
  }
  emit('state', { kind: 'clean' });
  if (recordedBasis.value) emit('recorded');
  else emit('abandon');
}
const giveUpText = computed(() => (recordedBasis.value ? 'Sluit zonder reden' : 'Begin opnieuw'));

const afterFailure = computed(() => {
  if (stopped.value) return 'Kijk in het overzicht wat er staat.';
  if (signedOut.value) return 'Log in in een ander tabblad en probeer het hier opnieuw.';
  return unsure.value ? 'Probeer je het hier opnieuw, dan komt er niets dubbel in.' : undefined;
});
// Something went out and did not end well, so the form stays until it is finished or given up.
const unfinished = computed(() => !busy.value && (failure.value !== '' || asksReason.value));
const saveText = computed(() => {
  if (unsure.value) return 'Probeer opnieuw';
  return asksReason.value ? 'Leg reden vast' : 'Leg vast';
});
</script>

<template>
  <nldd-rich-text>
    <p>{{ claimName(claim) }}</p>
    <p>Nu: {{ standingBasis(claim) }}</p>
  </nldd-rich-text>
  <nldd-spacer size="16"></nldd-spacer>

  <template v-if="waitsFor && !locked">
    <nldd-banner
      variant="warning"
      text="De aanvraag wacht nog op een besluit"
      supporting-text="Tot dan leg je geen toezegging, aanvaarde offerte of opdrachtbrief vast."
    >
      <nldd-button slot="actions" text="Bekijk de aanvraag" :href="waitsFor"></nldd-button>
    </nldd-banner>
    <nldd-spacer size="16"></nldd-spacer>
  </template>

  <nldd-form v-if="kinds.length || locked" novalidate>
    <form ref="form" novalidate @submit.prevent="save">
      <nldd-form-section>
        <BasisFields
          :basis="basis"
          :kinds="kinds"
          :errors="errors"
          :locked="locked"
          @fill="(field, filled) => (basis[field] = filled)"
        />
      </nldd-form-section>

      <nldd-banner
        v-if="asksReason"
        variant="warning"
        :text="`De ${basisName(basis.kind)} is vastgelegd. De reden van het tekort ontbreekt nog.`"
      >
        <nldd-button v-if="!failure" slot="actions" type="button" :text="giveUpText" @click="giveUp"></nldd-button>
      </nldd-banner>
      <nldd-form-field v-if="asksReason" label="Reden van het tekort">
        <nldd-multi-line-text-field
          v-bind="marked(errors, 'reason')"
          :value="reason"
          :maxlength="2000"
          :readonly="busy || unsure || undefined"
          @input="reason = value($event)"
        ></nldd-multi-line-text-field>
        <nldd-validation-list>
          <nldd-validation-item id="fout-reason">{{ errors.reason }}</nldd-validation-item>
        </nldd-validation-list>
      </nldd-form-field>

      <nldd-banner v-if="failure" variant="critical" :text="failure" :supporting-text="afterFailure">
        <nldd-button v-if="unfinished" slot="actions" type="button" :text="giveUpText" @click="giveUp"></nldd-button>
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
