<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, useTemplateRef, watch } from 'vue';

import { ApiError, type Budget, type Person, request } from './api';
import ConfirmDialog from './ConfirmDialog.vue';
import DecisionSheet from './DecisionSheet.vue';
import { SIGNED_OUT } from './fields';
import { day, euros } from './format';
import { usePeople } from './people';
import type { FormState } from './recording';
import {
  type Action,
  awaits,
  type ExpenseRequest,
  requestAddress,
  requestName,
  said,
  type Shown,
  standing,
  SUBMITTED_ALREADY,
  useRead,
  writeOnce,
} from './requests';
import { inTurn } from './turn';

const props = defineProps<{
  id: string;
  year: number;
  person: Person;
  notice: string;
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

const open = ref<Action | ''>('');
const forms = shallowRef<Record<Action, FormState>>({
  assign: { kind: 'clean' },
  approve: { kind: 'clean' },
  reject: { kind: 'clean' },
});
const ACTIONS: Action[] = ['assign', 'approve', 'reject'];
watch(
  () => ACTIONS.some((one) => forms.value[one].kind !== 'clean'),
  (held) => {
    emit('holds', held);
  },
);
// Whoever gets the people from /personen may give out a request, like whoever records.
const { people, findPeople } = usePeople();

const mayDecide = (one: ExpenseRequest) => one.stand === 'wacht_op_besluit' && one.beslisser === props.person.id;

/** The request, and for who decides what is left of its year. */
async function find(): Promise<{ one: ExpenseRequest | null; budget: Budget | null }> {
  const all = await request<ExpenseRequest[]>('/aanvragen');
  const one = all.find((other) => other.claim === props.id) ?? null;
  let budget: Budget | null = null;
  if (one && mayDecide(one)) {
    try {
      budget = await request<Budget>(`/begrotingen/${String(one.begrotingsjaar)}`);
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 403) throw error;
    }
  }
  return { one, budget };
}

const { data, failure, withoutRole, updated, load } = useRead(
  find,
  () => {
    if (props.keeping) failure.value = SIGNED_OUT;
    else emit('signed-out');
  },
  () => !props.active || open.value !== '',
);
void inTurn(findPeople);

// The last request that was there, so that a panel with something in it does not go away with it.
const one = shallowRef<ExpenseRequest | null>(null);
watch(data, (now) => {
  if (now?.one) one.value = now.one;
});
watch([one, () => props.active], ([now, active]) => {
  if (active) document.title = now ? `${requestName(now)} - Grip` : 'Aanvragen - Grip';
});

const there = computed(() => Boolean(data.value?.one));
const gone = computed(() => (data.value && !data.value.one ? 'Deze aanvraag is er niet (meer)' : ''));
const budget = computed(() => data.value?.budget ?? null);

const assigned = computed(() => one.value !== null && there.value && mayDecide(one.value));
const decides = computed(
  () => assigned.value && Boolean(one.value?.bevoegden?.some((other) => other.persoon === props.person.id)),
);
// The API refuses a decision, either way, from who may not see the amount.
const sees = computed(() => decides.value && one.value?.bedrag !== undefined);
const assigns = computed(() => {
  const now = one.value;
  // Without the list there is nobody to choose from.
  if (!now?.bevoegden || !there.value || !awaits(now)) return false;
  return people.value !== null || (now.stand === 'wacht_op_toewijzing' && now.wacht_op_jou);
});
const nobody = computed(() => assigns.value && one.value?.bevoegden?.length === 0);
const asked = computed(() => there.value && one.value !== null && one.value.aanvrager === props.person.id);
const withdraws = computed(() => asked.value && one.value !== null && awaits(one.value));

const facts = computed(() => {
  const now = one.value;
  if (!now) return [];
  const rows: [string, string | undefined][] = [
    ['Stand', standing(now)],
    ['Reden', now.besluit?.reden_tekst ?? undefined],
    ['Besluit', now.besluit?.eigen_aanvraag ? 'Over een eigen aanvraag' : undefined],
    ['Bedrag', now.bedrag === undefined ? undefined : euros(now.bedrag)],
    ['Begrotingsjaar', String(now.begrotingsjaar)],
    ['Gevraagd door', said(now.aanvrager_naam)],
    ['Gevraagd op', day(now.dag_van_aanvraag)],
    ['Voor', now.ten_gunste_van === null ? undefined : said(now.ten_gunste_van_naam)],
    // Null is not known or not there, and a missing field is not for this reader.
    ['Bij wie', now.opdrachtnemer === null ? 'Nog niet bekend' : said(now.opdrachtnemer_naam)],
    [
      'Begrotingsregel',
      now.begrotingsregel === null ? 'Geen begrotingsregel' : said(now.begrotingsregel_naam, 'Begrotingsregel'),
    ],
    ['Betaald uit', now.betaald_uit === null ? 'Niet uit een opdracht' : said(now.betaald_uit_naam, 'Opdracht')],
  ];
  return rows.filter((row): row is [string, string] => row[1] !== undefined);
});

