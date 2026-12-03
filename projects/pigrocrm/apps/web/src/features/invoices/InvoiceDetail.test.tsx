import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { InvoiceDetail } from './InvoiceDetail'
import type { Invoice, InvoiceLine } from './queries'

// The route keeps this component mounted while only `invoiceId` changes (REB-694), so
// the test drives it the same way: one render, then `rerender` with the next id.
let current = 'inv-1'

vi.mock('@tanstack/react-router', () => ({
  useParams: () => ({ invoiceId: current }),
  useNavigate: () => vi.fn(),
}))
vi.mock('@/lib/auth', () => ({ useCan: () => true }))
vi.mock('@/lib/legalEntity', () => ({
  useLegalEntity: () => ({ several: false, byId: () => undefined }),
}))
// What the page wraps around the editors is not under test here.
vi.mock('@/components/EntityDetailLayout', () => ({
  EntityDetailLayout: ({ overview }: { overview: React.ReactNode }) => <div>{overview}</div>,
}))
vi.mock('@/features/tasks/EntityTask', () => ({ EntityTask: () => null }))
// The props the page hands the bar and the pane: what the live preview renders and what
// holds «Emetti» back (REB-1188). Recorded, not drawn.
const seen = vi.hoisted(() => ({
  unsaved: [] as unknown[],
  blocked: [] as unknown[],
}))
vi.mock('@/features/invoices/InvoiceActions', () => ({
  InvoiceActions: ({ unsaved }: { unsaved?: boolean }) => {
    seen.blocked.push(unsaved)
    return null
  },
}))
vi.mock('@/features/invoices/InvoicePdfPreview', () => ({
  InvoicePdfPreview: ({ unsaved }: { unsaved?: unknown }) => {
    seen.unsaved.push(unsaved)
    return null
  },
}))
vi.mock('@/features/invoices/InvoiceStateBadge', () => ({ InvoiceStateBadge: () => null }))
vi.mock('@/features/invoices/PurchaseOrderEditor', () => ({ PurchaseOrderEditor: () => null }))

function draftInvoice(id: string, due: string): Invoice {
  return {
    id,
    type: 'invoice',
    status: 'draft',
    issue_date: '2026-10-01',
    due_date: due,
    accrual_from: null,
    accrual_to: null,
    payment_status: 'unpaid',
    legal_entity_id: 'le-1',
    payment_date: null,
    transmitted_externally_at: null,
    cancelled_at: null,
    cancellation_reason: null,
    purchase_order_number: null,
    taxable_amount: '100.00',
    vat_amount: '0.00',
    stamp_duty: '0.00',
    total: '100.00',
  } as unknown as Invoice
}

function line(id: string, description: string): InvoiceLine {
  return {
    id,
    description,
    quantity: '1.000000',
    unit_of_measure: null,
    unit_price: '100.000000',
    discount_percentage: null,
    discount_amount: null,
    total_price: '100.00',
  } as unknown as InvoiceLine
}

const INVOICES: Record<string, Invoice> = {
  'inv-1': draftInvoice('inv-1', '2026-11-01'),
  'inv-2': draftInvoice('inv-2', '2026-12-15'),
  'inv-3': { ...draftInvoice('inv-3', '2026-12-15'), stamp_duty: '2.00' } as Invoice,
  // Its lines have not arrived yet: no entry in LINES below.
  'inv-4': draftInvoice('inv-4', '2026-12-15'),
}
const LINES: Record<string, InvoiceLine[]> = {
  'inv-1': [line('l-1', 'Consulenza ottobre')],
  'inv-2': [line('l-2', 'Consulenza novembre')],
  'inv-3': [line('l-3', 'Consulenza dicembre')],
}

vi.mock('@/features/invoices/queries', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/features/invoices/queries')>()
  return {
    ...actual,
    useInvoice: (id: string) => ({ data: INVOICES[id], isLoading: false, isError: false }),
    useInvoiceLines: (id: string) => ({ data: LINES[id], isError: false }),
  }
})

describe('InvoiceDetail', () => {
  it('starts both editors from the invoice now shown when the route moves to another one', () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    // A fresh element each time: React skips an identical one, and the id is read from the mock.
    const tree = () => (
      <QueryClientProvider client={client}>
        <InvoiceDetail />
      </QueryClientProvider>
    )
    const view = render(tree())
    expect(screen.getByLabelText('Scadenza')).toHaveValue('2026-11-01')
    expect(screen.getByLabelText('Descrizione')).toHaveValue('Consulenza ottobre')

    // A draft typed on the first invoice must not follow the person to the next one.
    fireEvent.change(screen.getByLabelText('Scadenza'), { target: { value: '2027-01-01' } })
    fireEvent.change(screen.getByLabelText('Descrizione'), { target: { value: 'Bozza non salvata' } })

    current = 'inv-2'
    view.rerender(tree())

    expect(screen.getByLabelText('Scadenza')).toHaveValue('2026-12-15')
    expect(screen.getByLabelText('Descrizione')).toHaveValue('Consulenza novembre')
  })

  it('draws the «Bollo» row only for an invoice that carries stamp duty (REB-1180)', () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const tree = () => (
      <QueryClientProvider client={client}>
        <InvoiceDetail />
      </QueryClientProvider>
    )
    current = 'inv-1'
    const view = render(tree())
    expect(screen.queryByText('Bollo')).toBeNull()

    current = 'inv-3'
    view.rerender(tree())
    expect(screen.getByText('Bollo')).toBeInTheDocument()
    current = 'inv-1'
  })

  it('hands the pane what is typed and not saved, and holds the bar back until it is', () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const tree = () => (
      <QueryClientProvider client={client}>
        <InvoiceDetail />
      </QueryClientProvider>
    )
    current = 'inv-1'
    const view = render(tree())
    expect(seen.unsaved.at(-1)).toEqual({})
    expect(seen.blocked.at(-1)).toBe(false)

    fireEvent.change(screen.getByLabelText('Descrizione'), { target: { value: 'Revisione' } })
    fireEvent.change(screen.getByLabelText('Scadenza'), { target: { value: '2027-01-01' } })
    expect(seen.unsaved.at(-1)).toEqual({
      due_date: '2027-01-01',
      lines: [
        {
          description: 'Revisione',
          quantity: '1.000000',
          unit_of_measure: null,
          unit_price: '100.000000',
          discount_percentage: null,
          discount_amount: null,
        },
      ],
    })
    expect(seen.blocked.at(-1)).toBe(true)

    // An edit undone by hand is no edit: the description goes back to what is stored.
    fireEvent.change(screen.getByLabelText('Descrizione'), { target: { value: 'Consulenza ottobre' } })
    expect(seen.unsaved.at(-1)).toEqual({ due_date: '2027-01-01' })

    // The next invoice starts from what it has stored, not from the last one's edits.
    current = 'inv-2'
    view.rerender(tree())
    expect(seen.unsaved.at(-1)).toEqual({})
    expect(seen.blocked.at(-1)).toBe(false)
    current = 'inv-1'
  })

  it('waits for the lines before drawing their editor, so it never starts empty', () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    current = 'inv-4'
    render(
      <QueryClientProvider client={client}>
        <InvoiceDetail />
      </QueryClientProvider>,
    )
    expect(screen.getByText('Caricamento delle righe…')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Salva righe' })).toBeNull()
    current = 'inv-1'
  })
})
