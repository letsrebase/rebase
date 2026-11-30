/**
 * The Home's «Panoramica» (REB-1181): the three blocks draw the server's strings and link to the
 * page each thing is acted on; a null block or row is not drawn; a zero says «niente»; reports
 * with no price say so.
 */
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '@/lib/api'
import { OverviewTab } from './OverviewTab'
import type { HomeOverview } from './queries'

vi.mock('@/lib/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/api')>()
  return { ...actual, api: { GET: vi.fn(), POST: vi.fn(), PUT: vi.fn(), DELETE: vi.fn() } }
})
vi.mock('@/lib/legalEntity', () => ({ useLegalEntity: () => ({ selected: null }) }))
// From 640 px the tab draws the money figures; below, the Home's lead does (REB-1025).
const wide = vi.hoisted(() => ({ value: true }))
vi.mock('@rebase/ui/use-media-query', () => ({ useMediaQuery: () => wide.value }))
vi.mock('@tanstack/react-router', () => ({
  Link: ({
    to,
    search,
    children,
    className,
  }: {
    to: string
    search?: Record<string, unknown>
    children: React.ReactNode
    className?: string
  }) => (
    <a
      href={search && Object.keys(search).length > 0 ? `${to}?${new URLSearchParams(Object.entries(search).map(([k, v]) => [k, String(v)]))}` : to}
      className={className}
    >
      {children}
    </a>
  ),
}))

const SUMMARY = {
  calculated_at: '2026-11-30T09:00:00Z',
  today: '2026-11-30',
  cash_enabled: true,
  show_outgoing: true,
  balance_today: '18420.50',
  balance_below_zero: false,
  balance_as_of: '2026-11-29',
  receivable: { total: '123456.00', late_total: '0.00', late_count: 0 },
  payable: { total: '9800.00', late_total: '0.00', late_count: 0 },
  next_7_days: { in_total: '4100.00', in_forecast: '0.00', out_total: '2500.00', out_forecast: '0.00' },
  alert: null,
}

const FULL: HomeOverview = {
  to_do: { monthly_reports_to_approve: 2, inbox_waiting: 5, proposals_pending: 0, expense_notes_waiting: 1 },
  to_invoice: {
    confirmed_proformas: { count: 3, amount: '4500.00' },
    closed_period_fees: { count: 1, amount: '800.00' },
    unbilled_hours: { hours: '12.50', value: '1250.00' },
    reports_to_invoice: { count: 4, amount: '3200.00', unpriced: 1 },
  },
  sales: {
    open_pipeline: { count: 7, amount: '52000.00' },
    closing_this_month: { count: 2, amount: '9000.00' },
    stale: 3,
    stale_after_days: 21,
    won_this_month: { count: 1, amount: '6000.00' },
  },
  calculated_at: '2026-11-30T09:00:00Z',
}

function answer(overview: unknown) {
  vi.mocked(api.GET).mockImplementation(((path: string) =>
    Promise.resolve({
      data: path === '/api/cash/summary' ? SUMMARY : overview,
      response: new Response(null, { status: 200 }),
    })) as never)
}

function renderTab() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <OverviewTab />
    </QueryClientProvider>,
  )
}

const row = (label: string) => screen.getByText(label).closest('a') as HTMLElement

beforeEach(() => {
  vi.mocked(api.GET).mockReset()
  wide.value = true
})

