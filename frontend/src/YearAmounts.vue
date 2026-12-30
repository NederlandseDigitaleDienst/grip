<script setup lang="ts">
import { AMOUNT_HELP, type Errors, marked, value } from './fields';
import { canAddYear, emptyYear, type YearAmount } from './yearAmounts';

/** A field for the amount of each year. A grant also says per year whether the amount is indicative. */
defineProps<{ first: number; errors: Errors; locked: boolean; indicative?: boolean }>();
const rows = defineModel<YearAmount[]>({ required: true });

function change(index: number, part: Partial<YearAmount>): void {
  rows.value = rows.value.map((row, at) => (at === index ? { ...row, ...part } : row));
}

const checked = (event: Event) => (event as CustomEvent<{ checked: boolean }>).detail.checked;
</script>

<template>
  <template v-for="(row, index) in rows" :key="index">
    <nldd-form-field :label="`Bedrag in ${first + index}`" :supporting-label="AMOUNT_HELP">
      <nldd-text-field
        v-bind="marked(errors, `amount-${first + index}`)"
        :value="row.amount"
        keyboard="decimal"
        :readonly="locked || undefined"
        @input="change(index, { amount: value($event) })"
      ></nldd-text-field>
      <nldd-validation-list>
        <nldd-validation-item :id="`fout-amount-${first + index}`">{{ errors[`amount-${first + index}`] }}</nldd-validation-item>
      </nldd-validation-list>
    </nldd-form-field>
    <nldd-checkbox-field
      v-if="indicative"
      :label="`Het bedrag in ${first + index} is indicatief en telt nog niet mee`"
      :checked="row.indicative || undefined"
      :disabled="locked || undefined"
      @change="change(index, { indicative: checked($event) })"
    ></nldd-checkbox-field>
  </template>
  <template v-if="!locked">
    <nldd-button
      v-if="canAddYear(first, rows)"
      type="button"
      appearance="secondary"
      start-icon="plus"
      :text="`Voeg ${first + rows.length} toe`"
      @click="rows = [...rows, emptyYear()]"
    ></nldd-button>
    <nldd-button
      v-if="rows.length > 1"
      type="button"
      appearance="neutral-tinted"
      size="sm"
      :text="`Verwijder ${first + rows.length - 1}`"
      @click="rows = rows.slice(0, -1)"
    ></nldd-button>
  </template>
</template>
