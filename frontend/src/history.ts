/** How what was recorded is shown. A name, a text or an amount is there only when the API gave it. */

import type { Claim, Entry, Organisation, Period, Person, Planning } from './api';
import { day, euros } from './format';
import type { ExpenseRequest } from './requests';

export interface History {
  entries: Entry[];
  claims: Claim[];
  requests: ExpenseRequest[];
  lines: Planning['regels'];
  organisations: Organisation[];
  people: Person[];
}

export interface HistoryRow {
  id: string;
  subject: string;
  what: string;
  details: string[];
  when: string;
}

const PARTS: Record<string, string> = {
  claim: 'Opdracht of uitgave',
  toezegging: 'Toezegging',
  uitgebrachte_offerte: 'Uitgebrachte offerte',
  aanvaarde_offerte: 'Aanvaarde offerte',
  opdrachtbrief: 'Opdrachtbrief',
  addendum: 'Addendum',
  reden_tekort: 'Reden van het tekort',
  aanvraag: 'Aanvraag',
  toewijzing: 'Toewijzing',
  goedkeuring: 'Goedkeuring',
  afwijzing: 'Afwijzing',
  betaalperioden: 'Betaalperioden',
  begrotingsregel: 'Begrotingsregel',
  bedragen: 'Bedragen',
};
const ACTIONS: Record<string, string> = {
  vastlegging: 'vastgelegd',
  wijziging: 'gewijzigd',
  correctie: 'hersteld',
  intrekking: 'ingetrokken',
};
const KINDS: Record<string, string> = { opdracht: 'Opdracht', uitgave: 'Uitgave' };

const amount = (label: string, cents: number | undefined) =>
  cents === undefined ? undefined : `${label} ${euros(cents)}`;
const named = (label: string, name: string | null | undefined) => (name ? `${label} ${name}` : undefined);
const onDay = (label: string, date: string | null | undefined) => (date ? `${label} ${day(date)}` : undefined);
const periodLine = ({ begin, eind, bedrag }: Period) =>
  amount(`${day(begin)} tot en met ${day(eind)}:`, bedrag);

/** The newest first, each with what it is about. */
export function historyRows(history: History, year: number): HistoryRow[] {
  // A rejected expense is not among the claims, and its request still has its name.
  const claimNames = new Map(
    [...history.requests, ...history.claims].map((claim) => [claim.claim, claim.omschrijving]),
  );
  const lineNames = new Map(history.lines.map((line) => [line.begrotingsregel, line.omschrijving]));
  const organisations = new Map(history.organisations.map((one) => [one.id, one.naam]));
  const people = new Map(history.people.map((one) => [one.id, one.naam]));
  // A claim that the year no longer has is named by its kind, which only its first entry says.
  const kinds = new Map(
    history.entries.flatMap((entry) =>
      entry.claim && entry.gegevens.soort ? [[entry.claim, KINDS[entry.gegevens.soort]] as const] : [],
    ),
  );
  const claimName = (id: string) => claimNames.get(id) ?? kinds.get(id) ?? 'Opdracht of uitgave';

  function row(entry: Entry): HistoryRow {
    const given = entry.gegevens;
    const subject =
      entry.claim === undefined
        ? (lineNames.get(entry.begrotingsregel ?? '') ?? 'Begrotingsregel')
        : claimName(entry.claim);
    const years = (given.jaren ?? []).flatMap(({ jaar, bedrag }) =>
      bedrag === undefined ? [] : [`${String(jaar)}: ${euros(bedrag)}`],
    );
    const details = [
      named('Reden:', given.toelichting),
      amount('Schatting', given.schatting),
      amount('Bedrag', given.bedrag),
      amount('Verschil', given.verschil),
      years.join(', '),
      ...(given.perioden ?? []).map(periodLine),
      given.begrotingsjaar === undefined || given.begrotingsjaar === year
        ? undefined
        : `Budget van ${String(given.begrotingsjaar)}`,
      onDay('Toegezegd op', given.dag_van_toezegging),
      onDay('Op schrift op', given.dag_van_vastlegging),
      named('Begrotingsregel:', lineNames.get(given.begrotingsregel ?? '')),
      named('Betaald uit', given.betaald_uit ? claimName(given.betaald_uit) : undefined),
      named('Aanvrager:', people.get(given.aanvrager ?? '')),
      named('Opdrachtnemer:', organisations.get(given.opdrachtnemer ?? '')),
      named('Budgethouder:', people.get(given.budgethouder ?? '')),
      given.functie ? 'Functie' : undefined,
    ];
    const by = [
      day(entry.dag),
      named('door', people.get(entry.vastgelegd_door)),
      named('namens', organisations.get(entry.namens)),
    ];
    return {
      id: entry.id,
      subject,
      what: `${PARTS[entry.onderdeel] ?? 'Onderdeel'} ${ACTIONS[entry.handeling] ?? 'vastgelegd'}`,
      details: details.filter((line): line is string => Boolean(line)),
      when: by.filter(Boolean).join(', '),
    };
  }

  return [...history.entries].sort((one, other) => other.volgnummer - one.volgnummer).map(row);
}
