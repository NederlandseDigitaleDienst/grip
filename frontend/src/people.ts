/** Who records needs the people to choose from, and only who may record gets them: the API decides (GDR 0023). */

import { ref, shallowRef } from 'vue';

import { ApiError, type Person, request } from './api';

export function usePeople() {
  // Null for who may not record.
  const people = shallowRef<Person[] | null>(null);
  // Set when Grip could not say whether this person may record.
  const peopleFailure = ref('');

  async function findPeople(): Promise<void> {
    peopleFailure.value = '';
    try {
      people.value = await request<Person[]>('/personen');
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      // Refused is an answer. The screen itself notices an ended session.
      if (error.status !== 401 && error.status !== 403) peopleFailure.value = error.message;
    }
  }

  return { people, peopleFailure, findPeople };
}
