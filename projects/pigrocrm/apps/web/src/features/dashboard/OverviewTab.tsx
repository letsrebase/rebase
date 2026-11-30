import { Link, type LinkProps } from '@tanstack/react-router'
import type { ReactNode } from 'react'
import { LoadingState } from '@/components/LoadingState'
import { QueryErrorBanner } from '@/components/QueryErrorBanner'
import { StatusPill, type StatusTone } from '@/components/StatusPill'
import { useMediaQuery } from '@rebase/ui/use-media-query'
import { Figures } from '@/features/cash/home/PhoneCashFigures'
import { isZero } from '@/features/cash/schedule/labels'
import { Freshness } from './Freshness'
import { hours, money } from './format'
import { useHomeOverview, type HomeOverview } from './queries'

type Target = LinkProps
type Block<K extends keyof HomeOverview> = NonNullable<HomeOverview[K]>

/** One row: its label on the left, its figure on the right, the whole row a link to the page
 *  where the thing is acted on. `note` is the muted line under the label. */
function Row({ label, to, note, children }: { label: string; to: Target; note?: string; children: ReactNode }) {
  return (
    <li>
      <Link
        {...to}
        className="flex items-baseline justify-between gap-3 py-2 text-sm hover:underline hover:underline-offset-4"
      >
        <span className="min-w-0">
          {label}
          {note && <span className="block text-xs text-muted-foreground">{note}</span>}
        </span>
        <span className="shrink-0 text-right tabular-nums">{children}</span>
      </Link>
    </li>
  )
}

/** A zero is said, never hidden: «niente» in muted text. */
function Nothing() {
  return <span className="text-muted-foreground">niente</span>
}

function Count({ count, tone }: { count: number; tone: StatusTone }) {
  return count === 0 ? <Nothing /> : <StatusPill tone={tone}>{count}</StatusPill>
}

/** `count · amount`, or «niente» for none. The amount is the server's string. */
function CountAmount({ count, amount }: { count: number; amount: string | null }) {
  if (count === 0) return <Nothing />
  return <span>{amount === null ? count : `${count} · ${money(amount)}`}</span>
}

function Card({ title, to, linkLabel, children }: { title: string; to: Target; linkLabel: string; children: ReactNode }) {
  return (
    <section aria-label={title} className="min-w-0 border border-border bg-card px-4 py-3">
      <div className="flex items-baseline justify-between gap-3 border-b-2 border-foreground pb-2">
        <h2 className="text-base font-semibold">{title}</h2>
        <Link {...to} className="text-xs text-muted-foreground underline underline-offset-4">
          {linkLabel}
        </Link>
      </div>
      <ul className="divide-y divide-border">{children}</ul>
    </section>
  )
}

function ToDo({ block }: { block: Block<'to_do'> }) {
  const rows = [
    block.monthly_reports_to_approve !== null && (
      <Row key="reports" label="Rendiconti da approvare" to={{ to: '/app/engagements', search: { tab: 'todo' } }}>
        <Count count={block.monthly_reports_to_approve} tone="gold" />
      </Row>
    ),
    block.inbox_waiting !== null && (
      <Row key="inbox" label="Documenti in arrivo" to={{ to: '/app/inbox', search: { tab: 'pending' } }}>
        <Count count={block.inbox_waiting} tone="gold" />
      </Row>
    ),
    block.proposals_pending !== null && (
      <Row key="proposals" label="Proposte dell'assistente" to={{ to: '/app/proposals', search: { status: 'pending' } }}>
        <Count count={block.proposals_pending} tone="gold" />
      </Row>
    ),
    block.expense_notes_waiting !== null && (
      <Row key="notes" label="Note spese" to={{ to: '/app/expense-notes', search: {} }}>
        <Count count={block.expense_notes_waiting} tone="gold" />
      </Row>
    ),
  ].filter(Boolean)
  if (rows.length === 0) return null
  return (
    <Card title="Da fare" to={{ to: '/app/activities', search: { view: 'all' } }} linkLabel="Attività">
      {rows}
    </Card>
  )
}

