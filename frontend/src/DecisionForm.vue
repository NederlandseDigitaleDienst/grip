<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, useTemplateRef, watch } from 'vue';

import type { Budget } from './api';
import { type Errors, marked, value } from './fields';
import FormEnd from './FormEnd.vue';
import { euros } from './format';
import { type FormState, useSending, writer } from './recording';
import { type Action, awaits, type Authorised, type ExpenseRequest, requestName, standing } from './requests';

const props = defineProps<{
  action: Action;
  one: ExpenseRequest;
  gone: boolean;
  budget: Budget | null;
  /** Who is signed in. */
  person: string;
  reread: () => Promise<unknown>;
}>();
const emit = defineEmits<{ state: [FormState]; recorded: []; discard: []; abandon: [] }>();

const reason = ref('');
const mandate = ref('');
const decider = ref('');
const errors = ref<Errors>({});
// What went out first. After an unknown outcome only this goes out again, whatever the request says by then.
const frozen = shallowRef<ReturnType<typeof filled> | null>(null);
const finished = ref(false);
// An approval that was refused can be for want of a reason, which only the API can tell.
const refused = ref(false);
const lacksReason = ref(false);
// The API says this refusal in its sentence only.
const NO_REASON = 'Er is een tekort in dit jaar.';

const write = writer();
const { busy, unsure, stopped, signedOut, failure, send } = useSending((next) => {
  emit('state', next);
});
const locked = computed(() => busy.value || unsure.value);

const mine = computed(() => (props.one.bevoegden ?? []).filter((other) => other.persoon === props.person));
const chosen = computed(() => (mine.value.length === 1 ? mine.value[0]?.mandaat : mandate.value) ?? '');
// Someone can hold more than one mandate that covers the amount, and is offered once.
const deciders = computed(() => [...new Map((props.one.bevoegden ?? []).map((other) => [other.persoon, other])).values()]);

function mandateName(other: Authorised, index: number): string {
  const said = [other.functie_naam, other.organisatie_naam].filter(Boolean).join(', ');
  return said || `Mandaat ${String(index + 1)}`;
}

const shortfall = computed(() => props.budget?.tekort);
// Without both amounts the screen cannot tell, and Grip may ask for a reason.
const reasonShown = computed(
  () =>
    props.action === 'reject' ||
    Boolean(shortfall.value) ||
    props.budget?.beschikbaar === undefined ||
    refused.value ||
    reason.value !== '',
);
// With a shortfall a reason is not always asked, such as for an expense that does not count. The API says so.
const reasonOptional = computed(() => props.action === 'approve' && !shortfall.value && !lacksReason.value);

/** Why what this form does cannot be done any more, such as after another decision. */
const overtaken = computed(() => {
  // What this form did itself is no news to it.
  if (finished.value) return '';
  if (props.gone) return 'Deze aanvraag is intussen ingetrokken.';
  if (!awaits(props.one) || (props.action !== 'assign' && props.one.beslisser !== props.person)) {
    const now = standing(props.one);
    // Only the first letter, as the rest can be a name.
    return `Intussen is dit: ${now.charAt(0).toLowerCase()}${now.slice(1)}.`;
  }
  if (!props.one.bevoegden) {
    return props.action === 'assign' ? 'Je kunt dit niet meer toewijzen.' : 'Je kunt hier niet meer over besluiten.';
  }
  if (props.action !== 'assign' && !mine.value.length) return 'Je hebt geen mandaat meer voor dit bedrag.';
  if (props.action !== 'assign' && props.one.bedrag === undefined) {
    return 'Je kunt niet goedkeuren of afwijzen, want je mag het bedrag niet zien.';
  }
  return '';
});
const newAmount = computed(() => {
  const amount = props.one.bedrag;
  const sent = frozen.value?.amount;
  if (props.action !== 'approve' || sent === undefined || amount === undefined || amount === sent) return '';
  return `Verstuurd is ${euros(sent)}. Het bedrag is nu ${euros(amount)}.`;
});

// A form that can do nothing anymore is not one to keep, and the page stops offering to go on with it.
watch(
  () => overtaken.value !== '' && !busy.value && !unsure.value,
  (over) => {
    if (over) emit('state', { kind: 'clean' });
  },
);

const form = useTemplateRef<HTMLFormElement>('form');

function check(): Errors {
  const wrong: Errors = {};
  if (props.action === 'assign') {
    if (!deciders.value.some((other) => other.persoon === decider.value)) wrong.decider = 'Kies wie beslist.';
    return wrong;
  }
  if (!mine.value.some((other) => other.mandaat === chosen.value)) wrong.mandate = 'Kies een mandaat.';
  if (props.action === 'reject' && !reason.value.trim()) wrong.reason = 'Vul de reden in.';
  return wrong;
}

function filled(): { path: string; body: object; amount: number | undefined } {
  const path = `/aanvragen/${encodeURIComponent(props.one.claim)}`;
  const amount = props.one.bedrag;
  if (props.action === 'assign') return { path: `${path}/toewijzingen`, body: { beslisser: decider.value }, amount };
  const typed = reason.value.trim();
  if (props.action === 'reject') {
    return { path: `${path}/afwijzingen`, body: { mandaat: chosen.value, reden_tekst: typed }, amount };
  }
  const body = {
    mandaat: chosen.value,
    bedrag: amount,
    reden_tekst: typed || null,
  };
  return { path: `${path}/goedkeuringen`, body, amount };
}

