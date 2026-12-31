<script setup lang="ts">
import { onMounted, ref, shallowRef } from 'vue';

import { ApiError, type Person, request } from './api';
import ForecastScreen from './ForecastScreen.vue';
import HelpSheet from './help/HelpSheet.vue';
import HistoryScreen from './HistoryScreen.vue';
import { forgetLocalCopies } from './localCopies';
import MandateScreen from './MandateScreen.vue';
import OverviewScreen from './OverviewScreen.vue';
import PeopleScreen from './PeopleScreen.vue';
import PlanningScreen from './PlanningScreen.vue';
import RequestsScreen from './RequestsScreen.vue';
import SignInScreen from './SignInScreen.vue';
import { partInAddress } from './year';

// Another part is another page, so it is read once.
const SCREENS = {
  overzicht: OverviewScreen,
  aanvragen: RequestsScreen,
  planning: PlanningScreen,
  prognose: ForecastScreen,
  geschiedenis: HistoryScreen,
  personen: PeopleScreen,
  mandaten: MandateScreen,
};
const screen = SCREENS[partInAddress()];

const person = shallowRef<Person | null>(null);
// Unknown until the first answer, so no screen flashes by.
const asked = ref(false);
const failure = ref('');
const help = ref(false);
// The panel is only there once someone asked for it.
const helpAsked = ref(false);

function showHelp(): void {
  helpAsked.value = true;
  help.value = true;
}

// What "Probeer opnieuw" does: the request that failed.
const retry = shallowRef<() => Promise<void>>(who);

async function who(): Promise<void> {
  failure.value = '';
  try {
    person.value = await request<Person>('/ik');
    void forgetLocalCopies(person.value.id);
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
  await forgetLocalCopies();
}

onMounted(who);
</script>

<template>
  <nldd-shell>
    <nldd-page>
      <nldd-skip-link slot="header">
        <nldd-top-navigation-bar website-title="Grip">
          <nldd-menu-bar slot="utility">
            <nldd-menu-bar-item
              text="Hulp"
              icon="question-mark-circle"
              content-priority="text"
              haspopup="dialog"
              @click="showHelp"
            ></nldd-menu-bar-item>
            <nldd-menu-bar-item
              v-if="person"
              :text="person.naam ?? 'Account'"
              icon="account"
              expandable
              content-priority="text"
            >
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
    <HelpSheet v-if="helpAsked" :open="help" @close="help = false" />
  </nldd-shell>
</template>
