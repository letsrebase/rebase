import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReactElement } from 'react'
import { toast } from '@rebase/ui/sonner'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { LegalEntityContext, type LegalEntityRecord, type LegalEntityValue } from '@/lib/legalEntity'
import { api } from '@/lib/api'
import { NewProformaButton } from './NewProformaDialog'

const navigate = vi.fn()

vi.mock('@tanstack/react-router', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@tanstack/react-router')>()
  return { ...actual, useNavigate: () => navigate }
})

// The house pattern (features/invoices/InvoiceActions.test.tsx): the client's methods
// are replaced, `unwrap`/`toProblem` are the real ones -- what is under test is this
// dialog's handling of what a real API answer produces, not a reimplementation of it.
vi.mock('@/lib/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/api')>()
  return { ...actual, api: { GET: vi.fn(), POST: vi.fn(), PUT: vi.fn(), PATCH: vi.fn() } }
})
vi.mock('@rebase/ui/sonner', () => ({ toast: { error: vi.fn(), success: vi.fn(), warning: vi.fn() } }))

// REB-294: the button renders nothing unless the table says the role may create an
// invoice; the dialog's own flow is what this suite tests, so its actor is a writer.
vi.mock('@/lib/auth', () => ({ useCan: () => true }))

function ok(data: unknown) {
  return Promise.resolve({ data, response: new Response(null, { status: 200 }) }) as never
}

function failed(error: unknown, status: number) {
  return Promise.resolve({ error, response: new Response(null, { status }) }) as never
}

const ORGANIZATIONS = [
  { id: 'cust-1', legal_name: 'ACME Srl', legal_entity_id: 'a1' },
  { id: 'cust-2', legal_name: 'Beta Snc', legal_entity_id: 'a2' },
]

// `customer_legal_name` is on the wire shape (`DealRead`, denormalised there on
// purpose), which is what lets the deal-fixed dialog name the customer without asking
// for it.
const DEALS = [
  { id: 'deal-1', name: 'Sito vetrina', customer_id: 'cust-1', customer_legal_name: 'ACME Srl', legal_entity_id: 'a2' },
  { id: 'deal-2', name: 'App interna', customer_id: 'cust-1', customer_legal_name: 'ACME Srl', legal_entity_id: 'a1' },
]

/** Every GET this dialog can make, answered by path. `useDeals` walks a cursor, so its
 *  page has to carry an explicit `next_cursor: null` or it would loop. */
function mockGets() {
  vi.mocked(api.GET).mockImplementation(((path: string) => {
    if (path === '/api/organizations') return ok({ items: ORGANIZATIONS, next_cursor: null })
    if (path === '/api/deals') return ok({ items: DEALS, next_cursor: null })
    // The two single-record reads the *fixed* variants make, to name in words what the
    // pickers would otherwise have offered as a choice. Both are cache hits in the app
    // -- the page that opened the dialog has already read them.
    if (path === '/api/organizations/{organization_id}') return ok(ORGANIZATIONS[0])
    if (path === '/api/deals/{deal_id}') return ok(DEALS[0])
    return ok({ items: [], next_cursor: null })
  }) as never)
}

/** The day the dialog opens on, so the proforma's default date is a known string.
 *  Only `Date` is faked: `userEvent` waits on real timers. */
const TODAY = '2026-09-09'

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] })
  vi.setSystemTime(new Date(2026, 8, 9))
  vi.mocked(api.GET).mockReset()
  vi.mocked(api.POST).mockReset()
  vi.mocked(toast.success).mockReset()
  navigate.mockReset()
  legal_entities = undefined
  mockGets()
})

afterEach(() => {
  vi.useRealTimers()
})

/** The legal entities the dialog runs under: none means the context's default, a one-legal-entity
 *  space; a test about «Emessa da» sets two before opening. */
let legal_entities: LegalEntityValue | undefined

