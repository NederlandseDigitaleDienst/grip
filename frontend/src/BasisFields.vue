<script setup lang="ts">
import { type Basis, basisName } from './basis';
import { AMOUNT_HELP, type Errors, marked, value } from './fields';

defineProps<{ basis: Basis; kinds: { value: string; label: string }[]; errors: Errors; locked: boolean }>();
const emit = defineEmits<{ fill: [field: keyof Basis, filled: string] }>();
</script>

<template>
  <nldd-form-field label="Wat er ligt">
    <nldd-radio-button-group
      v-bind="marked(errors, 'basisKind')"
      name="grondslag"
      :disabled="locked || undefined"
      @change="emit('fill', 'kind', value($event))"
    >
      <nldd-radio-button-field
        v-for="kind in kinds"
        :key="kind.value"
        :value="kind.value"
        :label="kind.label"
        :checked="basis.kind === kind.value || undefined"
      ></nldd-radio-button-field>
    </nldd-radio-button-group>
    <nldd-validation-list>
      <nldd-validation-item id="fout-basisKind">{{ errors.basisKind }}</nldd-validation-item>
    </nldd-validation-list>
  </nldd-form-field>
  <template v-if="basis.kind">
    <nldd-form-field :label="`Bedrag van de ${basisName(basis.kind)}`" :supporting-label="AMOUNT_HELP">
      <nldd-text-field
        v-bind="marked(errors, 'basisAmount')"
        :value="basis.amount"
        keyboard="decimal"
        :readonly="locked || undefined"
        @input="emit('fill', 'amount', value($event))"
      ></nldd-text-field>
      <nldd-validation-list>
        <nldd-validation-item id="fout-basisAmount">{{ errors.basisAmount }}</nldd-validation-item>
      </nldd-validation-list>
    </nldd-form-field>
    <nldd-form-field v-if="basis.kind === 'toezegging'" label="Dag van toezegging">
      <nldd-date-field
        v-bind="marked(errors, 'promised')"
        :value="basis.promised"
        :readonly="locked || undefined"
        @input="emit('fill', 'promised', value($event))"
      ></nldd-date-field>
      <nldd-validation-list>
        <nldd-validation-item id="fout-promised">{{ errors.promised }}</nldd-validation-item>
      </nldd-validation-list>
    </nldd-form-field>
    <nldd-form-field
      v-if="basis.kind !== 'uitgebrachte_offerte'"
      label="Dag van vastlegging"
      supporting-label="De dag waarop het op schrift kwam"
      :optional="basis.kind === 'toezegging' || undefined"
    >
      <nldd-date-field
        v-bind="marked(errors, 'recorded')"
        :value="basis.recorded"
        :readonly="locked || undefined"
        @input="emit('fill', 'recorded', value($event))"
      ></nldd-date-field>
      <nldd-validation-list>
        <nldd-validation-item id="fout-recorded">{{ errors.recorded }}</nldd-validation-item>
      </nldd-validation-list>
    </nldd-form-field>
    <nldd-form-field :label="`Bron van de ${basisName(basis.kind)}`" supporting-label="Zoals een brief of een offerte">
      <nldd-text-field
        v-bind="marked(errors, 'basisSource')"
        :value="basis.source"
        :maxlength="2000"
        :readonly="locked || undefined"
        @input="emit('fill', 'source', value($event))"
      ></nldd-text-field>
      <nldd-validation-list>
        <nldd-validation-item id="fout-basisSource">{{ errors.basisSource }}</nldd-validation-item>
      </nldd-validation-list>
    </nldd-form-field>
  </template>
</template>
