<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, useTemplateRef, watch } from 'vue';

import { ApiError, type BudgetLevel, type HeldRole, type Organisation, type Person, request, type Role } from './api';
import { describedRole, LEAST, LEVELS, ROLES } from './roles';
import { inTurn } from './turn';

const props = defineProps<{
  open: boolean;
  person: Person;
  /** Whether the person was read after whatever was done last. */
  read: boolean;
  own: boolean;
  organisations: Organisation[];
}>();
const emit = defineEmits<{
  close: [];
  busy: [boolean];
  saved: [person: Person, text: string];
  failed: [message: string];
  'signed-out': [];
}>();

const role = ref<Role | ''>('');
const level = ref<BudgetLevel>(LEAST);
const organisation = ref('');
/** The role that is about to end, which takes the place of the form. */
const ending = shallowRef<HeldRole | null>(null);
const busy = ref(false);
// The outcome of the last attempt is not known, so only the same change may go out again.
const unsure = ref(false);
const failure = ref('');
const errors = ref<{ role?: string; organisation?: string }>({});

function start(): void {
  role.value = '';
  level.value = LEAST;
  organisation.value = '';
  ending.value = null;
  unsure.value = false;
  failure.value = '';
  errors.value = {};
}

watch(
  () => props.open,
  (open) => {
    if (open && !busy.value) start();
  },
  { immediate: true },
);

const locked = computed(() => busy.value || unsure.value);
const title = computed(() => (ending.value ? 'Rol beëindigen' : 'Rollen'));
const action = computed(() => {
  if (unsure.value) return 'Probeer opnieuw';
  return ending.value ? 'Beëindig rol' : 'Geef rol';
});
/** Whether the person who is signed in takes away the last role that lets them give one. */
const losing = computed(() => {
  const others = props.person.rollen.filter((other) => other.id !== ending.value?.id);
  return props.own && ending.value?.rol === 'beheerder' && !others.some((other) => other.rol === 'beheerder');
});

const form = useTemplateRef<HTMLFormElement>('form');
const heading = useTemplateRef<HTMLElement>('heading');

/** The button that was pressed goes away with this, so the focus goes to what comes in its place. */
async function show(ends: HeldRole | null): Promise<void> {
  start();
  ending.value = ends;
  await nextTick();
  heading.value?.focus();
}

async function save(): Promise<void> {
  if (busy.value) return;
  if (ending.value) {
    await send(`/personen/${props.person.id}/rollen/${ending.value.id}`, { method: 'DELETE' }, 'De rol is beëindigd');
    return;
  }
  errors.value = {
    ...(!role.value && { role: 'Kies een rol.' }),
    // Never send what the list does not show.
    ...(!props.organisations.some((other) => other.id === organisation.value) && {
      organisation: 'Kies een organisatie.',
    }),
  };
  const [first] = Object.keys(errors.value);
  if (first) {
    await nextTick();
    form.value?.querySelector<HTMLElement>(`[data-field="${first}"]`)?.focus();
    return;
  }
  const body = JSON.stringify({
    rol: role.value,
    budgetinzage: role.value === 'beheerder' ? 'alles' : level.value,
    organisatie: organisation.value,
  });
  const headers = { 'Content-Type': 'application/json' };
  await send(`/personen/${props.person.id}/rollen`, { method: 'POST', headers, body }, 'De rol is gegeven');
}

// A write of a role takes no key (GDR 0033): what waits is kept by the server, so nothing here has to be.
async function send(path: string, init: RequestInit, text: string): Promise<void> {
  busy.value = true;
  emit('busy', true);
  failure.value = '';
  const person = props.person;
  try {
    await inTurn(() => request(path, init));
    unsure.value = false;
    busy.value = false;
    emit('busy', false);
    emit('saved', person, text);
  } catch (error) {
    busy.value = false;
    emit('busy', false);
    if (!(error instanceof ApiError)) throw error;
    if (error.status === 401) {
      emit('signed-out');
      return;
    }
    failure.value = error.message;
    unsure.value = error.status === 0 || error.status >= 500;
    emit('failed', error.message);
  }
}

/** A field of the design system gives its value in the detail of the event. */
function chooseRole(event: Event): void {
  role.value = (event as CustomEvent<{ value?: Role } | null>).detail?.value ?? role.value;
}

function chooseLevel(event: Event): void {
  level.value = (event as CustomEvent<{ value?: BudgetLevel } | null>).detail?.value ?? level.value;
}

function marked(field: 'role' | 'organisation'): Record<string, unknown> {
  const wrong = field in errors.value;
  return { 'data-field': field, invalid: wrong || undefined, unmet: wrong ? `fout-${field}` : undefined };
}
</script>

