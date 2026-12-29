<script setup lang="ts">
import { computed, nextTick, ref, useTemplateRef, watch } from 'vue';

import { ApiError, type Organisation, type Person, request } from './api';
import { type Role, ROLES } from './roles';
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
  saved: [Person];
  failed: [message: string];
  'signed-out': [];
}>();

const role = ref<Role | ''>('');
const organisation = ref('');
const busy = ref(false);
// The outcome of the last attempt is not known, so only the same choice may go out again.
const unsure = ref(false);
const failure = ref('');
const errors = ref<{ role?: string; organisation?: string }>({});

// A write of a role takes no key (GDR 0028): what waits is kept by the server, so nothing here has to be.
function fill(): void {
  // A role that may be old is not filled in: saving it would undo a change.
  role.value = props.read ? (props.person.rol ?? '') : '';
  organisation.value = props.read ? (props.person.organisatie?.id ?? '') : '';
}

function start(): void {
  fill();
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
watch(
  () => props.read,
  (read) => {
    if (read && !busy.value && !unsure.value && !role.value && !organisation.value) fill();
  },
);

const locked = computed(() => busy.value || unsure.value);
const title = computed(() => (props.person.rol ? 'Rol wijzigen' : 'Rol geven'));
const action = computed(() => {
  if (unsure.value) return 'Probeer opnieuw';
  return props.person.rol ? 'Wijzig rol' : 'Geef rol';
});

const form = useTemplateRef<HTMLFormElement>('form');

async function save(): Promise<void> {
  if (busy.value) return;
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
  busy.value = true;
  emit('busy', true);
  failure.value = '';
  const person = props.person;
  const body = JSON.stringify({ rol: role.value, organisatie: organisation.value });
  try {
    await inTurn(() =>
      request(`/personen/${person.id}/rol`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body }),
    );
    unsure.value = false;
    busy.value = false;
    emit('busy', false);
    emit('saved', person);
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
  const detail = (event as CustomEvent<{ value?: Role } | null>).detail;
  if (detail?.value) role.value = detail.value;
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
        <nldd-top-title-bar slot="header" :text="title" dismiss-text="Sluit" collapse-anchor="rol-titel"></nldd-top-title-bar>
        <nldd-simple-section>
          <nldd-title id="rol-titel" slot="header" :heading-level="1" size="display-3" :text="title"></nldd-title>
          <nldd-rich-text>
            <p>{{ person.naam ?? 'Zonder naam' }}</p>
          </nldd-rich-text>
          <nldd-spacer size="16"></nldd-spacer>
          <nldd-form novalidate>
            <form ref="form" novalidate @submit.prevent="save">
              <nldd-form-section>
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

              <template v-if="own && role && role !== 'beheerder'">
                <nldd-banner variant="warning" text="Daarna kun je zelf geen rollen meer geven."></nldd-banner>
                <nldd-spacer size="16"></nldd-spacer>
              </template>
              <template v-if="failure">
                <nldd-banner variant="critical" :text="failure">
                  <nldd-button v-if="unsure" slot="actions" type="button" text="Begin opnieuw" @click="start"></nldd-button>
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