describe('OverviewTab', () => {
  it('draws the money figures and the three blocks with the server’s figures', async () => {
    answer(FULL)
    renderTab()
    expect(await screen.findByRole('heading', { name: 'Da fare' })).toBeInTheDocument()
    expect(await screen.findByText('Da incassare')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Da fatturare' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Vendite' })).toBeInTheDocument()

    expect(within(row('Rendiconti da approvare')).getByText('2')).toBeInTheDocument()
    expect(within(row('Documenti in arrivo')).getByText('5')).toBeInTheDocument()
    expect(within(row('Note spese')).getByText('1')).toBeInTheDocument()
    expect(row('Proforma confermate').textContent).toMatch(/3 · .*4\.500,00/)
    expect(row('Canoni del periodo chiuso').textContent).toMatch(/1 · .*800,00/)
    expect(row('Ore non fatturate').textContent).toMatch(/12,50 ore · .*1\.250,00/)
    expect(row('Rendiconti approvati da fatturare al cliente').textContent).toMatch(/4 · .*3\.200,00/)
    expect(row('Pipeline aperta').textContent).toMatch(/7 · .*52\.000,00/)
    expect(row('In chiusura questo mese').textContent).toMatch(/2 · .*9\.000,00/)
    expect(within(row('Fermi da più di 21 giorni')).getByText('3').closest('[data-tone]')).toHaveAttribute('data-tone', 'danger')
    expect(row('Vinti nel mese').textContent).toMatch(/1 · .*6\.000,00/)
    expect(within(row('Documenti in arrivo')).getByText('5').closest('[data-tone]')).toHaveAttribute('data-tone', 'gold')
  })

  it('leaves the money figures to the Home’s lead on a phone', async () => {
    wide.value = false
    answer(FULL)
    renderTab()
    expect(await screen.findByRole('heading', { name: 'Da fare' })).toBeInTheDocument()
    expect(screen.queryByText('Da incassare')).toBeNull()
  })

  it('links each row to the page where it is acted on', async () => {
    answer(FULL)
    renderTab()
    await screen.findByRole('heading', { name: 'Da fare' })
    const href = (label: string) => row(label).getAttribute('href')
    expect(href('Rendiconti da approvare')).toBe('/app/engagements?tab=todo')
    expect(href('Documenti in arrivo')).toBe('/app/inbox?tab=pending')
    expect(href("Proposte dell'assistente")).toBe('/app/proposals?status=pending')
    expect(href('Note spese')).toBe('/app/expense-notes')
    expect(href('Proforma confermate')).toBe('/app/invoices')
    expect(href('Canoni del periodo chiuso')).toBe('/app/reminders')
    expect(href('Ore non fatturate')).toBe('/app/hours')
    expect(href('Rendiconti approvati da fatturare al cliente')).toBe('/app/engagements?tab=todo')
    for (const label of ['Pipeline aperta', 'In chiusura questo mese', 'Fermi da più di 21 giorni', 'Vinti nel mese']) {
      expect(href(label)).toBe('/app/deal')
    }
  })

  it('says «niente» for a zero instead of hiding the row', async () => {
    answer(FULL)
    renderTab()
    await screen.findByRole('heading', { name: 'Da fare' })
    expect(within(row("Proposte dell'assistente")).getByText('niente')).toBeInTheDocument()
  })

  it('does not draw a block or a row that is null', async () => {
    answer({
      ...FULL,
      to_do: { ...FULL.to_do, monthly_reports_to_approve: null, expense_notes_waiting: null },
      to_invoice: null,
      sales: null,
    })
    renderTab()
    await screen.findByRole('heading', { name: 'Da fare' })
    expect(screen.queryByText('Rendiconti da approvare')).toBeNull()
    expect(screen.queryByText('Note spese')).toBeNull()
    expect(screen.getByText('Documenti in arrivo')).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Da fatturare' })).toBeNull()
    expect(screen.queryByRole('heading', { name: 'Vendite' })).toBeNull()
  })

  it('says «importo da definire» for the approved reports with no price', async () => {
    answer(FULL)
    renderTab()
    await screen.findByRole('heading', { name: 'Da fatturare' })
    expect(within(row('Rendiconti approvati da fatturare al cliente')).getByText('1 importo da definire')).toBeInTheDocument()
  })

  it('draws the count alone when no report is priced', async () => {
    answer({ ...FULL, to_invoice: { ...FULL.to_invoice, reports_to_invoice: { count: 2, amount: null, unpriced: 2 } } })
    renderTab()
    await screen.findByRole('heading', { name: 'Da fatturare' })
    const reports = row('Rendiconti approvati da fatturare al cliente')
    expect(reports.textContent).not.toMatch(/€/)
    expect(within(reports).getByText('2 importo da definire')).toBeInTheDocument()
  })
})
