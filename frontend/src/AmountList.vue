<script setup lang="ts">
export interface Figure {
  label: string;
  amount: string;
  behind?: string | undefined;
}

defineProps<{ figures: Figure[] }>();
</script>

<template>
  <nldd-list appearance="box-tinted" accessible-label="Totalen">
    <nldd-list-item v-for="figure in figures" :key="figure.label" :href="figure.behind">
      <nldd-text-cell min-width="min-content" :text="figure.label"></nldd-text-cell>
      <nldd-spacer-cell size="12"></nldd-spacer-cell>
      <nldd-text-cell
        width="fit-content"
        min-width="max-content"
        horizontal-alignment="right"
        :text="figure.amount"
      ></nldd-text-cell>
      <nldd-spacer-cell size="12"></nldd-spacer-cell>
      <nldd-icon-cell :icon="figure.behind ? 'chevron-down' : undefined" size="20" color="secondary"></nldd-icon-cell>
    </nldd-list-item>
  </nldd-list>
</template>
