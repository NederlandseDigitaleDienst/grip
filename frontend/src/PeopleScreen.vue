<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, shallowRef } from 'vue';

import { ApiError, type Organisation, type Person, request, type RoleDifference } from './api';
import { sameAnswer, useLiveRefresh } from './live';
import PartTabs from './PartTabs.vue';
import { ROLES } from './roles';
import RoleSheet from './RoleSheet.vue';
import { inTurn } from './turn';
import { yearInAddress } from './year';

const props = defineProps<{ person: Person }>();
const emit = defineEmits<{ 'signed-out': [] }>();

const EXPLANATIONS: Record<RoleDifference['soort'], string> = {
  staat_klaar: 'Deze wijziging is nog niet afgemaakt',
  gestopt: 'Deze wijziging is gestopt en geldt niet. Geef de rol die klopt',
  niet_vastgelegd: 'Deze rol geldt, maar is nog niet vastgelegd',
  telt_niet: 'Deze rol is vastgelegd, maar geldt niet. Geef de rol die klopt',
};
const NOT_ALLOWED = 'Alleen de beheerder ziet de personen.';

const year = yearInAddress();
const data = shallowRef<{ people: Person[]; organisations: Organisation[] } | null>(null);
const differences = shallowRef<RoleDifference[]>([]);
const failure = ref('');
const differencesFailure = ref('');
const forbidden = ref(false);
// Whether the people were read after whatever was done last.
const read = ref(false);
// Whether what is shown came in the place of something else, without being asked for.
const updated = ref(false);
// Whether the panel is.
const open = ref(false);
let latest = 0;

/** Whether the request was refused for who asks it, and what that means is done. */
function refused(error: ApiError): boolean {
  if (error.status === 401) emit('signed-out');
  if (error.status === 403) {
    forbidden.value = true;
    data.value = null;
    differences.value = [];
  }
  return error.status === 401 || error.status === 403;
}

/** The people first, and then what differs, because that reads everything that was recorded. */
async function load(): Promise<void> {
  const turn = ++latest;
  failure.value = '';
  differencesFailure.value = '';
  differences.value = [];
  read.value = false;
  updated.value = false;
  await started;
  if (turn !== latest) return;
  try {
    const [people, organisations] = await Promise.all([
      request<Person[]>('/personen'),
      request<Organisation[]>('/organisaties'),
    ]);
    if (turn !== latest) return;
    data.value = { people, organisations };
    forbidden.value = false;
    chosen.value = people.find((person) => person.id === chosen.value?.id) ?? chosen.value;
    read.value = true;
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    if (turn !== latest || refused(error)) return;
    failure.value = error.message;
    return;
  }
  await inTurn(async () => {
    if (turn !== latest) return;
    // Every write waits for its turn, so no newer load starts while this runs.
    try {
      differences.value = await request<RoleDifference[]>('/rolverschillen');
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      if (!refused(error)) differencesFailure.value = error.message;
    }
  });
}

/** Reads both behind what is shown, which stays when this fails. Tells whether it is up to date now. */
function refresh(): Promise<boolean> {
  const turn = latest;
  const left = () => turn !== latest || open.value;
  return inTurn(async () => {
    try {
      if (left()) return turn !== latest;
      const people = await request<Person[]>('/personen');
      const organisations = await request<Organisation[]>('/organisaties');
      if (left()) return turn !== latest;
      const differing = await request<RoleDifference[]>('/rolverschillen');
      if (left()) return turn !== latest;
      failure.value = '';
      differencesFailure.value = '';
      forbidden.value = false;
      read.value = true;
      const answer = { people, organisations };
      if (sameAnswer([data.value, differences.value], [answer, differing])) return true;
      updated.value = data.value !== null;
      data.value = answer;
      differences.value = differing;
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      if (left()) return turn !== latest;
      return refused(error);
    }
    return true;
  });
}

const started = useLiveRefresh(refresh, () => open.value);
onMounted(() => {
  document.title = 'Personen - Grip';
  return load();
});
onUnmounted(() => {
  latest += 1;
});

/* The panel. */

const chosen = shallowRef<Person | null>(null);
const busy = ref(false);
/** What went well just now, and for whom. */
const done = shallowRef<{ text: string; name: string } | null>(null);
/** What went wrong after the panel was closed. */
const late = shallowRef<{ name: string; message: string } | null>(null);

const name = (person: Person | undefined) => person?.naam ?? 'Zonder naam';

function choose(person: Person): void {
  done.value = null;
  late.value = null;
  repairFailure.value = null;
  // While a change is on its way the panel stays about that one.
  if (!busy.value) chosen.value = person;
  open.value = true;
}

function saved(person: Person): void {
  open.value = false;
  repairFailure.value = null;
  done.value = { text: 'De rol is gewijzigd', name: name(person) };
  void load();
}

// A change can have been finished, or be waiting, also when the request failed.
function failed(message: string): void {
  if (!open.value) late.value = { name: name(chosen.value ?? undefined), message };
  void load();
}

/* What differs. */

const repairing = ref('');
const repairFailure = shallowRef<{ text: string; name: string } | null>(null);

const found = computed(() =>
  differences.value.map((difference) => {
    const person = data.value?.people.find((other) => other.id === difference.persoon);
    const organisation = data.value?.organisations.find((other) => other.id === difference.organisatie);
    const role = ROLES[difference.rol];
    return {
      ...difference,
      found: person,
      name: name(person),
      wanted: organisation ? `${role} namens ${organisation.naam}` : role,
    };
  }),
);

