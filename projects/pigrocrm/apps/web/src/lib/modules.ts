import { useQuery } from '@tanstack/react-query'
import { useMemo } from 'react'
import { api, unwrap } from './api'
import type { components } from './api-types'
import { queryKeys } from './query'

/**
 * The space's modules (spec 2026-11-09, A2 and B2, REB-953): which groups of features the
 * space has on, and the one table that says which page belongs to which group.
 *
 * Visibility is decided here and nowhere else. The sidebar, the settings sections, the
 * route guard (`ModuleGate`) and the pages that point into a module all ask this file:
 * `ROUTE_MODULES` for "which module owns this path" and `useModules().on(...)` for "is it
 * on". A component never spells `deals` in an `if` of its own beyond that one question.
 *
 * Its own module and not part of `lib/auth.tsx`, for the reason `lib/permissions.ts`
 * documents: component tests mock `@/lib/auth` wholesale.
 */

export type ModuleKey = components['schemas']['ModuleRead']['key']
export type ModuleRead = components['schemas']['ModuleRead']
export type SpaceModules = components['schemas']['SpaceModulesRead']
export type SpaceProfile = NonNullable<SpaceModules['profile']>
export type OnboardingState = SpaceModules['onboarding']

/**
 * The module names as a person reads them, for the sentence a guard shows before the
 * server's own answer is in. The server's `label` wins once it has answered.
 */
export const MODULE_LABELS: Record<ModuleKey, string> = {
  deals: 'Deal',
  contracts: 'Contratti',
  days: 'Giornate',
  time: 'Ore',
  purchases: 'Acquisti',
  taxes: 'Tasse',
  staff: "Persone dell'azienda",
  collaborators: 'Collaboratori',
  cash: 'Cassa',
}

/**
 * Which module(s) own which page: the one table. A path belongs to the entry whose
 * `path` is the path itself or a prefix of it, so `/app/deal` covers the board, the list
 * and a deal's own page. An entry needing several modules exists only when all are on
 * (a surface spanning modules, spec A2).
 *
 * Only what a module owns is listed: the core (organizations, people, activities, calendar,
 * reminders, proposals, invoices, documents, agents, the settings that are not a module's)
 * has no row, and `modulesOfPath` answers `[]` for it.
 */
export const ROUTE_MODULES: ReadonlyArray<{ path: string; modules: readonly ModuleKey[] }> = [
  // deals: pipeline, deals, offers.
  { path: '/app/deal', modules: ['deals'] },
  { path: '/app/settings/pipeline', modules: ['deals'] },
  // contracts: contracts, rate cards, renewals, recurring fees, expenses and caps.
  { path: '/app/contracts', modules: ['contracts'] },
  // days (REB-1179): worked days, their approvals and the day register, on top of the contracts.
  { path: '/app/days', modules: ['days'] },
  { path: '/app/approvals', modules: ['days'] },
  // time: the hours register, the timer and the rates the hours are priced with.
  { path: '/app/hours', modules: ['time'] },
  { path: '/app/settings/rates', modules: ['time'] },
  // taxes: the page of the legal entity's taxes, their readings and dates (REB-1026). The
  // ceiling and the year register stay where they are, on the Home.
  { path: '/app/taxes', modules: ['taxes'] },
  // staff: the people the company pays and what they cost (REB-1027).
  { path: '/app/staff', modules: ['staff'] },
  // expense notes become purchases, so the page needs both modules: with `purchases` off it is
  // gone and «Persone dell'azienda» stays (REB-1046, the brief's «Module off»).
  { path: '/app/expense-notes', modules: ['staff', 'purchases'] },
  // purchases: the purchases register, its pages and the cost categories. A deal's own
  // «Acquisti» block stays on its Ore tab, `time` and `purchases` together.
  { path: '/app/purchases', modules: ['purchases'] },
  // cash: the schedule's page and the bank accounts under it (REB-1025). The tab «Scadenziario»
  // is the core's and has no row in `TAB_MODULES`.
  { path: '/app/cash', modules: ['cash'] },
  // The IVA cycle is part of `purchases` (suppliers design § 8): its settlement sums the purchase
  // register, so the page follows the module whole (the brief's «sales register alone» is an
  // open point, not an answer).
  { path: '/app/vat', modules: ['purchases'] },
  { path: '/app/settings/cost-categories', modules: ['purchases'] },
  // «Fornitori» is the registry's supplier list, its own page (REB-1053): the `purchases` module's.
  // «Clienti» and the organization's own page, which a supplier shares, are the core's.
  { path: '/app/suppliers', modules: ['purchases'] },
  // collaborators: the freelancers' engagements, «Collaboratori» in the sidebar and in «Altro» (the
  // module's own name, REB-1053; its rows are still «incarichi»).
  { path: '/app/engagements', modules: ['collaborators'] },
]

