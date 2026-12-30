<script setup lang="ts">
import { ref, shallowRef, watch } from 'vue';

import type { BudgetLine } from './api';
import FormSheet from './FormSheet.vue';
import LineForm from './LineForm.vue';
import type { FormState } from './recording';

// The lines are those of `linesYear`, and there are none while a planning loads or could not be read.
const props = defineProps<{ open: boolean; year: number; lines: BudgetLine[]; linesYear: number | undefined }>();
const emit = defineEmits<{ close: []; recorded: []; changed: []; state: [FormState] }>();

// What the form is about. It stays that while the form is kept, also when another year is shown.
const ofYear = ref(props.year);
const toChoose = shallowRef<BudgetLine[]>([]);

function begin(): void {
  ofYear.value = props.year;
  toChoose.value = props.linesYear === props.year ? props.lines : [];
}

watch(
  () => props.lines,
  (lines) => {
    if (props.linesYear === ofYear.value) toChoose.value = lines;
  },
);

/** A form that starts again needs a planning to choose from, so it is read when there is none. */
function startAgain(discard: () => void): void {
  discard();
  if (!toChoose.value.length) emit('changed');
}
</script>

<template>
  <FormSheet
    :open="open"
    :title="`Regel wijzigen in ${ofYear}`"
    anchor="regel-titel"
    @begin="begin"
    @close="emit('close')"
    @changed="emit('changed')"
    @state="emit('state', $event)"
  >
    <template #default="{ draft, keep, discard }">
      <LineForm
        :key="draft"
        :year="ofYear"
        :lines="toChoose"
        @state="keep"
        @recorded="emit('recorded')"
        @discard="startAgain(discard)"
      />
    </template>
  </FormSheet>
</template>