/** Finishes a change that waits, or records the role that is named. */
async function repair(difference: RoleDifference & { name: string }): Promise<void> {
  if (repairing.value) return;
  repairing.value = difference.roltoekenning;
  repairFailure.value = null;
  done.value = null;
  const named = difference.soort === 'niet_vastgelegd' ? [difference.roltoekenning] : [];
  const finishing = difference.soort === 'staat_klaar';
  try {
    const left = await inTurn(() =>
      request<RoleDifference[]>('/rolverschillen/herstel', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ roltoekenningen: named }),
      }),
    );
    // The answer is what still differs. A change that was stopped is in it.
    if (left.some((other) => other.roltoekenning === difference.roltoekenning)) {
      const text = finishing ? 'De wijziging is niet afgemaakt' : 'De rol is niet vastgelegd';
      repairFailure.value = { text, name: difference.name };
    } else {
      const text = finishing ? 'De wijziging is afgemaakt' : 'De rol is vastgelegd';
      done.value = { text, name: difference.name };
    }
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    if (refused(error)) return;
    repairFailure.value = { text: error.message, name: difference.name };
  } finally {
    repairing.value = '';
  }
  await load();
}

const announcement = computed(() => {
  if (forbidden.value) return NOT_ALLOWED;
  if (!data.value || failure.value) return '';
  return `De personen zijn ${updated.value ? 'bijgewerkt' : 'opgehaald'}`;
});
</script>

<template>
  <nldd-simple-section>
    <PartTabs :key="String(forbidden)" part="personen" :year="year" />
    <nldd-title :heading-level="1" text="Personen"></nldd-title>
    <nldd-spacer size="24"></nldd-spacer>

    <template v-if="done">
      <nldd-banner variant="success" :text="done.text">
        <nldd-rich-text>
          <p>{{ done.name }}</p>
        </nldd-rich-text>
      </nldd-banner>
      <nldd-spacer size="24"></nldd-spacer>
    </template>
    <template v-if="late">
      <nldd-banner variant="critical" :text="late.message">
        <nldd-rich-text>
          <p>Dit gaat over de rol van {{ late.name }}.</p>
        </nldd-rich-text>
      </nldd-banner>
      <nldd-spacer size="24"></nldd-spacer>
    </template>

    <nldd-inline-dialog v-if="forbidden" :text="NOT_ALLOWED"></nldd-inline-dialog>
    <nldd-banner v-else-if="failure" variant="critical" :text="failure">
      <nldd-button slot="actions" text="Probeer opnieuw" @click="load"></nldd-button>
    </nldd-banner>
    <nldd-inline-dialog v-else-if="!data" variant="loading" text="De personen worden opgehaald"></nldd-inline-dialog>
    <template v-else>
      <template v-if="repairFailure">
        <nldd-banner variant="critical" :text="repairFailure.text">
          <nldd-rich-text>
            <p>Dit gaat over de rol van {{ repairFailure.name }}.</p>
          </nldd-rich-text>
        </nldd-banner>
        <nldd-spacer size="24"></nldd-spacer>
      </template>
      <template v-if="differencesFailure">
        <nldd-banner variant="warning" :text="differencesFailure">
          <nldd-button slot="actions" text="Probeer opnieuw" @click="load"></nldd-button>
        </nldd-banner>
        <nldd-spacer size="24"></nldd-spacer>
      </template>
      <template v-for="difference in found" :key="difference.roltoekenning">
        <nldd-banner variant="warning" :text="EXPLANATIONS[difference.soort]">
          <nldd-rich-text>
            <p>{{ difference.name }}: {{ difference.wanted }}</p>
          </nldd-rich-text>
          <nldd-button
            v-if="difference.soort === 'staat_klaar' || difference.soort === 'niet_vastgelegd'"
            slot="actions"
            :text="difference.soort === 'staat_klaar' ? 'Maak af' : 'Leg vast'"
            :accessible-label="`${difference.soort === 'staat_klaar' ? 'Maak af' : 'Leg vast'}, ${difference.name}`"
            :loading="repairing === difference.roltoekenning || undefined"
            @click="repair(difference)"
          ></nldd-button>
          <nldd-button
            v-else-if="difference.found"
            slot="actions"
            text="Kies de rol"
            :accessible-label="`Kies de rol, ${difference.name}`"
            @click="choose(difference.found)"
          ></nldd-button>
        </nldd-banner>
        <nldd-spacer size="12"></nldd-spacer>
      </template>

      <nldd-list appearance="box-tinted" accessible-label="Personen">
        <nldd-list-item v-for="other in data.people" :key="other.id" button @click="choose(other)">
          <nldd-text-cell>
            <p>{{ name(other) }}</p>
            <p slot="supporting-text">
              <template v-if="other.rol">
                {{ ROLES[other.rol] }}<template v-if="other.organisatie"> namens {{ other.organisatie.naam }}</template>
              </template>
              <template v-else>Nog geen rol</template>
            </p>
          </nldd-text-cell>
          <nldd-spacer-cell size="12"></nldd-spacer-cell>
          <nldd-icon-cell icon="chevron-right" size="20" color="secondary"></nldd-icon-cell>
        </nldd-list-item>
      </nldd-list>
    </template>
  </nldd-simple-section>

  <RoleSheet
    v-if="chosen"
    :open="open"
    :person="chosen"
    :read="read"
    :own="chosen.id === props.person.id"
    :organisations="data?.organisations ?? []"
    @close="open = false"
    @busy="busy = $event"
    @saved="saved"
    @failed="failed"
    @signed-out="emit('signed-out')"
  />

  <nldd-visually-hidden role="status">{{ announcement }}</nldd-visually-hidden>
</template>
