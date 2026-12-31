/** The public API of Grip. A field that the reader may not read is missing from an answer. */

export type Role = 'beheerder' | 'team' | 'meelezer';
/** How much of the budget someone sees. */
export type BudgetLevel = 'alles' | 'zonder_functieregels' | 'alleen_totalen';

export interface Organisation {
  id: string;
  naam: string;
}

export interface HeldRole {
  id: string;
  rol: Role;
  budgetinzage: BudgetLevel;
  organisatie: Organisation;
}

export interface Person {
  id: string;
  naam: string | null;
  rollen: HeldRole[];
}

/** Where the roles that hold and what was recorded differ (GDR 0033). */
export interface RoleDifference {
  roltoekenning: string;
  persoon: string;
  rol: Role;
  budgetinzage: BudgetLevel;
  organisatie: string;
  soort: 'staat_klaar' | 'gestopt' | 'niet_vastgelegd' | 'telt_niet' | 'wijkt_af';
  /** Whether what is ready or was stopped ends the role, instead of giving it. */
  beeindiging: boolean;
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
  opdrachtnemer?: string | null;
  opdrachtnemer_naam?: string;
  bedrag?: number;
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

/** What was recorded once about a claim or a budget line, with the identifiers that it came with. */
export interface Entry {
  id: string;
  volgnummer: number;
  dag: string;
  handeling: string;
  onderdeel: string;
  claim?: string;
  begrotingsregel?: string;
  vastgelegd_door: string;
  namens: string;
  gegevens: {
    soort?: string;
    begrotingsjaar?: number;
    schatting?: number;
    bedrag?: number;
    verschil?: number;
    aanvrager?: string;
    budgethouder?: string | null;
    opdrachtnemer?: string | null;
    begrotingsregel?: string | null;
    betaald_uit?: string | null;
    dag_van_toezegging?: string | null;
    dag_van_vastlegging?: string | null;
    toelichting?: string;
    functie?: boolean;
    jaren?: { jaar: number; bedrag?: number }[];
    perioden?: Period[];
  };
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