const left = computed(() => {
  const of = one.value;
  const now = budget.value;
  if (!of || !now) return null;
  const year = `${String(of.begrotingsjaar)}, met deze aanvraag meegeteld`;
  if (now.tekort) return [`Tekort in ${year}`, euros(now.tekort)] as const;
  return now.beschikbaar === undefined ? null : ([`Beschikbaar in ${year}`, euros(now.beschikbaar)] as const);
});

const heading = useTemplateRef<HTMLElement>('heading');
async function focusHeading(): Promise<void> {
  await nextTick();
  // A panel or a dialog that closes gives the focus back first, to a button that can be gone.
  requestAnimationFrame(() => heading.value?.focus());
}
watch(one, (now, before) => {
  if (now && !before && props.notice) void focusHeading();
});
watch(
  () => props.active,
  (active) => {
    if (active) {
      void load();
      // Coming back by a button, the focus was on that button, which is gone now.
      if (props.arrived) void focusHeading();
      return;
    }
    // A panel or a dialog does not stay over another view.
    open.value = '';
    asking.value = false;
  },
);

const done = ref('');
const DONE: Record<Action, string> = {
  assign: 'De aanvraag is toegewezen',
  approve: 'De aanvraag is goedgekeurd',
  reject: 'De aanvraag is afgewezen',
};

// Whether the focus is due at the heading. An open panel keeps it until it is fully closed.
let due = false;

async function recorded(action: Action): Promise<void> {
  due = true;
  open.value = '';
  await load();
  done.value = DONE[action];
  void focusHeading();
}

function closed(): void {
  open.value = '';
  if (due) void focusHeading();
  due = false;
}

function start(action: Action): void {
  done.value = '';
  open.value = action;
}

const asking = ref(false);
const withdrawing = ref(false);
const withdrawFailure = ref('');
const withdrawal = writeOnce(`/aanvragen/${encodeURIComponent(props.id)}/intrekkingen`, 'POST');

async function withdraw(): Promise<void> {
  if (withdrawing.value) return;
  withdrawing.value = true;
  withdrawFailure.value = '';
  try {
    await withdrawal();
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    withdrawing.value = false;
    if (error.status !== 401) {
      withdrawFailure.value = error.message;
      await load();
    } else if (props.keeping) withdrawFailure.value = SIGNED_OUT;
    else emit('signed-out');
    return;
  }
  emit('open', null, 'De aanvraag is ingetrokken', true);
}

const announcement = computed(() => {
  if (gone.value) return gone.value;
  const now = one.value;
  if (!now) return '';
  if (done.value) return `${done.value}. ${standing(now)}`;
  if (updated.value) return `De aanvraag is bijgewerkt. ${standing(now)}`;
  return props.notice || 'De aanvraag is opgehaald';
});
</script>

