<script setup lang="ts">
import { ref, shallowRef } from 'vue';

import type { Claim } from './api';
import BasisForm from './BasisForm.vue';
import FormSheet from './FormSheet.vue';
import type { FormState } from './recording';

/** `waitsFor` is the address of the request of this claim while that waits for a decision, and else empty. */
const props = defineProps<{ open: boolean; year: number; claim: Claim; waitsFor: string }>();
const emit = defineEmits<{ close: []; recorded: []; changed: []; state: [FormState]; 'signed-out': [] }>();

// What the form is about. It stays that while the form is kept, also when another claim or year is shown.
const about = shallowRef(props.claim);
const ofYear = ref(props.year);

function begin(): void {
  about.value = props.claim;
  ofYear.value = props.year;
}

/** Closes, so that the overview is read again and says what was recorded. */
function abandon(): void {
  emit('close');
  emit('changed');
}
</script>

<template>
  <FormSheet
    :open="open"
    title="Toezegging, offerte of opdrachtbrief"
    anchor="grondslag-titel"
    @begin="begin"
    @close="emit('close')"
    @changed="emit('changed')"
    @state="emit('state', $event)"
  >
    <template #default="{ draft, keep, discard }">
      <BasisForm
        :key="draft"
        :claim="about"
        :year="ofYear"
        :waits-for="about.claim === claim.claim ? waitsFor : ''"
        @state="keep"
        @recorded="emit('recorded')"
        @discard="discard"
        @abandon="abandon"
        @signed-out="emit('signed-out')"
      />
    </template>
  </FormSheet>
</template>
