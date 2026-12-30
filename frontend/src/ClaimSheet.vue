<script setup lang="ts">
import { ref, shallowRef, watch } from 'vue';

import type { Claim, Person } from './api';
import ClaimForm from './ClaimForm.vue';
import FormSheet from './FormSheet.vue';
import type { FormState } from './recording';

const props = defineProps<{ open: boolean; year: number; people: Person[]; claims: Claim[]; claimsYear: number }>();
const emit = defineEmits<{
  close: [];
  recorded: [reasonDropped: boolean];
  changed: [];
  state: [FormState];
  'signed-out': [];
}>();

const title = ref(props.year);
// The claims of the year of the form. While another year loads, the overview still has the previous one.
const ofYear = shallowRef<Claim[]>([]);

function begin(): void {
  title.value = props.year;
  ofYear.value = props.claimsYear === props.year ? props.claims : [];
}

watch(
  [() => props.claims, () => props.claimsYear, title],
  () => {
    if (props.claimsYear === title.value) ofYear.value = props.claims;
  },
  { immediate: true },
);
</script>

<template>
  <FormSheet
    :open="open"
    :title="`Opdracht of uitgave op budget ${title}`"
    anchor="claim-titel"
    @begin="begin"
    @close="emit('close')"
    @changed="emit('changed')"
    @state="emit('state', $event)"
  >
    <template #default="{ draft, keep, discard }">
      <ClaimForm
        :key="draft"
        :year="title"
        :people="people"
        :claims="ofYear"
        @state="keep"
        @recorded="emit('recorded', $event)"
        @discard="discard"
        @signed-out="emit('signed-out')"
      />
    </template>
  </FormSheet>
</template>
