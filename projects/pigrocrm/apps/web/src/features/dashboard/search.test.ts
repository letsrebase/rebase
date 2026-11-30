import { describe, expect, it } from 'vitest'
import { moduleAccess } from '@/lib/modules'
import { spaceModules } from '@/lib/modules.testing'
import type { ModuleKey } from '@/lib/modules'
import { DASHBOARD_TABS, availableTabs, defaultDashboardSearch, resolveTab, validateDashboardSearch } from './search'

const access = (off: readonly ModuleKey[]) => moduleAccess(spaceModules(off))
const ids = (off: readonly ModuleKey[]) => availableTabs(access(off)).map((tab) => tab.id)

describe('availableTabs (REB-953)', () => {
  it('has all six tabs while every module is on or the answer is not known', () => {
    expect(ids([])).toEqual(DASHBOARD_TABS.map((tab) => tab.id))
    expect(availableTabs(moduleAccess(undefined))).toHaveLength(6)
  })

  it('takes «Anno» from taxes, «Giornate» from contracts and «Commerciale» from deals', () => {
    expect(ids(['taxes'])).toEqual(['overview', 'economic', 'commercial', 'receivables', 'work_units'])
    expect(ids(['contracts'])).toEqual(['overview', 'economic', 'commercial', 'receivables', 'year'])
    expect(ids(['deals'])).toEqual(['overview', 'economic', 'receivables', 'year', 'work_units'])
  })

  it('keeps «Panoramica», «Economica» and «Scadenziario», the core’s, with every module off', () => {
    expect(ids(['deals', 'contracts', 'time', 'purchases', 'taxes'])).toEqual(['overview', 'economic', 'receivables'])
  })
})

describe('the tabs of a company space (REB-1054)', () => {
  const company = moduleAccess(spaceModules([], 'company'))

  it('draws «Giornate» last and opens on «Panoramica», as a solo space does', () => {
    const tabs = availableTabs(company).map((tab) => tab.id)
    expect(tabs.at(-1)).toBe('work_units')
    expect(tabs[0]).toBe('overview')
    expect(tabs).toEqual(availableTabs(moduleAccess(spaceModules([], 'solo'))).map((tab) => tab.id))
  })

  it('never falls back to «Giornate» when the URL names a tab that is not shown', () => {
    expect(resolveTab('year', moduleAccess(spaceModules(['taxes'], 'company')))).toBe('overview')
    expect(resolveTab('work_units', moduleAccess(spaceModules(['contracts'], 'company')))).toBe('overview')
  })
})

describe('resolveTab', () => {
  it('keeps the tab the URL names when the space shows it', () => {
    expect(resolveTab('year', access([]))).toBe('year')
    expect(resolveTab('commercial', access(['taxes']))).toBe('commercial')
  })

  it('opens the first tab that is shown when the URL names one that is not', () => {
    expect(resolveTab('year', access(['taxes']))).toBe('overview')
    expect(resolveTab('work_units', access(['contracts']))).toBe('overview')
    expect(resolveTab('commercial', access(['deals']))).toBe('overview')
  })
})

describe('the Home opens on «Panoramica» (REB-1181)', () => {
  it('lists it first and opens on it by default', () => {
    expect(DASHBOARD_TABS[0]).toEqual({ id: 'overview', label: 'Panoramica' })
    expect(defaultDashboardSearch().tab).toBe('overview')
    expect(validateDashboardSearch({}).tab).toBe('overview')
    expect(validateDashboardSearch({ tab: 'nonsense' }).tab).toBe('overview')
  })

  it('keeps the existing and legacy tab ids working', () => {
    expect(validateDashboardSearch({ tab: 'economic' }).tab).toBe('economic')
    expect(validateDashboardSearch({ tab: 'work_units' }).tab).toBe('work_units')
    expect(validateDashboardSearch({ tab: 'economica' }).tab).toBe('economic')
    expect(validateDashboardSearch({ tab: 'giornate' }).tab).toBe('work_units')
  })
})
