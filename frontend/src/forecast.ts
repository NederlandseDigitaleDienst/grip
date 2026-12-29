/** How the forecast is shown. Every amount is one that the API gave. */

import type { Figure } from './AmountList.vue';
import type { Claim, Forecast, Period } from './api';
import { claimName } from './claims';
import { day, euros } from './format';

export interface PaymentRow {
  id: string;
  title: string;
  details: string[];
  amount?: string;
}

export interface PaymentGroup {
  id: string;
  title: string;
  rows: PaymentRow[];
}

export function forecastFigures(forecast: Forecast, year: number): Figure[] {
  const rows = [
    { label: `Verwacht te betalen in ${String(year)}`, cents: forecast.betaald_in_het_jaar },
    { label: 'Blijft dan over van het budget', cents: forecast.blijft_over },
    // Nothing of these is no news.
    { label: 'Verwacht te betalen in een ander jaar', cents: forecast.betaald_in_een_ander_jaar || undefined },
    { label: 'Nog niet over perioden verdeeld', cents: forecast.niet_ingedeeld || undefined },
    { label: 'Te veel over perioden verdeeld', cents: forecast.te_veel_ingedeeld || undefined },
    { label: 'Zonder betaalperiode', cents: forecast.bedrag_zonder_periode || undefined },
    { label: `Op het budget van een ander jaar, in ${String(year)}`, cents: forecast.bedrag_op_ander_budget || undefined },
  ];
  return rows.flatMap(({ label, cents }) => (cents === undefined ? [] : [{ label, amount: euros(cents) }]));
}

function periodText({ begin, eind, bedrag }: Period): string {
  const period = `${day(begin)} tot en met ${day(eind)}`;
  return bedrag === undefined ? period : `${period}: ${euros(bedrag)}`;
}

function row(id: string, names: Map<string, string>, details: string[], cents?: number): PaymentRow {
  return {
    id,
    title: names.get(id) ?? 'Opdracht of uitgave',
    details,
    ...(cents === undefined ? {} : { amount: euros(cents) }),
  };
}

/** `claims` are those of the year and of the other budgets that are paid from in this year. */
export function paymentGroups(forecast: Forecast, claims: Claim[]): PaymentGroup[] {
  const names = new Map(claims.map((claim) => [claim.claim, claimName(claim)]));
  const groups = [
    {
      id: 'met-periode',
      title: 'Met betaalperiode',
      rows: forecast.claims_met_periode.map((paid) => {
        const details = paid.perioden.map(periodText);
        if (paid.bedrag !== undefined) details.push(`Heel bedrag: ${euros(paid.bedrag)}`);
        if (paid.niet_ingedeeld) details.push(`Nog niet verdeeld: ${euros(paid.niet_ingedeeld)}`);
        if (paid.te_veel_ingedeeld) details.push(`Te veel verdeeld: ${euros(paid.te_veel_ingedeeld)}`);
        return row(paid.claim, names, details, paid.in_het_jaar);
      }),
    },
    {
      id: 'zonder-periode',
      title: 'Zonder betaalperiode',
      rows: forecast.claims_zonder_periode.map((claim) => row(claim.claim, names, [], claim.bedrag)),
    },
    {
      id: 'ander-budget',
      title: 'Op het budget van een ander jaar',
      rows: forecast.claims_op_ander_budget.map((paid) =>
        row(
          paid.claim,
          names,
          [`Budget ${String(paid.begrotingsjaar)}`, ...paid.perioden.map(periodText)],
          paid.in_het_jaar,
        ),
      ),
    },
  ];
  return groups.filter((group) => group.rows.length > 0);
}
