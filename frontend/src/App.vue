<script setup lang="ts">
import { onMounted, ref, shallowRef } from 'vue';

import { ApiError, type Person, request } from './api';
import ForecastScreen from './ForecastScreen.vue';
import OverviewScreen from './OverviewScreen.vue';
import PeopleScreen from './PeopleScreen.vue';
import PlanningScreen from './PlanningScreen.vue';
import SignInScreen from './SignInScreen.vue';
import { partInAddress } from './year';

// Another part is another page, so it is read once.
const SCREENS = { overzicht: OverviewScreen, planning: PlanningScreen, prognose: ForecastScreen, personen: PeopleScreen };
const screen = SCREENS[partInAddress()];

const person = shallowRef<Person | null>(null);
// Unknown until the first answer, so no screen flashes by.
const asked = ref(false);
const failure = ref('');
// What "Probeer opnieuw" does: the request that failed.
const retry = shallowRef<() => Promise<void>>(who);

async function who(): Promise<void> {
  failure.value = '';
  try {
    person.value = await request<Person>('/ik');
  } catch (error) {
    person.value = null;
    if (!(error instanceof ApiError)) throw error;
    if (error.status !== 401) {
      failure.value = error.message;
      retry.value = who;
    }
  }
  asked.value = true;
}

async function signOut(): Promise<void> {
  failure.value = '';
  try {
    await request('/sessie', { method: 'DELETE' });
  } catch (error) {
    if (!(error instanceof ApiError)) throw error;
    failure.value = error.message;
    retry.value = signOut;
    return;
  }
  person.value = null;
}

onMounted(who);
</script>

<template>
  <nldd-shell>
    <nldd-page>
      <nldd-skip-link slot="header">
        <nldd-top-navigation-bar website-title="Grip">
          <nldd-menu-bar v-if="person" slot="utility">
            <nldd-menu-bar-item :text="person.naam ?? 'Account'" icon="account" expandable content-priority="text">
              <nldd-menu>
                <nldd-menu-item text="Log uit" icon="logout" @click="signOut"></nldd-menu-item>
              </nldd-menu>
            </nldd-menu-bar-item>
          </nldd-menu-bar>
        </nldd-top-navigation-bar>
      </nldd-skip-link>

      <nldd-simple-section v-if="failure">
        <nldd-banner variant="critical" :text="failure">
          <nldd-button slot="actions" text="Probeer opnieuw" @click="retry()"></nldd-button>
        </nldd-banner>
      </nldd-simple-section>
      <component :is="screen" v-if="person" :key="person.id" :person="person" @signed-out="person = null" />
      <SignInScreen v-else-if="asked && !failure" @signed-in="who" />
    </nldd-page>
  </nldd-shell>
</template>
