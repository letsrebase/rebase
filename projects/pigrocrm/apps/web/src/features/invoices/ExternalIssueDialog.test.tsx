import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { toast } from '@rebase/ui/sonner'
import { api } from '@/lib/api'
import { toIsoDate } from '@/lib/dates'
import { ExternalIssueDialog } from './ExternalIssueDialog'
import type { Invoice } from './queries'

vi.mock('@/lib/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/api')>()
  return {
    ...actual,
    api: { GET: vi.fn(), POST: vi.fn(), PUT: vi.fn(), PATCH: vi.fn(), DELETE: vi.fn() },
  }
})
vi.mock('@rebase/ui/sonner', () => ({
  toast: { error: vi.fn(), success: vi.fn(), warning: vi.fn() },
}))
const upload = vi.hoisted(() => ({ mutateAsync: vi.fn() }))
vi.mock('@/features/documents/queries', () => ({
  useUploadVersion: () => upload,
}))

function ok(data: unknown) {
  return { data, response: new Response(null, { status: 200 }) } as never
}

function failed(error: unknown, status: number) {
  return { error, response: new Response(null, { status }) } as never
}

const PROFORMA = {
  id: 'pf-1',
  customer_id: 'cust-1',
  type: 'proforma',
  status: 'confirmed',
  due_date: '2026-12-31',
  expected_due_date: '2026-12-31',
} as unknown as Invoice
const ISSUED = { id: 'inv-9', type: 'invoice', status: 'issued', year: 2026, number: 3 } as Invoice
const REFUSED = failed(
  {
    type: 'about:blank',
    title: 'Conflict',
    status: 409,
    detail: 'il registro porta gia’ questo numero',
    code: 'conflict',
    instance: '/x',
  },
  409,
)

const DAY = 24 * 60 * 60 * 1000
const today = toIsoDate(new Date())
const daysAgo = (days: number) => toIsoDate(new Date(Date.now() - days * DAY))

function bodyOfLastPost() {
  const call = vi.mocked(api.POST).mock.calls.at(-1) as unknown as [
    string,
    { body: Record<string, unknown> },
  ]
  return { path: call[0], body: call[1].body }
}

function dialog(props: { open: boolean; onIssued: () => void; onOpenChange: () => void }) {
  return <ExternalIssueDialog invoice={PROFORMA} {...props} />
}

function mount(onIssued = vi.fn(), onOpenChange = vi.fn()) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = (open: boolean) => (
    <QueryClientProvider client={queryClient}>
      {dialog({ open, onIssued, onOpenChange })}
    </QueryClientProvider>
  )
  const view = render(wrapper(true))
  return { onIssued, onOpenChange, setOpen: (open: boolean) => view.rerender(wrapper(open)) }
}

beforeEach(() => {
  vi.mocked(api.POST).mockReset()
  upload.mutateAsync.mockReset()
  vi.mocked(toast.success).mockReset()
})

afterEach(() => {
  vi.restoreAllMocks()
})

