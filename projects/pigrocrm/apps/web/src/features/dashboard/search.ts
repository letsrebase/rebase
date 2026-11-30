import type { components } from '@/lib/api-types'
import { TAB_MODULES, type ModuleAccess } from '@/lib/modules'
import { currentMonth } from './period'

/**
 * `/app/?tab=&from=&to=&base=` — the dashboard's search params, and the one function that
 * reads them back.
 *
 * The period is in the URL because a screenshot or a shared link of a dashboard with no
 * explicit period is a number with no unit (§4). This is the first route in this codebase
 * with `validateSearch`; the validator lives here rather than inside the route file so it
 * can be tested directly, and so the route file keeps exporting nothing but `Route` (which
 * is what keeps it code-split).
 */

// Two tabs since 2026-09-08: the operational one (week, backlog, signals) is gone from
// the page; its API and MCP tool remain for the agent. Economica comes first since
// 2026-09-09 (Ivan's request): the home opens on the money, the pipeline is one tab away.
export const DASHBOARD_TABS = [
  // REB-1181: what asks for a person, what to invoice and the sales, in one screen with the
  // money figures on top. The Home opens here; the analysis tabs follow.
  { id: 'overview', label: 'Panoramica' },
  { id: 'economic', label: 'Economica' },
  { id: 'commercial', label: 'Commerciale' },
  // Slice 8 part A (REB-329): when the money already invoiced arrives. The one tab with
  // no period, so the picker is hidden on it -- see `DashboardPage`.
  { id: 'receivables', label: 'Scadenziario' },
  // REB-757: the year as the accountant reads it, and the CSV of it. The period picker
  // names the year, as it does on Economica.
  { id: 'year', label: 'Anno' },
  // REB-756: the days of the period by state, the rate they really earned and the trend of
  // days worked without the approval the contract asks for.
  { id: 'work_units', label: 'Giornate' },
] as const

export type TabId = (typeof DASHBOARD_TABS)[number]['id']

/**
 * The tabs a space with these modules on shows (REB-953, spec 2026-11-09 B5): «Anno» is
 * `taxes`, «Giornate» is `days`, «Commerciale» is `deals` (the table is `TAB_MODULES`);
 * «Economica» and «Scadenziario» are the core's and always stay, and «Panoramica» leads a
 * company's Home (REB-1181).
 */
export function availableTabs(access: ModuleAccess) {
  return DASHBOARD_TABS.filter((tab) => access.on(...(TAB_MODULES[tab.id] ?? [])))
}

/**
 * The tab to draw for the one the URL names: that tab when the space shows it, else the
 * first it does show. The URL's own validator cannot know the modules, and a bookmark of
 * «Anno» must open something rather than a tab that is not there.
 */
export function resolveTab(tab: TabId, access: ModuleAccess): TabId {
  const tabs = availableTabs(access)
  return tabs.some((candidate) => candidate.id === tab) ? tab : (tabs[0]?.id ?? 'overview')
}

/**
 * Which month a document's money falls in on the economic charts (ORB-133): the accrual
 * period it declares, or the money's own dates. The type is the server's, read off the
 * response it echoes, so the two readings cannot be spelled differently on the two sides.
 * Competenza first because it is the default Ivan asked for («default a competenza»).
 */
export type CashBase = components['schemas']['CashOverview']['base']

/** `label` is the switch's word, `phrase` the one the page's sentence uses («Vista
 *  economica 2026 per competenza»): the wire value is a contract, never copy. */
export const CASH_BASES: readonly { id: CashBase; label: string; phrase: string }[] = [
  { id: 'accrual', label: 'Competenza', phrase: 'per competenza' },
  { id: 'collection', label: 'Incasso', phrase: 'per incasso' },
]

const LEGACY_TABS: Record<string, TabId> = {
  'economica': 'economic',
  'commerciale': 'commercial',
  'scadenziario': 'receivables',
  'anno': 'year',
  'giornate': 'work_units',
}

const LEGACY_BASES: Record<string, CashBase> = { 'competenza': 'accrual', 'incasso': 'collection' }

