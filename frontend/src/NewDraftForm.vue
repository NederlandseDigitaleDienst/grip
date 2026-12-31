<script setup lang="ts">
import { nextTick, ref, useTemplateRef } from 'vue';

import { type Errors, marked, value } from './fields';
import FormEnd from './FormEnd.vue';
import { type FormState, useSending, writer } from './recording';

const emit = defineEmits<{ state: [FormState]; made: [id: string]; discard: []; abandon: [] }>();

const description = ref('');
const errors = ref<Errors>({});

const write = writer();
const { busy, unsure, stopped, signedOut, failure, send } = useSending((next) => {
  emit('state', next);
});

const form = useTemplateRef<HTMLFormElement>('form');

const notice = () =>
  unsure.value || stopped.value ? 'Het is niet zeker of het concept is gemaakt.' : 'Er is nog geen concept.';

async function save(): Promise<void> {
  if (busy.value || stopped.value) return;
  errors.value = description.value.trim() ? {} : { description: 'Vul in waar het voor is.' };
  if (errors.value.description) {
    await nextTick();
    form.value?.querySelector<HTMLElement>('[data-field="description"]')?.focus();
    return;
  }
  const sent = await send(() => write('/concepten', { omschrijving: description.value.trim() }));
  if (sent) {
    emit('state', { kind: 'clean' });
    emit('made', sent.outcome);
  } else {
    emit('state', { kind: 'unfinished', notice: notice() });
  }
}

/** An empty form would invite a second draft, so it is only given when nothing can have been made. */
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
        <nldd-form-field label="Waar is het voor?" supporting-label="Zoals Hotel voor de teamdagen">
          <nldd-text-field
            v-bind="marked(errors, 'description')"
            :value="description"
            :maxlength="2000"
            :readonly="busy || unsure || undefined"
            @input="description = value($event)"
          ></nldd-text-field>
          <nldd-validation-list>
            <nldd-validation-item id="fout-description">{{ errors.description }}</nldd-validation-item>
          </nldd-validation-list>
        </nldd-form-field>
      </nldd-form-section>
      <FormEnd
        :failure="failure"
        :busy="busy"
        :unsure="unsure"
        :stopped="stopped"
        :signed-out="signedOut"
        save="Ga verder"
        look="Kijk bij Aanvragen wat er staat."
        @discard="giveUp"
      />
    </form>
  </nldd-form>
</template>
