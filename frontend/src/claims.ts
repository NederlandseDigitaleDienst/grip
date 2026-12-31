/** How the claims on a budget are shown. Every amount is one that the API gave. */

import type { Claim } from './api';
import { heavierBases } from './basis';
import { euros } from './format';

const KINDS: Record<string, string> = { opdracht: 'Opdracht', uitgave: 'Uitgave' };
const BASES: Record<string, string> = {
  schatting: 'schatting',
  offerte_uitgebracht: 'offerte uitgebracht',
  goedkeuring: 'goedgekeurd',
  toezegging: 'toezegging',
  offerte_aanvaard: 'offerte aanvaard',
  opdrachtbrief: 'opdrachtbrief',
};

export interface ClaimRow {
  id: string;
  title: string;
  details: string;
  amount?: string;
  orderToFollow: boolean;
  recordedLate: boolean;
  /** Whether a heavier basis than the one that counts can be recorded. */
  extendable: boolean;
}

export interface ClaimGroup {
  id: string;
  title: string;
  rows: ClaimRow[];
}

const capitalised = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

export function claimName(claim: Claim): string {
  return claim.omschrijving ?? KINDS[claim.soort] ?? 'Opdracht of uitgave';
}

function toRow(claim: Claim, all: Claim[], cents: number | undefined): ClaimRow {
  // Without a description the kind is the title already.
  const kind = claim.omschrijving === undefined ? undefined : KINDS[claim.soort];
  const details = [kind, BASES[claim.grondslag], claim.opdrachtnemer_naam];
  const source = all.find((other) => other.claim === claim.betaald_uit);
  if (source?.omschrijving) details.push(`betaald uit ${source.omschrijving}`);
  if (!claim.telt_mee) details.push('telt niet mee');
  // Only a difference that there is: the amount above the assignment as the API reports it.
  if (claim.uitgaven_boven_opdracht) {
    details.push(`${euros(claim.uitgaven_boven_opdracht)} meer uitgegeven dan de opdracht`);
  }
  return {
    id: claim.claim,
    title: claimName(claim),
    details: capitalised(details.filter(Boolean).join(', ')),
    ...(cents === undefined ? {} : { amount: euros(cents) }),
    orderToFollow: claim.opdracht_volgt_nog,
    recordedLate: claim.vastgelegd_na_het_jaar,
    extendable: heavierBases(claim.grondslag).length > 0,
  };
}

/** What counts for a claim now, with the amount of the API. */
export function standingBasis(claim: Claim): string {
  const amount = claim.bedrag === undefined ? undefined : euros(claim.bedrag);
  return [BASES[claim.grondslag], amount].filter(Boolean).join(', ');
}

/** Which claims stand behind which total. Without amounts there is one list. */
export function claimGroups(claims: Claim[]): ClaimGroup[] {
  const withAmounts = claims.some((claim) => claim.geclaimd !== undefined || claim.voorzien !== undefined);
  const groups: ClaimGroup[] = withAmounts
    ? [
        {
          id: 'geclaimd',
          title: 'Geclaimd',
          rows: claims.filter((claim) => claim.geclaimd).map((claim) => toRow(claim, claims, claim.geclaimd)),
        },
        {
          id: 'voorzien',
          title: 'Voorzien',
          rows: claims.filter((claim) => claim.voorzien).map((claim) => toRow(claim, claims, claim.voorzien)),
        },
        {
          id: 'zonder-bedrag',
          title: 'Zonder eigen bedrag',
          rows: claims
            .filter((claim) => !claim.geclaimd && !claim.voorzien)
            .map((claim) => toRow(claim, claims, undefined)),
        },
      ]
    : [{ id: 'claims', title: 'Opdrachten en uitgaven', rows: claims.map((claim) => toRow(claim, claims, undefined)) }];
  return groups.filter((group) => group.rows.length > 0);
}
