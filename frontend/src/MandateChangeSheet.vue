<script setup lang="ts">
import { computed, shallowRef } from 'vue';

import type { Person } from './api';
import FormSheet from './FormSheet.vue';
import MandateChangeForm from './MandateChangeForm.vue';
import type { Change } from './mandates';
import type { FormState } from './recording';

const props = defineProps<{ open: boolean; change: Change; people: Person[] }>();
const emit = defineEmits<{ close: []; recorded: [Change]; changed: []; state: [FormState] }>();

// What the form is about. It stays that while the form is kept, also when another change is chosen.
const about = shallowRef<Change>(props.change);

const TITLES = {
  persoon: 'Persoon toevoegen',
  beeindigen: 'Beëindigen',
  eind_intrekken: 'Laatste dag intrekken',
  intrekken: 'Ingevoerd per vergissing',
};
const title = computed(() => TITLES[about.value.kind]);

/** Closes, so that the register is read again and says what was recorded. */
function abandon(): void {
  emit('close');
  emit('changed');
}
</script>

<template>
  <FormSheet
    :open="open"
    :title="title"
    anchor="wijziging-titel"
    @begin="about = change"
    @close="emit('close')"
    @changed="emit('changed')"
    @state="emit('state', $event)"
  >
    <template #default="{ draft, keep, discard }">
      <MandateChangeForm
        :key="draft"
        :change="about"
        :people="people"
        @state="keep"
        @recorded="emit('recorded', about)"
        @discard="discard"
        @abandon="abandon"
        @outdated="emit('changed')"
      />
    </template>
  </FormSheet>
</template>
