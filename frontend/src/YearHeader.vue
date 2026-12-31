<script setup lang="ts">
import PartTabs from './PartTabs.vue';
import { type Part } from './year';
import YearMenu from './YearMenu.vue';

// A screen can put its answer in the heading in the place of its name.
defineProps<{ part: Part; title: string; year: number; heading?: string }>();
const emit = defineEmits<{ show: [year: number] }>();
</script>

<template>
  <PartTabs :part="part" :year="year" />
  <slot></slot>
  <nldd-title :heading-level="1" :text="heading ?? `${title} ${year}`"></nldd-title>
  <nldd-spacer size="16"></nldd-spacer>
  <YearMenu :year="year" @show="emit('show', $event)" />
  <nldd-spacer size="24"></nldd-spacer>
</template>
