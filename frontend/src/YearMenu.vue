<script setup lang="ts">
import { computed } from 'vue';

import { FIRST, LAST } from './years';

const props = defineProps<{ year: number }>();
const emit = defineEmits<{ show: [year: number] }>();

// The years around the one shown, and this year, so there is always a way back.
const choices = computed(() => {
  const near = [-2, -1, 0, 1, 2].map((step) => props.year + step);
  return [...new Set([...near, new Date().getFullYear()])]
    .filter((year) => year >= FIRST && year <= LAST)
    .sort((one, other) => one - other);
});

function choose(year: number): void {
  if (year !== props.year) emit('show', year);
}
</script>

<template>
  <nldd-button appearance="neutral-tinted" size="sm" expandable text="Ander jaar">
    <nldd-menu slot="popup">
      <nldd-menu-item
        v-for="choice in choices"
        :key="choice"
        type="radio"
        :text="String(choice)"
        :selected="choice === year || undefined"
        @select="choose(choice)"
      ></nldd-menu-item>
    </nldd-menu>
  </nldd-button>
</template>