describe('ExternalIssueDialog', () => {
  it('starts empty, even when the proforma has a due date, and says where an empty one comes from', () => {
    mount()

    expect(screen.getByLabelText('Numero')).toHaveValue('')
    expect(screen.getByLabelText('Scadenza')).toHaveValue('')
    expect(screen.getByLabelText('Trasmessa il')).toHaveValue('')
    expect(screen.getByLabelText('Data della fattura')).toHaveValue(today)
    expect(screen.getByText(/vale la scadenza della proforma/)).toBeInTheDocument()
    expect(screen.getByText(/dai termini del cliente a partire dalla data della fattura/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Segna come emessa' })).toBeDisabled()
  })

  it('does not send a due date nobody typed, so the server uses the proforma’s current one', async () => {
    vi.mocked(api.POST).mockResolvedValue(ok(ISSUED))
    mount()

    await userEvent.type(screen.getByLabelText('Numero'), '4')
    await userEvent.click(screen.getByRole('button', { name: 'Segna come emessa' }))

    await waitFor(() => expect(api.POST).toHaveBeenCalled())
    const { path, body } = bodyOfLastPost()
    expect(path).toBe('/api/invoices/{invoice_id}/external-issue')
    expect(body).toEqual({ number: 4, issue_date: today, pdf_source: null })
    expect(body).not.toHaveProperty('due_date')
  })

  it('sends the declared number and dates and hands the new invoice to the caller', async () => {
    vi.mocked(api.POST).mockResolvedValue(ok(ISSUED))
    const { onIssued, onOpenChange } = mount()
    const issued = daysAgo(3)
    const transmitted = daysAgo(2)

    await userEvent.type(screen.getByLabelText('Numero'), '3')
    fireEvent.change(screen.getByLabelText('Data della fattura'), { target: { value: issued } })
    fireEvent.change(screen.getByLabelText('Scadenza'), { target: { value: '2027-01-15' } })
    fireEvent.change(screen.getByLabelText('Trasmessa il'), { target: { value: transmitted } })
    await userEvent.click(screen.getByRole('button', { name: 'Segna come emessa' }))

    await waitFor(() => expect(onIssued).toHaveBeenCalledWith(ISSUED))
    expect(bodyOfLastPost().body).toEqual({
      number: 3,
      issue_date: issued,
      due_date: '2027-01-15',
      transmitted_externally_at: transmitted,
      pdf_source: null,
    })
    expect(toast.success).toHaveBeenCalledWith('Fattura 2026/3 registrata')
    expect(onOpenChange).toHaveBeenCalledWith(false)
  })

  it('files the issuer PDF as the customer’s document and names it, once, across a refusal', async () => {
    vi.mocked(api.POST)
      .mockResolvedValueOnce(ok({ id: 'doc-1' }))
      .mockResolvedValueOnce(REFUSED)
      .mockResolvedValueOnce(ok(ISSUED))
    upload.mutateAsync.mockResolvedValue(undefined)
    const { onIssued } = mount()
    const pdf = new File(['%PDF-1.4'], 'fattura-3.pdf', { type: 'application/pdf' })

    await userEvent.type(screen.getByLabelText('Numero'), '3')
    await userEvent.upload(screen.getByLabelText(/PDF della fattura/), pdf)
    await userEvent.click(screen.getByRole('button', { name: 'Segna come emessa' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('il registro porta gia’ questo numero')
    expect(onIssued).not.toHaveBeenCalled()
    expect(vi.mocked(api.POST).mock.calls[0]?.[0]).toBe('/api/documents')
    expect(upload.mutateAsync).toHaveBeenCalledWith({ documentId: 'doc-1', file: pdf })

    await userEvent.click(screen.getByRole('button', { name: 'Segna come emessa' }))

    await waitFor(() => expect(onIssued).toHaveBeenCalledWith(ISSUED))
    // The refused press filed the PDF; the retry names that document and files nothing new.
    expect(vi.mocked(api.POST)).toHaveBeenCalledTimes(3)
    expect(upload.mutateAsync).toHaveBeenCalledTimes(1)
    expect(bodyOfLastPost().body.pdf_source).toEqual({ document_id: 'doc-1' })
  })

  it('reuses the document a failed upload left, instead of filing a second one', async () => {
    vi.mocked(api.POST).mockResolvedValueOnce(ok({ id: 'doc-1' })).mockResolvedValueOnce(ok(ISSUED))
    upload.mutateAsync.mockRejectedValueOnce(new Error('rete')).mockResolvedValueOnce(undefined)
    const { onIssued } = mount()
    const pdf = new File(['%PDF-1.4'], 'fattura-3.pdf', { type: 'application/pdf' })

    await userEvent.type(screen.getByLabelText('Numero'), '3')
    await userEvent.upload(screen.getByLabelText(/PDF della fattura/), pdf)
    await userEvent.click(screen.getByRole('button', { name: 'Segna come emessa' }))
    expect(await screen.findByRole('alert')).toBeInTheDocument()
    expect(onIssued).not.toHaveBeenCalled()

    await userEvent.click(screen.getByRole('button', { name: 'Segna come emessa' }))

    await waitFor(() => expect(onIssued).toHaveBeenCalledWith(ISSUED))
    const documents = vi.mocked(api.POST).mock.calls.filter((call) => String(call[0]) === '/api/documents')
    expect(documents).toHaveLength(1)
    expect(upload.mutateAsync).toHaveBeenCalledTimes(2)
    expect(upload.mutateAsync).toHaveBeenLastCalledWith({ documentId: 'doc-1', file: pdf })
    expect(bodyOfLastPost().body.pdf_source).toEqual({ document_id: 'doc-1' })
  })

  it('refuses a file that is not a PDF before anything is filed', async () => {
    mount()

    await userEvent.upload(
      screen.getByLabelText(/PDF della fattura/),
      new File(['x'], 'fattura.png', { type: 'image/png' }),
      { applyAccept: false },
    )

    expect(screen.getByRole('alert')).toHaveTextContent('Serve il PDF')
    expect(api.POST).not.toHaveBeenCalled()
  })

  it('does not file the PDF for a number or a date the server would refuse', async () => {
    mount()
    const pdf = new File(['%PDF-1.4'], 'fattura.pdf', { type: 'application/pdf' })
    await userEvent.upload(screen.getByLabelText(/PDF della fattura/), pdf)
    const submit = screen.getByRole('button', { name: 'Segna come emessa' })

    await userEvent.type(screen.getByLabelText('Numero'), '10000')
    expect(submit).toBeDisabled()
    expect(screen.getByText('Il numero va da 1 a 9999.')).toBeInTheDocument()

    await userEvent.clear(screen.getByLabelText('Numero'))
    await userEvent.type(screen.getByLabelText('Numero'), '4')
    expect(submit).toBeEnabled()
    fireEvent.change(screen.getByLabelText('Trasmessa il'), { target: { value: daysAgo(-2) } })
    expect(submit).toBeDisabled()

    expect(api.POST).not.toHaveBeenCalled()
    expect(upload.mutateAsync).not.toHaveBeenCalled()
  })

  it('opens empty again after it was closed with a half-filled form', async () => {
    vi.mocked(api.POST).mockResolvedValue(REFUSED)
    const { setOpen } = mount()
    await userEvent.type(screen.getByLabelText('Numero'), '4')
    await userEvent.upload(
      screen.getByLabelText(/PDF della fattura/),
      new File(['x'], 'fattura.png', { type: 'image/png' }),
      { applyAccept: false },
    )
    await userEvent.click(screen.getByRole('button', { name: 'Segna come emessa' }))
    expect(await screen.findAllByRole('alert')).not.toHaveLength(0)

    setOpen(false)
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
    setOpen(true)

    expect(await screen.findByLabelText('Numero')).toHaveValue('')
    expect(screen.queryByRole('alert')).toBeNull()
    expect(screen.getByLabelText('Data della fattura')).toHaveValue(today)
  })
})
