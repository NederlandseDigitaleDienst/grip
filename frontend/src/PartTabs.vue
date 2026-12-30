<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue';

import { ApiError, request } from './api';
import { inTurn } from './turn';
import { type Part, tabAddress } from './year';

const props = defineProps<{ part: Part; year: number }>();

// Who gets the people may manage them. The API decides who that is.
const managesPeople = ref(false);

onMounted(async () => {
  // The screen is mounted after its tabs. What it asks goes first.
  await nextTick();
  await inTurn(async () => {
    try {
      await request('/personen');
      managesPeople.value = true;
    } catch (error) {
      // Without an answer there is no tab, and the screen itself says what is wrong.
      if (!(error instanceof ApiError)) throw error;
    }
  });
});

const parts = computed(() => {
  const all: [Part, string][] = [
    ['overzicht', 'Overzicht'],
    ['planning', 'Planning'],
    ['prognose', 'Prognose'],
  ];
  if (managesPeople.value) all.push(['personen', 'Personen']);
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
