<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, useTemplateRef, watch } from 'vue';

import { ApiError, request } from './api';
import { SIGNED_OUT } from './fields';
import { euros } from './format';
import NewDraftSheet from './NewDraftSheet.vue';
import type { FormState } from './recording';
import {
  awaits,
  type Draft,
  type ExpenseRequest,
  localDay,
  requestAddress,
  requestName,
  said,
  type Shown,
  standing,
  useRead,
} from './requests';

const props = defineProps<{
  year: number;
  notice: string;
  /** Whether a form is kept on another view of this tab, which signing out would drop. */
  keeping: boolean;
}>();
const emit = defineEmits<{ open: [shown: Shown]; 'signed-out': [] }>();

const asking = ref(false);
const form = shallowRef<FormState>({ kind: 'clean' });

/** The drafts are only for who may ask. */
async function findDrafts(): Promise<Draft[] | null> {
  try {
    return await request<Draft[]>('/concepten');
  } catch (error) {
    if (error instanceof ApiError && error.status === 403) return null;
    throw error;
  }
}

const { data, failure, withoutRole, updated, load } = useRead(
  async () => ({ requests: await request<ExpenseRequest[]>('/aanvragen'), drafts: await findDrafts() }),
  () => {
    // Signing out here would throw away what was sent.
    if (props.keeping || form.value.kind !== 'clean') failure.value = SIGNED_OUT;
    else emit('signed-out');
  },
  () => asking.value,
);

document.title = 'Aanvragen - Grip';

const requests = computed(() => data.value?.requests ?? []);
const drafts = computed(() => data.value?.drafts ?? []);
const mayAsk = computed(() => Boolean(data.value?.drafts));
const empty = computed(() => data.value !== null && !requests.value.length && !drafts.value.length);

const groups = computed(() => {
  const forYou = requests.value.filter((one) => one.wacht_op_jou);
  const running = requests.value.filter((one) => !one.wacht_op_jou && awaits(one));
  const done = requests.value.filter((one) => !one.wacht_op_jou && !awaits(one));
  return { forYou, running, done };
});

function details(one: ExpenseRequest): string {
  const parts = [
    said(one.aanvrager_naam) ? `Gevraagd door ${said(one.aanvrager_naam) ?? ''}` : '',
    one.ten_gunste_van && said(one.ten_gunste_van_naam) ? `voor ${said(one.ten_gunste_van_naam) ?? ''}` : '',
    `budget ${String(one.begrotingsjaar)}`,
  ].filter(Boolean);
  const line = parts.join(', ');
  return line.charAt(0).toUpperCase() + line.slice(1);
}

const link = (one: ExpenseRequest) => requestAddress(props.year, { kind: 'aanvraag', id: one.claim });
const action = (one: ExpenseRequest) => (one.stand === 'wacht_op_toewijzing' ? 'Wijs toe' : 'Beslis');

function start(): void {
  asking.value = true;
}

function made(id: string): void {
  asking.value = false;
  emit('open', { kind: 'concept', id });
}

const heading = useTemplateRef<HTMLElement>('heading');
watch(data, async (now, before) => {
  if (!now || before || !props.notice) return;
  await nextTick();
  heading.value?.focus();
});

const NO_ROLE = 'Je hebt nog geen rol. Vraag de beheerder om een rol.';
const announcement = computed(() => {
  if (withoutRole.value) return NO_ROLE;
  if (form.value.kind === 'unfinished' && !asking.value) return form.value.notice;
  if (!data.value) return '';
  const fetched = `De aanvragen zijn ${updated.value ? 'bijgewerkt' : 'opgehaald'}`;
  return props.notice ? `${props.notice}. ${fetched}` : fetched;
});
</script>

