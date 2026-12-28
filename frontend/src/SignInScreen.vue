<script setup lang="ts">
import { onMounted, ref, shallowRef } from 'vue';

import { ApiError, type Person, request } from './api';

const emit = defineEmits<{ 'signed-in': [] }>();

const ROLES = {
  beheerder: 'Beheerder',
  team: 'Teamlid',
  team_totalen: 'Teamlid, ziet alleen totalen',
  meelezer: 'Meelezer',
};

const people = shallowRef<Person[]>([]);
const failure = ref('');

async function attempt(action: () => Promise<void>): Promise<void> {
  failure.value = '';
  try {
    await action();
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    // An instance that is not an example has no list of people.
    failure.value = error.status === 404 ? 'Inloggen kan hier nog niet.' : error.message;
  }
}

function signIn(persoon: string): Promise<void> {
  return attempt(async () => {
    await request('/sessie', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ persoon }),
    });
    emit('signed-in');
  });
}

onMounted(() => {
  document.title = 'Inloggen - Grip';
  return attempt(async () => {
    people.value = await request<Person[]>('/personen/voorbeeld');
  });
});
</script>

<template>
  <nldd-simple-section>
    <nldd-title
      slot="header"
      :heading-level="1"
      text="Inloggen"
      :supporting-text="people.length ? 'Een voorbeeldomgeving met verzonnen personen.' : undefined"
    ></nldd-title>
    <nldd-banner v-if="failure" variant="critical" :text="failure"></nldd-banner>
    <nldd-list v-if="people.length" appearance="box-tinted" accessible-label="Log in als">
      <nldd-list-item v-for="person in people" :key="person.id" button @click="signIn(person.id)">
        <nldd-text-cell :supporting-text="person.rol ? ROLES[person.rol] : undefined">
          <p>{{ person.naam ?? 'Zonder naam' }}</p>
        </nldd-text-cell>
        <nldd-spacer-cell size="12"></nldd-spacer-cell>
        <nldd-icon-cell icon="chevron-right" size="20" color="secondary"></nldd-icon-cell>
      </nldd-list-item>
    </nldd-list>
  </nldd-simple-section>
</template>
