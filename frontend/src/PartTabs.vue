<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue';

import { ApiError, request } from './api';
import { inTurn } from './turn';
import { type Part, tabAddress } from './year';

const props = defineProps<{ part: Part; year: number }>();

// Who gets the requests or the history may read them, and who gets the people or the mandates may manage them. The API
// decides who that is.
const readsRequests = ref(props.part === 'aanvragen');
const managesPeople = ref(false);
const managesMandates = ref(false);
const readsHistory = ref(props.part === 'geschiedenis');

async function gets(path: string): Promise<boolean> {
  try {
    await request(path);
    return true;
  } catch (error) {
    // Without an answer there is no tab, and the screen itself says what is wrong.
    if (!(error instanceof ApiError)) throw error;
    return false;
  }
}

onMounted(async () => {
  // The screen is mounted after its tabs. What it asks goes first.
  await nextTick();
  await inTurn(async () => {
    if (!readsRequests.value) readsRequests.value = await gets('/aanvragen');
    managesPeople.value = await gets('/personen');
    managesMandates.value = await gets('/mandaten');
    if (!readsHistory.value) readsHistory.value = await gets(`/begrotingen/${String(props.year)}/geschiedenis`);
  });
});

const parts = computed(() => {
  const all: [Part, string][] = [['overzicht', 'Overzicht']];
  if (readsRequests.value) all.push(['aanvragen', 'Aanvragen']);
  all.push(['planning', 'Planning'], ['prognose', 'Prognose']);
  if (readsHistory.value) all.push(['geschiedenis', 'Geschiedenis']);
  if (managesPeople.value) all.push(['personen', 'Personen']);
  if (managesMandates.value) all.push(['mandaten', 'Mandaten']);
  return all;
});
</script>

<template>
  <nldd-tab-bar navigation accessible-label="Onderdelen">
    <nldd-tab-bar-item
      v-for="[id, text] in parts"
      :key="id"
      :href="tabAddress(id, props.year)"
      :text="text"
      :current="id === part || undefined"
    ></nldd-tab-bar-item>
  </nldd-tab-bar>
  <nldd-spacer size="24"></nldd-spacer>
</template>