/** The modules a path needs; `[]` for a page of the core. */
export function modulesOfPath(path: string): readonly ModuleKey[] {
  const entry = ROUTE_MODULES.find(
    (candidate) => path === candidate.path || path.startsWith(`${candidate.path}/`),
  )
  return entry?.modules ?? []
}

/**
 * Which dashboard tab belongs to which module (B5): «Anno» to `taxes`, «Giornate» to
 * `days`, «Commerciale» to `deals`. The tabs that are the core's (Economica,
 * Scadenziario) have no row. Keyed by the tab id so `features/dashboard/search.ts` keeps
 * the list of tabs and this file the ownership.
 */
export const TAB_MODULES: Readonly<Record<string, readonly ModuleKey[]>> = {
  commercial: ['deals'],
  year: ['taxes'],
  work_units: ['days'],
}

/** What a page asks about the space's modules. */
export interface ModuleAccess {
  /** Whether the modules for `keys` are all on. Everything is on until the space's
   *  answer is in (or when it could not be read), so nothing flashes away or breaks. */
  on: (...keys: readonly ModuleKey[]) => boolean
  /** The first of `keys` that is off, or `undefined`. */
  firstOff: (...keys: readonly ModuleKey[]) => ModuleKey | undefined
  /** The module's name as a person reads it. */
  label: (key: ModuleKey) => string
  /** The space's profile (spec 2026-11-09, B1): `null` until chosen, and also while the
   *  first read is on its way or when it failed, which the Home reads as «company». */
  profile: SpaceProfile | null
  /** The first read is still on its way: a guard that would turn a page away waits for
   *  it, and a read that failed is not "loading" but "not known" (everything on). */
  loading: boolean
  /** Where the space is in the onboarding (B3): `null` while the answer is not known, which
   *  is also what a read that failed says, so nothing covers the screen on a guess. */
  onboarding: OnboardingState | null
}

/**
 * Whether recording work days stays in the background (REB-1054): a `company` space bills by the
 * deal and the invoice, and records days rarely, so «Giornata» is not a headline action there.
 * The feature is all still there, on its own page and from the contract. A `solo` space, which
 * bills a contract by the day, and a space whose profile is not chosen yet are unchanged. This is
 * the one question the «+» sheet, the Home and the sidebar ask, so they cannot disagree.
 */
export function daysInBackground(access: Pick<ModuleAccess, 'profile'>): boolean {
  return access.profile === 'company'
}

/** The access a space with this answer has. `undefined` is "not known": all on. */
export function moduleAccess(data: SpaceModules | undefined, loading = false): ModuleAccess {
  const enabled =
    data === undefined
      ? null
      : new Set(data.modules.filter((module) => module.enabled).map((module) => module.key))
  const firstOff = (...keys: readonly ModuleKey[]) =>
    enabled === null ? undefined : keys.find((key) => !enabled.has(key))
  return {
    on: (...keys) => firstOff(...keys) === undefined,
    firstOff,
    label: (key) => data?.modules.find((module) => module.key === key)?.label ?? MODULE_LABELS[key],
    profile: data?.profile ?? null,
    loading,
    onboarding: data?.onboarding ?? null,
  }
}

/**
 * `GET /api/settings/modules`, once for the whole shell (every member may read it).
 *
 * Fresh for ten seconds, which is what the server's settings cache lives (`OVERRIDES_TTL_SECONDS`),
 * and refetched on window focus: a switch made in another tab or by an administrator
 * reaches this one the next time it is looked at. A failed read, or an answer that is not
 * the shape the API documents, reads as "not known" and every module as on: a page that
 * wrongly shows a part of an off module answers 404 politely, a page that wrongly hides a
 * part of an on module loses work.
 */
export function useModules(): ModuleAccess {
  const { data, isPending, errorUpdateCount } = useQuery({
    queryKey: queryKeys.modules,
    queryFn: async () => {
      const body = await unwrap(api.GET('/api/settings/modules'))
      if (!Array.isArray(body?.modules)) throw new Error('settings/modules: no list')
      return body
    },
    staleTime: 10_000,
    retry: false,
    // A read that failed is not asked again by every component that mounts afterwards (a
    // page that mounts ten of them would ask ten times, and each retry would put the query
    // back to «pending» under the others); the next window focus asks once.
    retryOnMount: false,
  })
  // «Loading» is the first read only: a refetch after a failure puts the query back to
  // pending, and a guard that waited on that would flash its pending page on every focus.
  const loading = isPending && errorUpdateCount === 0
  return useMemo(() => moduleAccess(data, loading), [data, loading])
}
