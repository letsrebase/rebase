import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { api } from '@/lib/api'
import { LegalEntityContext, type LegalEntityValue } from '@/lib/legalEntity'
import type { ModuleKey } from '@/lib/modules'
import { seedModules } from '@/lib/modules.testing'
import { ContractForm } from './ContractForm'
import type { Contract } from './queries'

vi.mock('@/lib/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/api')>()
  return { ...actual, api: { GET: vi.fn(), POST: vi.fn(), PATCH: vi.fn() } }
})
vi.mock('@rebase/ui/sonner', () => ({ toast: { error: vi.fn(), success: vi.fn() } }))

function ok(data: unknown) {
  return Promise.resolve({ data, response: new Response(null, { status: 200 }) }) as never
}
function failed(error: unknown, status: number) {
  return Promise.resolve({ error, response: new Response(null, { status }) }) as never
}

const CONTRACT = {
  id: 'c1',
  customer_id: 'cust-1',
  legal_entity_id: 'a1',
  title: 'Sviluppo piattaforma',
  start: '2026-01-01',
  end: '2026-12-31',
  renewal_type: 'none',
  renewal_notice_days: null,
  termination_notice_days: 30,
  payment_days: null,
  payment_end_of_month: null,
  billing_cadence: 'monthly',
  currency: 'EUR',
  requires_prior_approval: false,
  applies_social_charge: false,
  customer_share_cap: '50.00',
  expense_policy: { kind: 'not_reimbursable' },
  status: 'active',
  previous_contract_id: null,
  deal_id: null,
  note: null,
  custom_fields: {},
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
} as Contract

function renderForm(props: Partial<React.ComponentProps<typeof ContractForm>> = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <ContractForm open onOpenChange={vi.fn()} {...props} />
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  vi.mocked(api.GET).mockReset()
  vi.mocked(api.POST).mockReset()
  vi.mocked(api.PATCH).mockReset()
  vi.mocked(api.GET).mockImplementation((() =>
    ok({ entity_type: 'contract', native_fields: [], custom_fields: [] })) as never)
})

describe('ContractForm, the cap on the customer’s share', () => {
  it('says what the cap is for, and is blank on a new contract', async () => {
    renderForm({ customerId: 'cust-1' })

    const box = await screen.findByLabelText('Tetto sulla quota del cliente (%)')
    expect(box).toHaveValue('')
    expect(
      screen.getByText(/La quota del cliente sui ricavi fatturati dell’azienda che non deve raggiungere/),
    ).toBeInTheDocument()
  })

  it('creates a contract with the typed cap', async () => {
    vi.mocked(api.POST).mockImplementation((() => ok({ ...CONTRACT, id: 'new' })) as never)
    renderForm({ customerId: 'cust-1' })

    await userEvent.type(await screen.findByLabelText('Titolo'), 'Manutenzione')
    await userEvent.type(screen.getByLabelText('Inizio'), '2026-11-01')
    await userEvent.type(screen.getByLabelText('Tetto sulla quota del cliente (%)'), '50')
    await userEvent.click(screen.getByRole('button', { name: 'Salva' }))

    expect(api.POST).toHaveBeenCalledWith(
      '/api/contracts',
      expect.objectContaining({
        body: expect.objectContaining({
          customer_id: 'cust-1',
          title: 'Manutenzione',
          customer_share_cap: '50',
        }),
      }),
    )
  })

  it('clears the stored cap with null when the box is emptied on edit', async () => {
    vi.mocked(api.PATCH).mockImplementation((() => ok({ ...CONTRACT, customer_share_cap: null })) as never)
    renderForm({ contract: CONTRACT })

    const box = await screen.findByLabelText('Tetto sulla quota del cliente (%)')
    expect(box).toHaveValue('50.00')
    await userEvent.clear(box)
    await userEvent.click(screen.getByRole('button', { name: 'Salva' }))

    expect(api.PATCH).toHaveBeenCalledWith(
      '/api/contracts/{contract_id}',
      expect.objectContaining({
        params: { path: { contract_id: 'c1' } },
        body: { customer_share_cap: null },
      }),
    )
  })

  it('shows the API’s refusal under the cap field and keeps the dialog open', async () => {
    vi.mocked(api.PATCH).mockImplementation((() =>
      failed(
        {
          type: 'about:blank',
          title: 'Unprocessable',
          status: 422,
          code: 'validation_failed',
          field: 'customer_share_cap',
          detail: 'tetto_quota_cliente: deve essere maggiore di 0 e minore di 100',
        },
        422,
      )) as never)
    renderForm({ contract: CONTRACT })

    const box = await screen.findByLabelText('Tetto sulla quota del cliente (%)')
    await userEvent.clear(box)
    await userEvent.type(box, '100')
    await userEvent.click(screen.getByRole('button', { name: 'Salva' }))

    const message = await screen.findByText(/deve essere maggiore di 0 e minore di 100/)
    expect(message).toBeInTheDocument()
    expect(box).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })
})