const NOTICES: Record<Action, [string, string]> = {
  assign: ['De aanvraag is nog niet toegewezen.', 'Het is niet zeker of de aanvraag is toegewezen.'],
  approve: ['De aanvraag is nog niet goedgekeurd.', 'Het is niet zeker of de aanvraag is goedgekeurd.'],
  reject: ['De aanvraag is nog niet afgewezen.', 'Het is niet zeker of de aanvraag is afgewezen.'],
};

/** What the page says about a form that is closed before it was finished. */
function notice(): string {
  const [refused, unknown] = NOTICES[props.action];
  return unsure.value || stopped.value ? unknown : refused;
}

async function save(): Promise<void> {
  if (busy.value || stopped.value) return;
  if (!unsure.value) {
    errors.value = check();
    const [first] = Object.keys(errors.value);
    if (first) {
      await nextTick();
      form.value?.querySelector<HTMLElement>(`[data-field="${first}"]`)?.focus();
      return;
    }
    frozen.value = filled();
  }
  const out = frozen.value;
  if (!out) return;
  if (await send(() => write(out.path, out.body))) {
    finished.value = true;
    emit('state', { kind: 'clean' });
    emit('recorded');
    return;
  }
  // A refused form that is overtaken already is not one to keep. The watcher has had its turn by now.
  emit('state', overtaken.value && !unsure.value ? { kind: 'clean' } : { kind: 'unfinished', notice: notice() });
  if (unsure.value) return;
  refused.value = true;
  if (props.action === 'approve' && failure.value.startsWith(NO_REASON)) {
    lacksReason.value = true;
    errors.value = { reason: failure.value };
    failure.value = '';
    await nextTick();
    form.value?.querySelector<HTMLElement>('[data-field="reason"]')?.focus();
  }
  // Grip refused it, so what is on the screen can be out of date.
  await props.reread();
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
  <nldd-rich-text>
    <p>{{ requestName(one) }}</p>
    <p v-if="action !== 'assign' && one.bedrag !== undefined">Bedrag: {{ euros(one.bedrag) }}</p>
    <p v-if="action === 'approve' && shortfall">
      Met deze aanvraag meegeteld is er een tekort van {{ euros(shortfall) }} in {{ one.begrotingsjaar }}.
    </p>
    <p v-else-if="action === 'approve' && budget?.beschikbaar !== undefined">
      Met deze aanvraag meegeteld is er nog {{ euros(budget.beschikbaar) }} beschikbaar in {{ one.begrotingsjaar }}.
    </p>
  </nldd-rich-text>
  <nldd-spacer size="16"></nldd-spacer>

  <template v-if="overtaken && !unsure">
    <nldd-banner variant="warning" :text="overtaken" :supporting-text="failure || undefined"></nldd-banner>
    <template v-if="reason.trim()">
      <nldd-spacer size="16"></nldd-spacer>
      <nldd-rich-text>
        <p>Je schreef: {{ reason }}</p>
      </nldd-rich-text>
    </template>
  </template>
  <nldd-form v-else novalidate>
    <form ref="form" novalidate @submit.prevent="save">
      <template v-if="newAmount">
        <nldd-banner variant="warning" :text="newAmount"></nldd-banner>
        <nldd-spacer size="16"></nldd-spacer>
      </template>
      <nldd-form-section>
        <nldd-form-field v-if="action === 'assign'" label="Wie beslist?">
          <nldd-dropdown v-bind="marked(errors, 'decider')" :disabled="locked || undefined">
            <select v-model="decider">
              <option value="">Kies een persoon</option>
              <option v-for="other in deciders" :key="other.persoon" :value="other.persoon">
                {{ other.persoon_naam ?? 'Zonder naam' }}
              </option>
            </select>
          </nldd-dropdown>
          <nldd-validation-list>
            <nldd-validation-item id="fout-decider">{{ errors.decider }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-form-field v-if="action !== 'assign' && mine.length > 1" label="Op welk mandaat?">
          <nldd-dropdown v-bind="marked(errors, 'mandate')" :disabled="locked || undefined">
            <select v-model="mandate">
              <option value="">Kies een mandaat</option>
              <option v-for="(other, index) in mine" :key="other.mandaat" :value="other.mandaat">
                {{ mandateName(other, index) }}
              </option>
            </select>
          </nldd-dropdown>
          <nldd-validation-list>
            <nldd-validation-item id="fout-mandate">{{ errors.mandate }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
        <nldd-form-field
          v-if="action !== 'assign' && reasonShown"
          :label="action === 'reject' ? 'Waarom wijs je het af?' : 'Reden van het tekort'"
          :optional="reasonOptional || undefined"
        >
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
      </nldd-form-section>
      <template v-if="errors.mandate && mine.length < 2">
        <nldd-banner variant="critical" :text="errors.mandate"></nldd-banner>
        <nldd-spacer size="16"></nldd-spacer>
      </template>
      <FormEnd
        :failure="failure"
        :busy="busy"
        :unsure="unsure"
        :stopped="stopped"
        :signed-out="signedOut"
        :save="action === 'assign' ? 'Wijs toe' : action === 'approve' ? 'Keur goed' : 'Wijs af'"
        look="Kijk bij de aanvraag wat er staat."
        @discard="giveUp"
      />
    </form>
  </nldd-form>
</template>