function renderWithClient(ui: ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      {legal_entities ? <LegalEntityContext value={legal_entities}>{ui}</LegalEntityContext> : ui}
    </QueryClientProvider>,
  )
}

type ButtonProps = Parameters<typeof NewProformaButton>[0]

async function open(props: ButtonProps = {}) {
  renderWithClient(<NewProformaButton {...props} />)
  await userEvent.click(screen.getByRole('button', { name: 'Nuova fattura' }))
  // Radix opens the dialog content into a portal, so the trigger's click resolving does
  // not itself guarantee the content has mounted: wait for the dialog here so every
  // caller's own synchronous `getByLabelText`/`getByRole` right after `open` stays safe
  // (the same shape REB-405 fixed for a dropdown menu's own portal content, and the
  // reason several files failed once each on a loaded full `pnpm --filter web test`
  // run without it).
  await screen.findByRole('dialog')
}

async function chooseOrganization(name: string) {
  // The customer picker is a search: its matches are buttons under the box.
  await userEvent.click(await screen.findByRole('button', { name }))
}

function body(): Record<string, unknown> {
  const [first] = vi.mocked(api.POST).mock.calls
  if (!first) throw new Error('POST /api/invoices was never called')
  return (first[1] as { body: Record<string, unknown> }).body
}

/** A native date input takes its value through `change`, never through typing: the
 *  browser owns the picker, and `userEvent.type` would spell digits into it. */
function setDate(label: string | RegExp, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } })
}

/** The shortest complete form, so a test about one field is not mostly about the rest. */
async function fillMinimum() {
  await chooseOrganization('ACME Srl')
  await userEvent.type(screen.getByLabelText(/^Causale/), 'Consulenza agosto')
  await userEvent.type(screen.getByLabelText('Descrizione riga 1'), 'Analisi')
  await userEvent.type(screen.getByLabelText('Prezzo unitario riga 1'), '150.00')
}

