<script setup lang="ts">
import { computed } from 'vue';

/** What went wrong with saving, and the button that saves. `look` says where to see what was recorded. */
const props = defineProps<{
  failure: string;
  busy: boolean;
  unsure: boolean;
  stopped: boolean;
  signedOut: boolean;
  save: string;
  look: string;
}>();
const emit = defineEmits<{ discard: [] }>();

const afterFailure = computed(() => {
  if (props.stopped) return props.look;
  if (props.signedOut) return 'Log in in een ander tabblad en probeer het hier opnieuw.';
  return props.unsure ? 'Probeer je het hier opnieuw, dan komt er niets dubbel in.' : undefined;
});
</script>

<template>
  <nldd-banner v-if="failure" variant="critical" :text="failure" :supporting-text="afterFailure">
    <nldd-button slot="actions" type="button" text="Begin opnieuw" @click="emit('discard')"></nldd-button>
  </nldd-banner>
  <nldd-form-actions v-if="!stopped">
    <nldd-button-group>
      <nldd-button
        type="submit"
        appearance="primary"
        :text="unsure ? 'Probeer opnieuw' : save"
        :loading="busy || undefined"
        loading-text="Aan het vastleggen"
      ></nldd-button>
    </nldd-button-group>
  </nldd-form-actions>
</template>