<template>
  <nldd-link :href="requestAddress(year, null)" text="Alle aanvragen"></nldd-link>
  <nldd-spacer size="16"></nldd-spacer>

  <nldd-inline-dialog v-if="withoutRole" text="Deze aanvraag is voor jou niet te zien."></nldd-inline-dialog>
  <nldd-banner v-else-if="failure" variant="critical" :text="failure">
    <nldd-button slot="actions" text="Probeer opnieuw" @click="load"></nldd-button>
  </nldd-banner>
  <nldd-inline-dialog v-else-if="!data" variant="loading" text="De aanvraag wordt opgehaald"></nldd-inline-dialog>
  <nldd-inline-dialog v-else-if="gone && !one" :text="gone"></nldd-inline-dialog>

  <template v-if="one && !withoutRole">
    <template v-if="gone">
      <nldd-banner variant="warning" :text="gone"></nldd-banner>
      <nldd-spacer size="16"></nldd-spacer>
    </template>
    <template v-if="notice === SUBMITTED_ALREADY">
      <nldd-banner variant="neutral" :text="notice"></nldd-banner>
      <nldd-spacer size="16"></nldd-spacer>
    </template>
    <nldd-title ref="heading" tabindex="-1">
      <h1>{{ requestName(one) }}</h1>
    </nldd-title>
    <nldd-spacer size="24"></nldd-spacer>

    <template v-for="action in ACTIONS" :key="action">
      <template v-if="forms[action].kind === 'unfinished' && open !== action">
        <nldd-banner variant="warning" :text="(forms[action] as { notice: string }).notice">
          <nldd-button slot="actions" text="Ga verder" @click="start(action)"></nldd-button>
        </nldd-banner>
        <nldd-spacer size="24"></nldd-spacer>
      </template>
    </template>
    <template v-if="withdrawFailure">
      <nldd-banner variant="critical" :text="withdrawFailure"></nldd-banner>
      <nldd-spacer size="24"></nldd-spacer>
    </template>

    <nldd-list appearance="box-tinted" accessible-label="Gegevens van de aanvraag">
      <nldd-list-item v-for="[label, text] in facts" :key="label">
        <nldd-text-cell :overline="label">
          <p>{{ text }}</p>
        </nldd-text-cell>
      </nldd-list-item>
      <nldd-list-item v-if="decides && left">
        <nldd-text-cell :overline="left[0]" :text="left[1]"></nldd-text-cell>
      </nldd-list-item>
    </nldd-list>
    <nldd-spacer size="24"></nldd-spacer>

    <template v-if="one.toelichting_tekst">
      <nldd-title :heading-level="2" size="display-4" text="Toelichting"></nldd-title>
      <nldd-spacer size="8"></nldd-spacer>
      <!-- Read-only it draws the markdown without the marks, and no link with an unsafe scheme. -->
      <nldd-rich-text-editor
        embedded
        readonly
        :rows="1"
        accessible-label="Toelichting"
        :value="one.toelichting_tekst"
      ></nldd-rich-text-editor>
      <nldd-spacer size="32"></nldd-spacer>
    </template>

    <template v-if="nobody">
      <nldd-banner variant="warning" text="Niemand heeft een mandaat voor dit bedrag">
        <nldd-button slot="actions" text="Naar Mandaten" :href="`?jaar=${year}&deel=mandaten`"></nldd-button>
      </nldd-banner>
      <nldd-spacer size="24"></nldd-spacer>
    </template>
    <template v-if="assigned && one.bevoegden && !decides && !nobody">
      <nldd-banner variant="warning" text="Je hebt geen mandaat meer voor dit bedrag"></nldd-banner>
      <nldd-spacer size="24"></nldd-spacer>
    </template>
    <template v-else-if="decides && !sees">
      <nldd-banner variant="warning" text="Je kunt niet goedkeuren of afwijzen, want je mag het bedrag niet zien"></nldd-banner>
      <nldd-spacer size="24"></nldd-spacer>
    </template>
    <!-- A group shows at most three buttons. -->
    <nldd-button-group v-if="sees || (assigns && !nobody)">
      <nldd-button v-if="sees" appearance="primary" text="Keur goed" @click="start('approve')"></nldd-button>
      <nldd-button v-if="sees" appearance="secondary" text="Wijs af" @click="start('reject')"></nldd-button>
      <nldd-button
        v-if="assigns && !nobody"
        :appearance="one.stand === 'wacht_op_toewijzing' ? 'primary' : 'secondary'"
        :text="one.stand === 'wacht_op_toewijzing' ? 'Wijs toe' : 'Wijs anders toe'"
        @click="start('assign')"
      ></nldd-button>
    </nldd-button-group>
    <nldd-spacer v-if="withdraws && (sees || (assigns && !nobody))" size="8"></nldd-spacer>
    <nldd-button-group v-if="withdraws">
      <nldd-button
        appearance="secondary"
        text="Trek in"
        :loading="withdrawing || undefined"
        loading-text="Aan het intrekken"
        @click="asking = true"
      ></nldd-button>
    </nldd-button-group>

    <DecisionSheet
      v-for="action in ACTIONS"
      :key="action"
      :action="action"
      :open="open === action"
      :one="one"
      :gone="!there"
      :budget="budget"
      :person="person.id"
      :reread="load"
      @state="forms = { ...forms, [action]: $event }"
      @close="closed"
      @recorded="recorded(action)"
      @changed="load"
    />
    <ConfirmDialog
      :open="asking"
      text="Aanvraag intrekken?"
      supporting-text="Er wordt dan niet meer over besloten. Wil je het toch, dan vraag je het opnieuw aan."
      keep="Laat staan"
      confirm="Trek in"
      @close="asking = false"
      @confirmed="withdraw"
    />
  </template>

  <nldd-visually-hidden role="status">{{ announcement }}</nldd-visually-hidden>
</template>
