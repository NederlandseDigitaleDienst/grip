/** The public API of Grip. A field that the reader may not read is missing from an answer. */

export interface Person {
  id: string;
  naam: string | null;
  rol: 'beheerder' | 'team' | 'team_totalen' | 'meelezer' | null;
}

export interface Reason {
  claim: string;
  reden: string;
  toelichting?: string;
}

export interface Budget {
  budget?: number;
  indicatief_budget?: number;
  vervalt_na_dit_jaar?: number;
  geclaimd?: number;
  voorzien?: number;
  beschikbaar?: number;
  tekort?: number;
  reden_ontbreekt?: boolean;
  redenen: Reason[];
}

export interface Claim {
  claim: string;
  omschrijving?: string;
  soort: string;
  grondslag: string;
  telt_mee: boolean;
  betaald_uit: string | null;
  opdracht_volgt_nog: boolean;
  vastgelegd_na_het_jaar: boolean;
  opdrachtnemer_naam?: string;
  geclaimd?: number;
  voorzien?: number;
  uitgaven_boven_opdracht?: number;
}

export interface Grant {
  toekenning: string;
  omschrijving?: string;
  incidenteel: boolean;
  einddatum: string | null;
  telt_mee: boolean;
  bedrag?: number;
  indicatief_bedrag?: number;
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    detail: string,
  ) {
    super(detail);
  }
}

const UNREACHABLE = 'Grip is nu niet bereikbaar. Probeer het straks opnieuw.';

export async function request<Answer>(path: string, init?: RequestInit): Promise<Answer> {
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, init);
  } catch {
    throw new ApiError(0, UNREACHABLE);
  }
  if (!response.ok) {
    const problem = (await response.json().catch(() => null)) as { detail?: string } | null;
    throw new ApiError(response.status, problem?.detail ?? UNREACHABLE);
  }
  return (response.status === 204 ? undefined : await response.json()) as Answer;
}
