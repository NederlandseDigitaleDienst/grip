<script setup lang="ts">
import type { NLDDRichTextEditor } from '@nldd/design-system';
import { computed, onMounted, onUnmounted, ref, useTemplateRef } from 'vue';

import { type Ending, openSharedText } from './sharedText';
import type { Change } from './typedText';

const FORMATS = [
  { command: 'bold', name: 'Vet', icon: 'bold' },
  { command: 'italic', name: 'Cursief', icon: 'italic' },
  { command: 'bulletList', name: 'Opsomming', icon: 'bullet-list' },
];

const props = defineProps<{
  draft: string;
  /** Who types here. What is kept in the browser belongs to this person. */
  person: string;
}>();
const emit = defineEmits<{
  /** With `unsent` words can be missing. They are on the screen as long as this stays there. */
  fixed: [unsent: boolean];
  gone: [unsent: boolean];
  'signed-out': [];
}>();

const editor = useTemplateRef<NLDDRichTextEditor>('editor');

// Another draft or person is another text: give this a key.
const shared = openSharedText({
  draft: props.draft,
  person: props.person,
  changed: show,
  ended(why) {
    if (why === 'fixed') emit('fixed', unsent.value);
    else if (why === 'gone') emit('gone', unsent.value);
    else if (why === 'signed-out') emit('signed-out');
  },
});
const { connection, ending, others, kept, full, writable, unsent } = shared;

function show(changes: Change[] = []): void {
  if (!editor.value) return;
  editor.value.applyChanges(changes);
  // The editor is not drawn yet, or holds something that does not fit in the text.
  if (editor.value.value !== shared.content()) editor.value.value = shared.content();
}

/** Also hears the controls of the toolbar, which have a value of their own. */
function type(event: Event): void {
  if (!editor.value || event.target !== editor.value) return;
  shared.type(editor.value.value);
  show();
}

// A message that is there for a moment only distracts.
const slow = ref(false);
const slowly = setTimeout(() => {
  slow.value = true;
}, 1_000);

const COPY = 'Kopieer wat je nog nodig hebt.';

function ended(why: Ending): string {
  if (why === 'forbidden') return 'Je mag deze toelichting niet meer lezen of aanpassen.';
  if (why === 'broken') return 'Grip kan niet bewaren wat je typt. Kopieer je tekst en laad de pagina opnieuw.';
  if (!unsent.value) return '';
  if (why === 'gone') return `Dit concept is weggegooid. ${COPY}`;
  if (why === 'signed-out') return '';
  return `Deze toelichting ligt vast. Wat je het laatst typte, is misschien niet meegekomen. ${COPY}`;
}

function aboutConnection(): string {
  if (connection.value === 'too-long') return 'Deze toelichting is te lang om te bewaren. Maak de tekst korter.';
  if (connection.value === 'opening' && slow.value && !writable.value) return 'De toelichting wordt opgehaald.';
  if (connection.value !== 'lost') return '';
  if (!writable.value) return 'De toelichting is nu niet op te halen. Grip blijft het proberen.';
  if (kept.value) return 'Geen verbinding. Wat je typt, blijft bewaard en komt later mee.';
  return 'Geen verbinding. Laat deze pagina open, dan komt wat je typt later mee.';
}

const notice = computed(() => {
  if (ending.value !== undefined) return ended(ending.value);
  const said = [aboutConnection()];
  if (full.value) said.push('Er passen niet meer dan 50.000 tekens in een toelichting.');
  return said.filter(Boolean).join(' ');
});

onMounted(() => {
  show();
});
onUnmounted(() => {
  clearTimeout(slowly);
  shared.close();
});

/** Wait for this before the request is sent. It is true once everything that was typed here is stored, or is fixed. */
defineExpose({ settled: shared.settled });
</script>

<template>
  <nldd-container>
    <nldd-form-field label="Toelichting">
      <nldd-rich-text-editor
        ref="editor"
        name="toelichting"
        no-text-highlight
        :readonly="!writable"
        @input="type"
        @change="type"
      >
        <nldd-toolbar slot="toolbar" accessible-label="Opmaak">
          <nldd-toolbar-item v-for="format in FORMATS" :key="format.command" slot="start">
            <nldd-toggle-button
              variant="icon"
              :icon="format.icon"
              :accessible-label="format.name"
              :rich-text-editor-command="format.command"
            ></nldd-toggle-button>
            <nldd-menu-item
              slot="overflow"
              type="checkbox"
              :icon="format.icon"
              :text="format.name"
              :rich-text-editor-command="format.command"
            ></nldd-menu-item>
          </nldd-toolbar-item>
        </nldd-toolbar>
      </nldd-rich-text-editor>
    </nldd-form-field>
    <template v-if="notice">
      <nldd-spacer size="12"></nldd-spacer>
      <nldd-banner :variant="connection === 'opening' ? 'neutral' : 'warning'" :text="notice"></nldd-banner>
    </template>
    <nldd-visually-hidden role="status">{{ notice }}</nldd-visually-hidden>
    <template v-if="others.length">
      <nldd-spacer size="12"></nldd-spacer>
      <nldd-avatar-group size="32" :max="5" accessible-label="Kijken ook mee">
        <nldd-avatar
          v-for="reader in others"
          :key="reader.persoon"
          :name="reader.naam ?? 'Zonder naam'"
          tooltip-timing="instant"
        ></nldd-avatar>
      </nldd-avatar-group>
    </template>
  </nldd-container>
</template>
