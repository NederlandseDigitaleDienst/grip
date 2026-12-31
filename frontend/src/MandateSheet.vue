<script setup lang="ts">
import type { Organisation } from './api';
import FormSheet from './FormSheet.vue';
import MandateForm from './MandateForm.vue';
import type { Fn } from './mandates';
import type { FormState } from './recording';

defineProps<{ open: boolean; functions: Fn[]; organisations: Organisation[] }>();
const emit = defineEmits<{ close: []; recorded: [name: string]; changed: []; state: [FormState] }>();

/** Closes, so that the register is read again and says what was recorded. */
function abandon(): void {
  emit('close');
  emit('changed');
}
</script>

<template>
  <FormSheet
    :open="open"
    title="Mandaat toevoegen"
    anchor="mandaat-titel"
    @close="emit('close')"
    @changed="emit('changed')"
    @state="emit('state', $event)"
  >
    <template #default="{ draft, keep, discard }">
      <MandateForm
        :key="draft"
        :functions="functions"
        :organisations="organisations"
        @state="keep"
        @recorded="emit('recorded', $event)"
        @discard="discard"
        @abandon="abandon"
      />
    </template>
  </FormSheet>
</template>
