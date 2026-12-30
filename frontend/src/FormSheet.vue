<script setup lang="ts">
import { onUnmounted, ref, shallowRef, watch } from 'vue';

import type { FormState } from './recording';

/** A panel with a form that records. A form that was sent and did not end well stays when the panel closes. */
const props = defineProps<{ open: boolean; title: string; anchor: string }>();
const emit = defineEmits<{ begin: []; close: []; changed: []; state: [FormState] }>();

// Another number is an empty form.
const draft = ref(0);
const state = shallowRef<FormState>({ kind: 'clean' });

function start(): void {
  draft.value += 1;
  emit('begin');
  keep({ kind: 'clean' });
}

function keep(next: FormState): void {
  state.value = next;
  emit('state', next);
  // What a save records after the panel was closed has to show.
  if (next.kind === 'unfinished' && !props.open) emit('changed');
}

watch(
  () => props.open,
  (open) => {
    if (open && state.value.kind === 'clean') start();
  },
  { immediate: true },
);

// The keys that make sending again safe are gone when the page is left.
function warn(event: BeforeUnloadEvent): void {
  event.preventDefault();
}
watch(
  () => state.value.kind !== 'clean',
  (atRisk) => {
    if (atRisk) window.addEventListener('beforeunload', warn);
    else window.removeEventListener('beforeunload', warn);
  },
);
onUnmounted(() => {
  window.removeEventListener('beforeunload', warn);
});

function close(): void {
  emit('close');
  // What was recorded before closing has to show.
  if (state.value.kind !== 'clean') emit('changed');
}
</script>

<template>
  <Teleport to="body">
    <nldd-sheet placement="right" width="560px" :accessible-label="title" :open="open || undefined" @close="close">
      <nldd-page sticky-header>
        <nldd-top-title-bar slot="header" :text="title" dismiss-text="Sluit" :collapse-anchor="anchor"></nldd-top-title-bar>
        <nldd-simple-section>
          <nldd-title :id="anchor" slot="header" :heading-level="1" size="display-3" :text="title"></nldd-title>
          <slot v-if="draft" :draft="draft" :keep="keep" :discard="start"></slot>
        </nldd-simple-section>
      </nldd-page>
    </nldd-sheet>
  </Teleport>
</template>