describe('NewProformaButton', () => {
  it('opens a dialog that says what it will create', async () => {
    await open()

    // The button carries the word the owner asked for ("Nuova fattura", on the Fatture
    // page); the dialog is where it says a *proforma* is what comes out, since the
    // number is only assigned at emission.
    expect(await screen.findByRole('dialog')).toHaveTextContent('Nuova proforma')
    expect(screen.getByLabelText(/^Causale/)).toBeInTheDocument()
  })

  it('starts with exactly one line, quantity 1', async () => {
    await open()

    expect(screen.getByLabelText('Quantità riga 1')).toHaveValue('1')
    expect(screen.queryByLabelText('Quantità riga 2')).not.toBeInTheDocument()
  })

  it('refuses to post without a customer', async () => {
    await open()
    await userEvent.type(screen.getByLabelText(/^Causale/), 'Consulenza settembre')
    await userEvent.type(screen.getByLabelText('Descrizione riga 1'), 'Analisi')
    await userEvent.type(screen.getByLabelText('Prezzo unitario riga 1'), '150.00')
    await userEvent.click(screen.getByRole('button', { name: 'Crea proforma' }))

    expect(screen.getByText('Scegli il cliente da fatturare.')).toBeInTheDocument()
    expect(api.POST).not.toHaveBeenCalled()
  })

  it('refuses to post without a causale', async () => {
    await open()
    await chooseOrganization('ACME Srl')
    await userEvent.type(screen.getByLabelText('Descrizione riga 1'), 'Analisi')
    await userEvent.type(screen.getByLabelText('Prezzo unitario riga 1'), '150.00')
    await userEvent.click(screen.getByRole('button', { name: 'Crea proforma' }))

    expect(screen.getByText('La causale è obbligatoria.')).toBeInTheDocument()
    expect(api.POST).not.toHaveBeenCalled()
  })

  it('refuses to post a document with no priced line', async () => {
    // A proforma with no lines is a zero-total document, and the owner would only
    // discover it on the detail page. The API accepts it (`lines` defaults to empty);
    // this form does not offer it.
    await open()
    await chooseOrganization('ACME Srl')
    await userEvent.type(screen.getByLabelText(/^Causale/), 'Consulenza settembre')
    await userEvent.click(screen.getByRole('button', { name: 'Crea proforma' }))

    expect(
      screen.getByText('Serve almeno una riga con descrizione e prezzo unitario.'),
    ).toBeInTheDocument()
    expect(api.POST).not.toHaveBeenCalled()
  })

  it('creates the proforma and goes to it, so it can be confirmed and issued', async () => {
    vi.mocked(api.POST).mockReturnValue(ok({ id: 'inv-9', type: 'proforma', status: 'draft' }))
    await open()
    await chooseOrganization('ACME Srl')
    await userEvent.type(screen.getByLabelText(/^Causale/), 'Consulenza settembre')
    await userEvent.type(screen.getByLabelText('Descrizione riga 1'), 'Analisi')
    await userEvent.clear(screen.getByLabelText('Quantità riga 1'))
    await userEvent.type(screen.getByLabelText('Quantità riga 1'), '2')
    await userEvent.type(screen.getByLabelText('Prezzo unitario riga 1'), '150.00')
    await userEvent.click(screen.getByRole('button', { name: 'Crea proforma' }))

    expect(body()).toEqual({
      customer_id: 'cust-1',
      type: 'proforma',
      memo: 'Consulenza settembre',
      issue_date: TODAY,
      lines: [{ description: 'Analisi', quantity: '2', unit_price: '150.00' }],
    })
    expect(navigate).toHaveBeenCalledWith({
      to: '/app/invoices/$invoiceId',
      params: { invoiceId: 'inv-9' },
    })
    expect(toast.success).toHaveBeenCalled()
  })

  it('sends the chosen deal, and offers only that customer’s deals', async () => {
    vi.mocked(api.POST).mockReturnValue(ok({ id: 'inv-9' }))
    await open()
    await chooseOrganization('ACME Srl')

    // The deal picker asks the API for that customer's deals rather than filtering a
    // full list in the browser: `DealListQuery` has `customer_id`, and the repository
    // is the only thing that can see a deal this page never fetched.
    await userEvent.click(screen.getByLabelText(/^Deal/))
    await userEvent.click(await screen.findByRole('option', { name: 'App interna · ACME Srl' }))
    expect(api.GET).toHaveBeenCalledWith(
      '/api/deals',
      expect.objectContaining({
        params: expect.objectContaining({
          query: expect.objectContaining({ customer_id: 'cust-1' }),
        }),
      }),
    )

    await userEvent.type(screen.getByLabelText(/^Causale/), 'Sprint 3')
    await userEvent.type(screen.getByLabelText('Descrizione riga 1'), 'Sviluppo')
    await userEvent.type(screen.getByLabelText('Prezzo unitario riga 1'), '80')
    await userEvent.click(screen.getByRole('button', { name: 'Crea proforma' }))

    expect(body()).toMatchObject({ customer_id: 'cust-1', deal_id: 'deal-2' })
  })

  it('adds and removes lines, and previews the imponibile as it goes', async () => {
    await open()
    await userEvent.type(screen.getByLabelText('Descrizione riga 1'), 'Analisi')
    await userEvent.type(screen.getByLabelText('Prezzo unitario riga 1'), '150.00')
    await userEvent.click(screen.getByRole('button', { name: 'Aggiungi riga' }))
    await userEvent.type(screen.getByLabelText('Descrizione riga 2'), 'Sviluppo')
    await userEvent.type(screen.getByLabelText('Prezzo unitario riga 2'), '99.90')

    expect(screen.getByText(/249,90/)).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Rimuovi riga 2' }))
    expect(screen.queryByLabelText('Descrizione riga 2')).not.toBeInTheDocument()
    expect(screen.getByText(/150,00/)).toBeInTheDocument()
  })

  it('shows the API’s own refusal instead of a generic failure', async () => {
    vi.mocked(api.POST).mockReturnValue(
      failed(
        {
          type: 'https://pigrocrm.dev/errors/conflict',
          title: 'Conflitto',
          status: 409,
          detail: 'il deal non appartiene a questo cliente',
          code: 'conflict',
        },
        409,
      ),
    )
    await open()
    await chooseOrganization('ACME Srl')
    await userEvent.type(screen.getByLabelText(/^Causale/), 'Consulenza')
    await userEvent.type(screen.getByLabelText('Descrizione riga 1'), 'Analisi')
    await userEvent.type(screen.getByLabelText('Prezzo unitario riga 1'), '150')
    await userEvent.click(screen.getByRole('button', { name: 'Crea proforma' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'il deal non appartiene a questo cliente',
    )
    expect(navigate).not.toHaveBeenCalled()
  })
})

/**
 * The proforma's own date (ORB-63) and the accrual period (ORB-61). The date is proposed
 * and always sent; the period is sent only when both ends are given, and the two checks
 * the server would answer 422 to are made here first, next to the inputs.
 */
describe('NewProformaButton, the dates', () => {
  it('proposes today as the proforma’s date, from local date parts', async () => {
    await open()

    expect(screen.getByLabelText(/^Data/)).toHaveValue(TODAY)
    expect(screen.getByLabelText('Competenza dal')).toHaveValue('')
    expect(screen.getByLabelText('Competenza al')).toHaveValue('')
  })

  it('sends the date the owner chose instead of today', async () => {
    vi.mocked(api.POST).mockReturnValue(ok({ id: 'inv-9' }))
    await open()
    await fillMinimum()
    setDate(/^Data/, '2026-08-31')
    await userEvent.click(screen.getByRole('button', { name: 'Crea proforma' }))

    expect(body()).toMatchObject({ issue_date: '2026-08-31' })
  })

  it('refuses to post without a date', async () => {
    await open()
    await fillMinimum()
    setDate(/^Data/, '')
    await userEvent.click(screen.getByRole('button', { name: 'Crea proforma' }))

    expect(screen.getByText('La proforma ha bisogno di una data.')).toBeInTheDocument()
    expect(api.POST).not.toHaveBeenCalled()
  })

  it('sends the accrual period when both ends are given', async () => {
    vi.mocked(api.POST).mockReturnValue(ok({ id: 'inv-9' }))
    await open()
    await fillMinimum()
    setDate('Competenza dal', '2026-08-01')
    setDate('Competenza al', '2026-08-31')
    await userEvent.click(screen.getByRole('button', { name: 'Crea proforma' }))

    expect(body()).toMatchObject({ accrual_from: '2026-08-01', accrual_to: '2026-08-31' })
  })

  it('leaves the period out of the body when neither end is given', async () => {
    // An omitted optional key on a create is the server's own default, which is what
    // "the owner did not say" means here.
    vi.mocked(api.POST).mockReturnValue(ok({ id: 'inv-9' }))
    await open()
    await fillMinimum()
    await userEvent.click(screen.getByRole('button', { name: 'Crea proforma' }))

    expect(body()).not.toHaveProperty('accrual_from')
    expect(body()).not.toHaveProperty('accrual_to')
  })

  it('refuses a period with only one end, before asking', async () => {
    await open()
    await fillMinimum()
    setDate('Competenza dal', '2026-08-01')
    await userEvent.click(screen.getByRole('button', { name: 'Crea proforma' }))

    expect(
      screen.getByText('Il periodo di competenza richiede sia l’inizio sia la fine.'),
    ).toBeInTheDocument()
    expect(api.POST).not.toHaveBeenCalled()
  })

  it('refuses a period that ends before it starts', async () => {
    await open()
    await fillMinimum()
    setDate('Competenza dal', '2026-09-01')
    setDate('Competenza al', '2026-08-01')
    await userEvent.click(screen.getByRole('button', { name: 'Crea proforma' }))

    expect(
      screen.getByText('La fine del periodo di competenza non può precedere l’inizio.'),
    ).toBeInTheDocument()
    expect(api.POST).not.toHaveBeenCalled()
  })
})

/**
 * The same dialog opened from a customer's Fatture tab or from a deal's header, where
 * the answer to «per chi?» is already on screen. What is fixed is shown as text rather
 * than as a disabled control: a select nobody can use still reads as a decision left to
 * make, and the id travels in the body either way.
 */
describe('NewProformaButton, opened from a record that already answers the question', () => {
  it('does not ask for the customer when it already knows one, and sends it anyway', async () => {
    vi.mocked(api.POST).mockReturnValue(ok({ id: 'inv-9' }))
    await open({ customerId: 'cust-1' })

    expect(await screen.findByRole('dialog')).toBeInTheDocument()
    expect(screen.queryByLabelText(/^Cliente/)).not.toBeInTheDocument()
    expect(await screen.findByText('ACME Srl')).toBeInTheDocument()

    await userEvent.type(screen.getByLabelText(/^Causale/), 'Consulenza settembre')
    await userEvent.type(screen.getByLabelText('Descrizione riga 1'), 'Analisi')
    await userEvent.type(screen.getByLabelText('Prezzo unitario riga 1'), '150.00')
    await userEvent.click(screen.getByRole('button', { name: 'Crea proforma' }))

    expect(body()).toMatchObject({ customer_id: 'cust-1' })
    expect(body()).not.toHaveProperty('deal_id')
  })

  it('still offers that customer’s deals when only the customer is fixed', async () => {
    vi.mocked(api.POST).mockReturnValue(ok({ id: 'inv-9' }))
    await open({ customerId: 'cust-1' })

    // The combination the customer's Fatture tab ships: the customer is settled, the
    // deal is not, and the list is still the server-filtered one.
    await userEvent.click(await screen.findByLabelText(/^Deal/))
    await userEvent.click(await screen.findByRole('option', { name: 'App interna · ACME Srl' }))
    expect(api.GET).toHaveBeenCalledWith(
      '/api/deals',
      expect.objectContaining({
        params: expect.objectContaining({
          query: expect.objectContaining({ customer_id: 'cust-1' }),
        }),
      }),
    )

    await userEvent.type(screen.getByLabelText(/^Causale/), 'Sprint 3')
    await userEvent.type(screen.getByLabelText('Descrizione riga 1'), 'Sviluppo')
    await userEvent.type(screen.getByLabelText('Prezzo unitario riga 1'), '80')
    await userEvent.click(screen.getByRole('button', { name: 'Crea proforma' }))

    expect(body()).toMatchObject({ customer_id: 'cust-1', deal_id: 'deal-2' })
  })

  it('names the customer from the deal it was opened from, without asking for it', async () => {
    await open({
      customerId: 'cust-1',
      dealId: 'deal-1',
      prefill: { description: 'Sito vetrina', amount: '4500.00' },
    })

    // `DealRead.customer_legal_name` carries the name, and the deal page has
    // already read the deal -- so the dialog opens with both parties named and never
    // touches `/api/organizations/{organization_id}`, which from that page would be a cold read
    // behind a «…» placeholder.
    expect(await screen.findByText('ACME Srl')).toBeInTheDocument()
    expect(api.GET).not.toHaveBeenCalledWith('/api/organizations/{organization_id}', expect.anything())
  })

  it('fixes the deal too, and starts from the deal’s own name and expected value', async () => {
    vi.mocked(api.POST).mockReturnValue(ok({ id: 'inv-9' }))
    await open({
      customerId: 'cust-1',
      dealId: 'deal-1',
      prefill: { description: 'Sito vetrina', amount: '4500.00' },
    })

    expect(await screen.findByRole('dialog')).toBeInTheDocument()
    expect(screen.queryByLabelText(/^Deal/)).not.toBeInTheDocument()
    expect(screen.getByLabelText('Descrizione riga 1')).toHaveValue('Sito vetrina')
    expect(screen.getByLabelText('Quantità riga 1')).toHaveValue('1')
    expect(screen.getByLabelText('Prezzo unitario riga 1')).toHaveValue('4500.00')

    await userEvent.type(screen.getByLabelText(/^Causale/), 'Acconto')
    await userEvent.click(screen.getByRole('button', { name: 'Crea proforma' }))

    expect(body()).toEqual({
      customer_id: 'cust-1',
      deal_id: 'deal-1',
      type: 'proforma',
      memo: 'Acconto',
      issue_date: TODAY,
      lines: [{ description: 'Sito vetrina', quantity: '1', unit_price: '4500.00' }],
    })
  })

  it('leaves the pre-filled line editable, because a deal’s value is rarely the invoice’s', async () => {
    vi.mocked(api.POST).mockReturnValue(ok({ id: 'inv-9' }))
    await open({
      customerId: 'cust-1',
      dealId: 'deal-1',
      prefill: { description: 'Sito vetrina', amount: '4500.00' },
    })

    await userEvent.clear(screen.getByLabelText('Prezzo unitario riga 1'))
    await userEvent.type(screen.getByLabelText('Prezzo unitario riga 1'), '1500.00')
    await userEvent.type(screen.getByLabelText(/^Causale/), 'Primo acconto')
    await userEvent.click(screen.getByRole('button', { name: 'Crea proforma' }))

    expect(body()).toMatchObject({
      lines: [{ description: 'Sito vetrina', quantity: '1', unit_price: '1500.00' }],
    })
  })

  it('starts from an empty line when the deal carries no expected value', async () => {
    await open({
      customerId: 'cust-1',
      dealId: 'deal-1',
      prefill: { description: 'Sito vetrina', amount: '' },
    })

    expect(screen.getByLabelText('Descrizione riga 1')).toHaveValue('Sito vetrina')
    expect(screen.getByLabelText('Prezzo unitario riga 1')).toHaveValue('')
  })
})

describe('«Emessa da» (REB-626)', () => {
  const HUMANCRAFT = { id: 'a1', name: 'humancraft', active: true } as LegalEntityRecord
  const REBASE = { id: 'a2', name: 'rebase', active: true } as LegalEntityRecord

  function twoLegalEntities() {
    legal_entities = {
      legal_entities: [HUMANCRAFT, REBASE],
      selected: null,
      select: vi.fn(),
      several: true, scoped: false, pinned: false, loaded: true,
      byId: (id) => [HUMANCRAFT, REBASE].find((a) => a.id === id),
    }
  }

  it('names the customer\'s azienda once a customer is chosen, and the deal\'s once a deal is', async () => {
    twoLegalEntities()
    // `GET /api/organizations/{organization_id}` answers the first customer, whose azienda is
    // humancraft; the chosen deal below belongs to rebase, which then takes over.
    await open()
    expect(screen.queryByText('Emessa da')).not.toBeInTheDocument()
    await chooseOrganization('ACME Srl')
    expect(await screen.findByText('Emessa da')).toBeInTheDocument()
    expect(await screen.findByText('humancraft')).toBeInTheDocument()

    await userEvent.click(screen.getByLabelText(/^Deal/))
    await userEvent.click(await screen.findByRole('option', { name: 'Sito vetrina · ACME Srl' }))
    expect(await screen.findByText('rebase')).toBeInTheDocument()
  })

  it('says nothing in a one-legal-entity space', async () => {
    await open()
    await chooseOrganization('ACME Srl')
    expect(screen.queryByText('Emessa da')).not.toBeInTheDocument()
    expect(vi.mocked(api.GET)).not.toHaveBeenCalledWith('/api/organizations/{organization_id}', expect.anything())
  })
})
