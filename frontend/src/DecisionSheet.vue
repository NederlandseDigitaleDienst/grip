<script setup lang="ts">
import type { Budget } from './api';
import DecisionForm from './DecisionForm.vue';
import FormSheet from './FormSheet.vue';
import type { FormState } from './recording';
import type { Action, ExpenseRequest } from './requests';

defineProps<{
  action: Action;
  open: boolean;
  one: ExpenseRequest;
  gone: boolean;
  budget: Budget | null;
  person: string;
  reread: () => Promise<unknown>;
}>();
const emit = defineEmits<{ close: []; recorded: []; changed: []; state: [FormState] }>();

const TITLES: Record<Action, string> = { assign: 'Toewijzen', approve: 'Goedkeuren', reject: 'Afwijzen' };

function abandon(): void {
  emit('close');
  emit('changed');
}
</script>

<template>
  <FormSheet
    :open="open"
    :title="TITLES[action]"
    :anchor="`besluit-${action}-titel`"
    @close="emit('close')"
    @changed="emit('changed')"
    @state="emit('state', $event)"
  >
    <template #default="{ draft, keep, discard }">
      <DecisionForm
        :key="draft"
        :action="action"
        :one="one"
        :gone="gone"
        :budget="budget"
        :person="person"
        :reread="reread"
        @state="keep"
        @recorded="emit('recorded')"
        @discard="discard"
        @abandon="abandon"
      />
    </template>
  </FormSheet>
</template>
