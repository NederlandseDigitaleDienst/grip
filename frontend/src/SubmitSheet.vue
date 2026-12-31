<script setup lang="ts">
import type { Person } from './api';
import FormSheet from './FormSheet.vue';
import type { FormState } from './recording';
import SubmitForm from './SubmitForm.vue';

defineProps<{
  open: boolean;
  id: string;
  year: number;
  person: Person;
  reread: () => Promise<unknown>;
  settled: () => Promise<boolean>;
}>();
const emit = defineEmits<{ close: []; submitted: []; changed: []; state: [FormState] }>();

function abandon(): void {
  emit('close');
  emit('changed');
}
</script>

<template>
  <FormSheet
    :open="open"
    title="Indienen"
    anchor="indienen-titel"
    @close="emit('close')"
    @changed="emit('changed')"
    @state="emit('state', $event)"
  >
    <template #default="{ draft, keep, discard }">
      <SubmitForm
        :key="draft"
        :id="id"
        :year="year"
        :person="person"
        :reread="reread"
        :settled="settled"
        @state="keep"
        @submitted="emit('submitted')"
        @discard="discard"
        @abandon="abandon"
      />
    </template>
  </FormSheet>
</template>
