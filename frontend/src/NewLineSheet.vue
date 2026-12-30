<script setup lang="ts">
import { ref, shallowRef, watch } from 'vue';

import type { BudgetLine } from './api';
import FormSheet from './FormSheet.vue';
import NewLineForm from './NewLineForm.vue';
import type { FormState } from './recording';

// The lines are those of `linesYear`, and there are none while a planning loads or could not be read.
const props = defineProps<{ open: boolean; year: number; lines: BudgetLine[]; linesYear: number | undefined }>();
const emit = defineEmits<{ close: []; recorded: []; changed: []; state: [FormState] }>();

// What the form is about. It stays that while the form is kept, also when another year is shown.
const ofYear = ref(props.year);
// Unknown is not the same as none: without them every activity would be a new one.
const known = shallowRef<BudgetLine[] | null>(null);

function begin(): void {
  ofYear.value = props.year;
  known.value = props.linesYear === props.year ? props.lines : null;
}

watch(
  () => props.lines,
  (lines) => {
    if (props.linesYear === ofYear.value) known.value = lines;
  },
);

/** Closes, so that the planning is read again and says what was recorded. */
function abandon(): void {
  emit('close');
  emit('changed');
}

/** A form that starts again needs a planning, so it is read when there is none. */
function startAgain(discard: () => void): void {
  discard();
  if (!known.value) emit('changed');
}
</script>

<template>
  <FormSheet
    :open="open"
    :title="`Regel toevoegen in ${ofYear}`"
    anchor="nieuwe-regel-titel"
    @begin="begin"
    @close="emit('close')"
    @changed="emit('changed')"
    @state="emit('state', $event)"
  >
    <template #default="{ draft, keep, discard }">
      <nldd-inline-dialog v-if="!known" variant="loading" text="De planning wordt opgehaald"></nldd-inline-dialog>
      <NewLineForm
        v-else
        :key="draft"
        :year="ofYear"
        :lines="known"
        @state="keep"
        @recorded="emit('recorded')"
        @discard="startAgain(discard)"
        @abandon="abandon"
      />
    </template>
  </FormSheet>
</template>
