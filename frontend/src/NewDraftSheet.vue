<script setup lang="ts">
import FormSheet from './FormSheet.vue';
import NewDraftForm from './NewDraftForm.vue';
import type { FormState } from './recording';

defineProps<{ open: boolean }>();
const emit = defineEmits<{ close: []; made: [id: string]; changed: []; state: [FormState] }>();

/** Closes, so that the list is read again and says what was made. */
function abandon(): void {
  emit('close');
  emit('changed');
}
</script>

<template>
  <FormSheet
    :open="open"
    title="Uitgave aanvragen"
    anchor="aanvraag-titel"
    @close="emit('close')"
    @changed="emit('changed')"
    @state="emit('state', $event)"
  >
    <template #default="{ draft, keep, discard }">
      <NewDraftForm :key="draft" @state="keep" @made="emit('made', $event)" @discard="discard" @abandon="abandon" />
    </template>
  </FormSheet>
</template>