<template>
  <nldd-title ref="heading" tabindex="-1" :heading-level="1" text="Aanvragen"></nldd-title>
  <nldd-spacer size="24"></nldd-spacer>

  <template v-if="form.kind === 'unfinished' && !asking">
    <nldd-banner variant="warning" :text="form.notice">
      <nldd-button slot="actions" text="Ga verder met de aanvraag" @click="start"></nldd-button>
    </nldd-banner>
    <nldd-spacer size="24"></nldd-spacer>
  </template>

  <nldd-inline-dialog v-if="withoutRole" :text="NO_ROLE"></nldd-inline-dialog>
  <nldd-banner v-else-if="failure" variant="critical" :text="failure">
    <nldd-button slot="actions" text="Probeer opnieuw" @click="load"></nldd-button>
  </nldd-banner>
  <nldd-inline-dialog v-else-if="!data" variant="loading" text="De aanvragen worden opgehaald"></nldd-inline-dialog>
  <nldd-inline-dialog v-else-if="empty" text="Er zijn nog geen aanvragen">
    <nldd-button
      v-if="mayAsk"
      slot="actions"
      appearance="primary"
      start-icon="plus"
      text="Uitgave aanvragen"
      @click="start"
    ></nldd-button>
  </nldd-inline-dialog>
  <template v-else>
    <template v-if="mayAsk">
      <nldd-button appearance="primary" start-icon="plus" text="Uitgave aanvragen" @click="start"></nldd-button>
      <nldd-spacer size="32"></nldd-spacer>
    </template>

    <template v-if="groups.forYou.length">
      <nldd-title :heading-level="2" size="display-4" text="Dit wacht op jou"></nldd-title>
      <nldd-spacer size="12"></nldd-spacer>
      <nldd-list accessible-label="Dit wacht op jou">
        <nldd-list-item v-for="one in groups.forYou" :key="one.claim">
          <nldd-text-cell min-width="120px">
            <p>{{ requestName(one) }}</p>
            <p slot="supporting-text">
              <template v-if="one.bedrag !== undefined">{{ euros(one.bedrag) }}<br /></template>
              {{ details(one) }}
            </p>
          </nldd-text-cell>
          <nldd-spacer-cell size="12"></nldd-spacer-cell>
          <nldd-cell width="fit-content">
            <nldd-button
              size="sm"
              :text="action(one)"
              :accessible-label="`${action(one)}: ${requestName(one)}`"
              :href="link(one)"
            ></nldd-button>
          </nldd-cell>
        </nldd-list-item>
      </nldd-list>
      <nldd-spacer size="32"></nldd-spacer>
    </template>

    <template v-if="drafts.length">
      <nldd-title :heading-level="2" size="display-4" text="Concepten"></nldd-title>
      <nldd-spacer size="12"></nldd-spacer>
      <nldd-list accessible-label="Concepten">
        <nldd-list-item
          v-for="draft in drafts"
          :key="draft.id"
          :href="requestAddress(year, { kind: 'concept', id: draft.id })"
        >
          <nldd-text-cell min-width="120px">
            <p>{{ draft.omschrijving }}</p>
            <p slot="supporting-text">
              Begonnen<template v-if="draft.aangemaakt_door_naam"> door {{ draft.aangemaakt_door_naam }}</template>
              op
              {{ localDay(draft.aangemaakt_op) }}
            </p>
          </nldd-text-cell>
          <nldd-spacer-cell size="12"></nldd-spacer-cell>
          <nldd-icon-cell icon="chevron-right" size="20" color="secondary"></nldd-icon-cell>
        </nldd-list-item>
      </nldd-list>
      <nldd-spacer size="32"></nldd-spacer>
    </template>

    <template
      v-for="group in [
        { title: 'Loopt', rows: groups.running },
        { title: 'Afgehandeld', rows: groups.done },
      ]"
      :key="group.title"
    >
      <template v-if="group.rows.length">
        <nldd-title :heading-level="2" size="display-4" :text="group.title"></nldd-title>
        <nldd-spacer size="12"></nldd-spacer>
        <nldd-list :accessible-label="group.title">
          <nldd-list-item v-for="one in group.rows" :key="one.claim" :href="link(one)">
            <nldd-text-cell min-width="120px">
              <p>{{ requestName(one) }}</p>
              <p slot="supporting-text">
                {{ standing(one) }}
                <template v-if="one.besluit?.reden_tekst"><br />Reden: {{ one.besluit.reden_tekst }}</template>
                <br />{{ details(one) }}
              </p>
            </nldd-text-cell>
            <template v-if="one.bedrag !== undefined">
              <nldd-spacer-cell size="12"></nldd-spacer-cell>
              <nldd-text-cell width="fit-content" horizontal-alignment="right" :text="euros(one.bedrag)"></nldd-text-cell>
            </template>
            <nldd-spacer-cell size="12"></nldd-spacer-cell>
            <nldd-icon-cell icon="chevron-right" size="20" color="secondary"></nldd-icon-cell>
          </nldd-list-item>
        </nldd-list>
        <nldd-spacer size="32"></nldd-spacer>
      </template>
    </template>
  </template>

  <NewDraftSheet
    v-if="mayAsk"
    :open="asking"
    @state="form = $event"
    @close="asking = false"
    @made="made"
    @changed="load"
  />

  <nldd-visually-hidden role="status">{{ announcement }}</nldd-visually-hidden>
</template>
