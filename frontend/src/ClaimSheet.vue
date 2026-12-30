<script setup lang="ts">
import { onUnmounted, ref, shallowRef, watch } from 'vue';

import type { Claim, Person } from './api';
import ClaimForm from './ClaimForm.vue';
import type { FormState } from './recording';

const props = defineProps<{ open: boolean; year: number; people: Person[]; claims: Claim[]; claimsYear: number }>();
const emit = defineEmits<{
  close: [];
  recorded: [reasonDropped: boolean];
  changed: [];
  state: [FormState];
  'signed-out': [];
}>();

// Another number is an empty form.
const draft = ref(0);
const state = shallowRef<FormState>({ kind: 'clean' });
const title = ref(props.year);
// The claims of the year of the form. While another year loads, the overview still has the previous one.
const ofYear = shallowRef<Claim[]>([]);

function start(): void {
  draft.value += 1;
  title.value = props.year;
  ofYear.value = props.claimsYear === props.year ? props.claims : [];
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
watch(
  [() => props.claims, () => props.claimsYear, title],
  () => {
    if (props.claimsYear === title.value) ofYear.value = props.claims;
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
    <nldd-sheet placement="right" width="560px" :open="open || undefined" @close="close">
      <nldd-page sticky-header>
        <nldd-top-title-bar
          slot="header"
          :text="`Opdracht of uitgave op budget ${title}`"
          dismiss-text="Sluit"
          collapse-anchor="claim-titel"
        ></nldd-top-title-bar>
        <nldd-simple-section>
          <nldd-title
            id="claim-titel"
            slot="header"
            :heading-level="1"
            size="display-3"
            :text="`Opdracht of uitgave op budget ${title}`"
          ></nldd-title>
          <ClaimForm
            v-if="draft"
            :key="draft"
            :year="title"
            :people="people"
            :claims="ofYear"
            @state="keep"
            @recorded="emit('recorded', $event)"
            @discard="start"
            @signed-out="emit('signed-out')"
          />
        </nldd-simple-section>
      </nldd-page>
    </nldd-sheet>
  </Teleport>
</template>
