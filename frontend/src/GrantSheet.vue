<script setup lang="ts">
import { ref } from 'vue';

import FormSheet from './FormSheet.vue';
import GrantForm from './GrantForm.vue';
import type { FormState } from './recording';

const props = defineProps<{ open: boolean; year: number }>();
const emit = defineEmits<{ close: []; recorded: [year: number]; changed: []; state: [FormState] }>();

// It stays that while the form is kept, also when another year is shown.
const ofYear = ref(props.year);

/** Closes, so that the overview is read again and says what was recorded. */
function abandon(): void {
  emit('close');
  emit('changed');
}
</script>

<template>
  <FormSheet
    :open="open"
    :title="`Toekenning voor ${ofYear}`"
    anchor="toekenning-titel"
    @begin="ofYear = year"
    @close="emit('close')"
    @changed="emit('changed')"
    @state="emit('state', $event)"
  >
    <template #default="{ draft, keep, discard }">
      <GrantForm
        :key="draft"
        :year="ofYear"
        @state="keep"
        @recorded="emit('recorded', ofYear)"
        @discard="discard"
        @abandon="abandon"
      />
    </template>
  </FormSheet>
</template>