<template>
  <Teleport to="body">
    <!-- The sheet opens as soon as it is there, before its title bar can give it a name. -->
    <nldd-sheet
      placement="right"
      width="480px"
      :accessible-label="title"
      :open="open || undefined"
      @close="emit('close')"
    >
      <nldd-page sticky-header>
        <nldd-top-title-bar
          slot="header"
          :text="title"
          :back-text="ending && !busy ? 'Rollen' : undefined"
          dismiss-text="Sluit"
          collapse-anchor="rol-titel"
          @back="show(null)"
        ></nldd-top-title-bar>
        <nldd-simple-section>
          <nldd-title
            id="rol-titel"
            ref="heading"
            slot="header"
            tabindex="-1"
            :heading-level="1"
            size="display-3"
            :text="title"
          ></nldd-title>
          <nldd-rich-text>
            <p>{{ person.naam ?? 'Zonder naam' }}</p>
            <p v-if="ending">{{ describedRole(ending) }}</p>
          </nldd-rich-text>
          <nldd-spacer size="16"></nldd-spacer>

          <template v-if="!ending && person.rollen.length">
            <nldd-list type="form" appearance="box-tinted" accessible-label="Rollen die gelden">
              <nldd-list-item v-for="other in person.rollen" :key="other.id">
                <nldd-text-cell>
                  <p>{{ describedRole(other) }}</p>
                </nldd-text-cell>
                <nldd-spacer-cell size="12"></nldd-spacer-cell>
                <nldd-cell>
                  <nldd-button
                    size="sm"
                    text="Beëindig"
                    :accessible-label="`Beëindig ${describedRole(other)}`"
                    :disabled="!read || locked || undefined"
                    @click="show(other)"
                  ></nldd-button>
                </nldd-cell>
              </nldd-list-item>
            </nldd-list>
            <nldd-spacer size="32"></nldd-spacer>
          </template>

          <nldd-form novalidate>
            <form ref="form" novalidate @submit.prevent="save">
              <nldd-form-section v-if="!ending">
                <nldd-title slot="header" :heading-level="2" size="display-5" text="Rol geven"></nldd-title>
                <nldd-form-field label="Rol">
                  <nldd-radio-button-group
                    v-bind="marked('role')"
                    name="rol"
                    :disabled="locked || undefined"
                    @change="chooseRole"
                  >
                    <nldd-radio-button-field
                      v-for="(label, value) in ROLES"
                      :key="value"
                      :value="value"
                      :label="label"
                      :checked="role === value || undefined"
                    ></nldd-radio-button-field>
                  </nldd-radio-button-group>
                  <nldd-validation-list>
                    <nldd-validation-item id="fout-role">{{ errors.role }}</nldd-validation-item>
                  </nldd-validation-list>
                </nldd-form-field>
                <nldd-form-field v-if="role !== 'beheerder'" label="Ziet van het budget">
                  <nldd-radio-button-group
                    name="budgetinzage"
                    :disabled="locked || undefined"
                    @change="chooseLevel"
                  >
                    <nldd-radio-button-field
                      v-for="(label, value) in LEVELS"
                      :key="value"
                      :value="value"
                      :label="label"
                      :checked="level === value || undefined"
                    ></nldd-radio-button-field>
                  </nldd-radio-button-group>
                </nldd-form-field>
                <nldd-form-field label="Namens">
                  <nldd-dropdown v-bind="marked('organisation')" :disabled="locked || undefined">
                    <select v-model="organisation">
                      <option value="">Kies een organisatie</option>
                      <option v-for="other in organisations" :key="other.id" :value="other.id">{{ other.naam }}</option>
                    </select>
                  </nldd-dropdown>
                  <nldd-validation-list>
                    <nldd-validation-item id="fout-organisation">{{ errors.organisation }}</nldd-validation-item>
                  </nldd-validation-list>
                </nldd-form-field>
              </nldd-form-section>

              <template v-if="losing">
                <nldd-banner variant="warning" text="Daarna kun je zelf geen rollen meer geven."></nldd-banner>
                <nldd-spacer size="16"></nldd-spacer>
              </template>
              <template v-if="failure">
                <nldd-banner variant="critical" :text="failure">
                  <nldd-button
                    v-if="unsure"
                    slot="actions"
                    type="button"
                    text="Begin opnieuw"
                    @click="show(null)"
                  ></nldd-button>
                </nldd-banner>
                <nldd-spacer size="16"></nldd-spacer>
              </template>
              <nldd-form-actions>
                <nldd-button-group>
                  <nldd-button
                    type="submit"
                    appearance="primary"
                    :text="action"
                    :loading="busy || undefined"
                    loading-text="Aan het vastleggen"
                  ></nldd-button>
                </nldd-button-group>
              </nldd-form-actions>
            </form>
          </nldd-form>
        </nldd-simple-section>
      </nldd-page>
    </nldd-sheet>
  </Teleport>
</template>