describe('ContractForm, the lines that follow the space (REB-1179, REB-1180)', () => {
  const entity = (social_security_surcharge: boolean) =>
    ({ id: 'a1', name: 'Studio', is_default: true, active: true, social_security_surcharge }) as never

  function renderWith(opts: { surcharge: boolean; off?: ModuleKey[]; contract?: Contract }) {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    seedModules(client, opts.off ?? [])
    const record = entity(opts.surcharge)
    const value: LegalEntityValue = {
      legal_entities: [record],
      selected: null,
      select: () => {},
      several: false,
      scoped: false,
      pinned: false,
      loaded: true,
      byId: (id) => (id === 'a1' ? record : undefined),
    }
    return render(
      <QueryClientProvider client={client}>
        <LegalEntityContext value={value}>
          <ContractForm open onOpenChange={vi.fn()} customerId="cust-1" contract={opts.contract} />
        </LegalEntityContext>
      </QueryClientProvider>,
    )
  }

  it('offers the INPS surcharge only where the legal entity’s regime charges it', async () => {
    const { unmount } = renderWith({ surcharge: true })
    expect(await screen.findByLabelText('Applica la rivalsa INPS in fattura')).toBeInTheDocument()
    unmount()

    renderWith({ surcharge: false })
    await screen.findByLabelText('Titolo')
    expect(screen.queryByLabelText('Applica la rivalsa INPS in fattura')).toBeNull()
  })

  it('reads the regime of the customer’s legal entity on a new contract, not the default’s', async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    seedModules(client, [])
    const standing = entity(false)
    const flat = { id: 'b2', name: 'Ditta', is_default: false, active: true, social_security_surcharge: true } as never
    vi.mocked(api.GET).mockImplementation(((path: string) =>
      path === '/api/organizations/{organization_id}'
        ? ok({ id: 'cust-1', legal_entity_id: 'b2' })
        : ok(null)) as never)
    const value: LegalEntityValue = {
      legal_entities: [standing, flat],
      selected: null,
      select: () => {},
      several: true,
      scoped: false,
      pinned: false,
      loaded: true,
      byId: (id) => (id === 'a1' ? standing : id === 'b2' ? flat : undefined),
    }
    render(
      <QueryClientProvider client={client}>
        <LegalEntityContext value={value}>
          <ContractForm open onOpenChange={vi.fn()} customerId="cust-1" />
        </LegalEntityContext>
      </QueryClientProvider>,
    )
    expect(await screen.findByLabelText('Applica la rivalsa INPS in fattura')).toBeInTheDocument()
  })

  it('keeps the surcharge box on a contract that already stores it', async () => {
    renderWith({ surcharge: false, contract: { ...CONTRACT, applies_social_charge: true } })
    expect(await screen.findByLabelText('Applica la rivalsa INPS in fattura')).toBeChecked()
  })

  it('asks for the client’s prior approval only with days on', async () => {
    const { unmount } = renderWith({ surcharge: false })
    expect(
      await screen.findByLabelText('Richiede l’approvazione preventiva del cliente'),
    ).toBeInTheDocument()
    unmount()

    renderWith({ surcharge: false, off: ['days'] })
    await screen.findByLabelText('Titolo')
    expect(screen.queryByLabelText('Richiede l’approvazione preventiva del cliente')).toBeNull()
  })
})