export type DashboardSearch = { tab: TabId; from: string; to: string; base: CashBase }

/**
 * A `YYYY-MM-DD` that names a day that exists.
 *
 * The shape alone is not enough: `new Date("2026-02-30")` does not fail, it rolls over to
 * 2 March, so a regex-only check would send the server a date the user never wrote — and
 * get a 422 on the home screen for a mistyped bookmark. Round-tripping through `Date` is
 * what catches that, and it costs no coercion of an API value, which is what
 * `src/test/no-browser-arithmetic.test.ts` bans in this folder.
 */
function isCalendarDate(value: unknown): value is string {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false
  const parsed = new Date(`${value}T00:00:00Z`)
  return !isNaN(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value
}

/**
 * Fills in rather than rejects. The dashboard is the landing page, so a bare `/app/` must
 * open on the current month, and a mistyped date must fall back rather than throw — a 404
 * on the home screen because a query parameter is missing would be absurd.
 *
 * What it deliberately does *not* decide is whether the two bounds make sense together.
 * `PeriodQuery.resolve` answers `da > a` with a named `ValidationFailed` whose message
 * the error banner shows; re-deciding it here is how two interfaces start disagreeing, and
 * silently swapping the bounds would answer a different question from the one the link
 * asked.
 */
/**
 * The search a link into the dashboard sends when it has no period of its own to name:
 * the current month, on the overview tab -- the first one drawn.
 *
 * It exists because `search={{}}` does not typecheck. TanStack derives what `<Link>` and
 * `navigate` must supply from the validator's *return* type, not its parameter type, so
 * every link to `/app` has to name all three keys — declaring the parameter optional does
 * not change that, and was tried.
 *
 * Which turns out to be the right behaviour rather than a concession. §4 puts the period
 * in the URL precisely so that a screenshot or a shared link of a dashboard is not a
 * number without a unit; a link that arrives with an empty search leaves the address bar
 * saying nothing until the validator fills it in. Sending the resolved month makes the
 * URL true from the first paint, and there is still exactly one definition of "the
 * default period" — this function and the validator both call `currentMonth()`.
 */
export function defaultDashboardSearch(): DashboardSearch {
  const { from, to } = currentMonth()
  return { tab: 'overview', from, to, base: 'accrual' }
}

/**
 * The Home's search: the dashboard's, plus the Gmail consent flow's `outcome`, which the
 * callback appends when it brings an empty space back to its start page (REB-222). A
 * string or nothing, looked up in a fixed table where it is shown (`consentOutcome`),
 * exactly as on Impostazioni → Gmail. Optional, so a link into the dashboard never has
 * to name it.
 */
export type HomeSearch = DashboardSearch & { outcome?: string }

export function validateHomeSearch(search: Record<string, unknown>): HomeSearch {
  const dashboard = validateDashboardSearch(search)
  return typeof search.outcome === 'string' ? { ...dashboard, outcome: search.outcome } : dashboard
}

export function validateDashboardSearch(search: Record<string, unknown>): DashboardSearch {
  const fallback = currentMonth()
  // Links already sent (the Monday digest, bookmarks) carry the Italian words of before the
  // English rename of 2026-11-02: `tab=anno`, `da=`, `a=`, `base=competenza`. They keep
  // opening the same view, so each is read as the word it became.
  const tabId = LEGACY_TABS[String(search.tab)] ?? search.tab
  const baseId = LEGACY_BASES[String(search.base)] ?? search.base
  const from = search.from ?? search.da
  const to = search.to ?? search.a
  const tab = DASHBOARD_TABS.find((candidate) => candidate.id === tabId)?.id ?? 'overview'
  // The same fill-in-rather-than-reject as the tab: a link carrying `base=issue`
  // (the P&L's reading, not this view's) opens on the default rather than on a 422.
  const base = CASH_BASES.find((candidate) => candidate.id === baseId)?.id ?? 'accrual'
  return {
    tab,
    from: isCalendarDate(from) ? from : fallback.from,
    to: isCalendarDate(to) ? to : fallback.to,
    base,
  }
}
