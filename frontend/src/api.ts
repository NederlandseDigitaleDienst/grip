/** The public API of Grip. A field that the reader may not read is missing from an answer. */

export interface Person {
  id: string;
  naam: string | null;
  rol: 'beheerder' | 'team' | 'team_totalen' | 'meelezer' | null;
  organisatie?: Organisation | null;
}

export interface Organisation {
  id: string;
  naam: string;
}

/** Where the role that holds and what was recorded differ (GDR 0028). */
export interface RoleDifference {
  roltoekenning: string;
  persoon: string;
  rol: NonNullable<Person['rol']>;
  organisatie: string;
  soort: 'staat_klaar' | 'gestopt' | 'niet_vastgelegd' | 'telt_niet';
}

/** What a new claim would do to the budget, before it is recorded. */
export interface Preview {
  telt_mee: boolean;
  beschikbaar?: number;
  tekort?: number;
  reden_nodig?: boolean;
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
  opdrachtnemer?: string;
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

export interface BudgetLine {
  begrotingsregel: string;
  omschrijving?: string;
  activiteit: string;
  functie: boolean;
  ingediend?: number;
  huidig?: number;
  verschil?: number;
  geclaimd?: number;
  voorzien?: number;
}

export interface Planning {
  ingediend?: number;
  gepland?: number;
  verschil_met_budget?: number;
  geclaimd_zonder_regel?: number;
  voorzien_zonder_regel?: number;
  regels: BudgetLine[];
  activiteiten: { activiteit: string }[];
  functieregels_totaal: { activiteiten: string[]; bedrag?: number }[];
  functieregels_afgeschermd: boolean;
}

export interface Period {
  begin: string;
  eind: string;
  bedrag?: number;
}

export interface Forecast {
  betaald_in_het_jaar?: number;
  blijft_over?: number;
  betaald_in_een_ander_jaar?: number;
  niet_ingedeeld?: number;
  te_veel_ingedeeld?: number;
  bedrag_zonder_periode?: number;
  claims_met_periode: {
    claim: string;
    bedrag?: number;
    in_het_jaar?: number;
    in_een_ander_jaar?: number;
    niet_ingedeeld?: number;
    te_veel_ingedeeld?: number;
    perioden: Period[];
  }[];
  claims_zonder_periode: { claim: string; bedrag?: number }[];
  bedrag_op_ander_budget?: number;
  claims_op_ander_budget: { claim: string; begrotingsjaar: number; in_het_jaar?: number; perioden: Period[] }[];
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
export const UNREADABLE = 'Grip gaf een antwoord dat niet te lezen is. Probeer het straks opnieuw.';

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
  if (response.status === 204) return undefined as Answer;
  try {
    return (await response.json()) as Answer;
  } catch {
    // It can have been done, so this counts as no answer.
    throw new ApiError(0, UNREADABLE);
  }
}
