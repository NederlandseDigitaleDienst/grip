<script setup lang="ts">
import { type Part, yearAddress } from './year';
import YearMenu from './YearMenu.vue';

// A screen can put its answer in the heading in the place of its name.
defineProps<{ part: Part; title: string; year: number; heading?: string }>();
const emit = defineEmits<{ show: [year: number] }>();

const PARTS: [Part, string][] = [
  ['overzicht', 'Overzicht'],
  ['planning', 'Planning'],
  ['prognose', 'Prognose'],
];
</script>

<template>
  <nldd-tab-bar navigation accessible-label="Onderdelen">
    <nldd-tab-bar-item
      v-for="[id, text] in PARTS"
      :key="id"
      :href="yearAddress(id, year)"
      :text="text"
      :current="id === part || undefined"
    ></nldd-tab-bar-item>
  </nldd-tab-bar>
  <nldd-spacer size="24"></nldd-spacer>
  <nldd-title :heading-level="1" :text="heading ?? `${title} ${year}`"></nldd-title>
  <nldd-spacer size="16"></nldd-spacer>
  <YearMenu :year="year" @show="emit('show', $event)" />
  <nldd-spacer size="24"></nldd-spacer>
</template>
