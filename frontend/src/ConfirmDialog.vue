<script setup lang="ts">
/** The question before something that cannot be undone. */
defineProps<{ open: boolean; text: string; supportingText: string; keep: string; confirm: string }>();
const emit = defineEmits<{ close: []; confirmed: [] }>();

function confirmed(): void {
  emit('close');
  emit('confirmed');
}
</script>

<template>
  <Teleport to="body">
    <nldd-modal-dialog
      variant="alert"
      :text="text"
      :supporting-text="supportingText"
      :open="open || undefined"
      @close="emit('close')"
    >
      <nldd-button slot="actions" appearance="primary" :text="keep" @click="emit('close')"></nldd-button>
      <nldd-button slot="actions" appearance="destructive" :text="confirm" @click="confirmed"></nldd-button>
    </nldd-modal-dialog>
  </Teleport>
</template>
