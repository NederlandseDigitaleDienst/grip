<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, shallowRef } from 'vue';

import type { Person } from './api';
import DraftView from './DraftView.vue';
import PartTabs from './PartTabs.vue';
import RequestList from './RequestList.vue';
import { requestAddress, type Shown, shownInAddress } from './requests';
import RequestView from './RequestView.vue';
import { yearInAddress } from './year';

defineProps<{ person: Person }>();
const emit = defineEmits<{ 'signed-out': [] }>();

const year = yearInAddress();
const shown = shallowRef<Shown>(shownInAddress());
// What was done on the way here, which the next view says and puts the focus at.
const notice = ref('');
const arrived = ref(false);

type View = NonNullable<Shown>;
const keyOf = (view: View) => `${view.kind} ${view.id}`;

// A view with a form that was sent and did not end well stays, hidden when another one is on the screen. Going
// back and forth does not drop what was filled in, nor the key that makes sending it again safe.
const kept = shallowRef<View[]>([]);
const onScreen = (view: View) => shown.value !== null && keyOf(view) === keyOf(shown.value);
const views = computed(() => {
  const now = shown.value;
  return now && !kept.value.some(onScreen) ? [...kept.value, now] : kept.value;
});

function hold(view: View, held: boolean): void {
  const others = kept.value.filter((other) => keyOf(other) !== keyOf(view));
  kept.value = held ? [...others, view] : others;
}

function signedOut(): void {
  if (!kept.value.length) emit('signed-out');
}

function open(next: Shown, done = '', replace = false): void {
  // A view that is replaced is over, and so is its form.
  if (replace && shown.value) hold(shown.value, false);
  history[replace ? 'replaceState' : 'pushState'](null, '', requestAddress(year, next));
  notice.value = done;
  arrived.value = true;
  shown.value = next;
}

function followAddress(): void {
  notice.value = '';
  arrived.value = false;
  shown.value = shownInAddress();
}
onMounted(() => {
  window.addEventListener('popstate', followAddress);
});
onUnmounted(() => {
  window.removeEventListener('popstate', followAddress);
});
</script>

<template>
  <nldd-simple-section>
    <PartTabs part="aanvragen" :year="year" />
    <template v-for="view in kept.filter((other) => !onScreen(other))" :key="keyOf(view)">
      <nldd-banner
        variant="warning"
        :text="
          view.kind === 'concept'
            ? 'Bij een concept is nog niet alles bewaard of ingediend'
            : 'Een besluit over een aanvraag is nog niet afgerond'
        "
      >
        <nldd-button slot="actions" text="Ga terug" @click="open(view)"></nldd-button>
      </nldd-banner>
      <nldd-spacer size="24"></nldd-spacer>
    </template>
    <nldd-container v-for="view in views" v-show="onScreen(view)" :key="keyOf(view)">
      <DraftView
        v-if="view.kind === 'concept'"
        :id="view.id"
        :year="year"
        :person="person"
        :arrived="arrived"
        :active="onScreen(view)"
        :keeping="kept.length > 0"
        @open="(next, done, replace) => onScreen(view) && open(next, done, replace)"
        @holds="hold(view, $event)"
        @signed-out="signedOut"
      />
      <RequestView
        v-else
        :id="view.id"
        :year="year"
        :person="person"
        :notice="onScreen(view) ? notice : ''"
        :arrived="arrived"
        :active="onScreen(view)"
        :keeping="kept.length > 0"
        @open="(next, done, replace) => onScreen(view) && open(next, done, replace)"
        @holds="hold(view, $event)"
        @signed-out="signedOut"
      />
    </nldd-container>
    <RequestList
      v-if="!shown"
      :year="year"
      :notice="notice"
      :keeping="kept.length > 0"
      @open="open"
      @signed-out="signedOut"
    />
  </nldd-simple-section>
</template>