function ToInvoice({ block }: { block: Block<'to_invoice'> }) {
  const { confirmed_proformas, closed_period_fees, unbilled_hours, reports_to_invoice } = block
  const rows = [
    confirmed_proformas && (
      <Row key="proformas" label="Proforma confermate" to={{ to: '/app/invoices', search: {} }}>
        <CountAmount count={confirmed_proformas.count} amount={confirmed_proformas.amount} />
      </Row>
    ),
    closed_period_fees && (
      <Row key="fees" label="Canoni del periodo chiuso" to={{ to: '/app/reminders' }}>
        <CountAmount count={closed_period_fees.count} amount={closed_period_fees.amount} />
      </Row>
    ),
    unbilled_hours && (
      <Row key="hours" label="Ore non fatturate" to={{ to: '/app/hours' }}>
        {isZero(unbilled_hours.hours) ? (
          <Nothing />
        ) : (
          <span>
            {hours(unbilled_hours.hours)} · {money(unbilled_hours.value)}
          </span>
        )}
      </Row>
    ),
    reports_to_invoice && (
      <Row
        key="reports"
        label="Rendiconti approvati da fatturare al cliente"
        to={{ to: '/app/engagements', search: { tab: 'todo' } }}
        note={reports_to_invoice.unpriced > 0 ? `${reports_to_invoice.unpriced} importo da definire` : undefined}
      >
        <CountAmount count={reports_to_invoice.count} amount={reports_to_invoice.amount} />
      </Row>
    ),
  ].filter(Boolean)
  if (rows.length === 0) return null
  return (
    <Card title="Da fatturare" to={{ to: '/app/invoices', search: {} }} linkLabel="Fatture">
      {rows}
    </Card>
  )
}

function Sales({ block }: { block: Block<'sales'> }) {
  const deals: Target = { to: '/app/deal' }
  return (
    <Card title="Vendite" to={deals} linkLabel="Deal">
      <Row label="Pipeline aperta" to={deals}>
        <CountAmount count={block.open_pipeline.count} amount={block.open_pipeline.amount} />
      </Row>
      <Row label="In chiusura questo mese" to={deals}>
        <CountAmount count={block.closing_this_month.count} amount={block.closing_this_month.amount} />
      </Row>
      <Row label={`Fermi da più di ${block.stale_after_days} giorni`} to={deals}>
        <Count count={block.stale} tone="danger" />
      </Row>
      <Row label="Vinti nel mese" to={deals}>
        <CountAmount count={block.won_this_month.count} amount={block.won_this_month.amount} />
      </Row>
    </Card>
  )
}

/**
 * The Home's «Panoramica» (REB-1181): the four money figures on top (the same read and the
 * same component as the phone's), then three blocks: what waits for a person, what is ready
 * to invoice, the sales. Every figure is the server's string; a block or a row the space has
 * off, or the caller may not read, arrives `null` and is not drawn. Below 640 px the figures
 * are the Home's lead, above the tax dates (REB-1025: on the phone the figures come first), so
 * the tab does not draw them a second time.
 */
export function OverviewTab() {
  const overview = useHomeOverview()
  const data = overview.data
  const wide = useMediaQuery('(min-width: 640px)')
  return (
    <div className="space-y-6">
      {wide && (
        <section aria-label="Cassa oggi">
          <Figures row />
        </section>
      )}
      {overview.isError ? (
        <QueryErrorBanner error={overview.error} onRetry={() => void overview.refetch()} />
      ) : !data ? (
        <LoadingState />
      ) : (
        <>
          <div className="grid gap-4 lg:grid-cols-3 lg:items-start">
            {data.to_do && <ToDo block={data.to_do} />}
            {data.to_invoice && <ToInvoice block={data.to_invoice} />}
            {data.sales && <Sales block={data.sales} />}
          </div>
          <Freshness calculatedAt={data.calculated_at} onRefresh={() => void overview.refetch()} />
        </>
      )}
    </div>
  )
}
