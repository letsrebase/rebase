import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { InvoicePdfPreview } from './InvoicePdfPreview'
import type { Invoice } from './queries'
import { fetchWithRefresh } from '@/lib/api'

vi.mock('@/lib/api', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/lib/api')>()
  return { ...actual, fetchWithRefresh: vi.fn() }
})
// «Rigenera documenti» is named only to a role that has it (REB-294), as on the bar.
const mockAuth = vi.hoisted(() => ({ may: true }))
vi.mock('@/lib/auth', () => ({ useCan: () => mockAuth.may }))

const ISSUED = {
  id: 'inv-1',
  type: 'invoice',
  status: 'issued',
  pdf_document_id: 'doc-9',
} as unknown as Invoice
const DRAFT = { id: 'inv-2', type: 'invoice', status: 'draft', pdf_document_id: null } as unknown as Invoice
const PROFORMA = { id: 'pf-1', type: 'proforma', status: 'confirmed', pdf_document_id: null } as unknown as Invoice
// A proforma that became a fattura can no longer change: its pane is the stored PDF.
const CONSUMED = { ...PROFORMA, status: 'consumed' } as Invoice

function wrap(children: ReactNode, client = new QueryClient({ defaultOptions: { queries: { retry: false } } })) {
  return render(<QueryClientProvider client={client}>{children}</QueryClientProvider>)
}

function pdfResponse() {
  // A string body: a jsdom `Blob` inside Node's `Response` has no `.stream()`.
  return new Response('%PDF-1.7', { status: 200, headers: { 'Content-Type': 'application/pdf' } })
}

beforeEach(() => {
  vi.mocked(fetchWithRefresh).mockReset()
  mockAuth.may = true
  // jsdom has neither: the browser turns a Blob into a URL its viewer can open.
  let n = 0
  URL.createObjectURL = vi.fn(() => `blob:pdf-${++n}`)
  URL.revokeObjectURL = vi.fn()
})

afterEach(() => {
  vi.restoreAllMocks()
})

describe('InvoicePdfPreview', () => {
  it('fetches the PDF through the authenticated path and shows it in a frame', async () => {
    vi.mocked(fetchWithRefresh).mockResolvedValue(pdfResponse())
    wrap(<InvoicePdfPreview invoice={ISSUED} />)
    const frame = await screen.findByTitle('Anteprima PDF fattura')
    expect(fetchWithRefresh).toHaveBeenCalledWith('/api/invoices/inv-1/pdf')
    expect(frame).toHaveAttribute('src', expect.stringMatching(/^blob:pdf-1#toolbar=0/))
  })

  it('revokes the blob URL when the page leaves', async () => {
    vi.mocked(fetchWithRefresh).mockResolvedValue(pdfResponse())
    const { unmount } = wrap(<InvoicePdfPreview invoice={ISSUED} />)
    await screen.findByTitle('Anteprima PDF fattura')
    unmount()
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:pdf-1')
  })

  it('makes a fresh URL from the cached bytes on a second mount, never the revoked one', async () => {
    // Back to the page within `staleTime`: the Blob comes from the cache with no
    // request, the URL is a new one, and the revoked one is not the frame's src.
    vi.mocked(fetchWithRefresh).mockResolvedValue(pdfResponse())
    // The app's own `staleTime` (src/lib/query.ts), not the test default of zero.
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 30_000 } } })
    const first = wrap(<InvoicePdfPreview invoice={ISSUED} />, client)
    await screen.findByTitle('Anteprima PDF fattura')
    first.unmount()
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:pdf-1')
    wrap(<InvoicePdfPreview invoice={ISSUED} />, client)
    const frame = await screen.findByTitle('Anteprima PDF fattura')
    expect(frame).toHaveAttribute('src', expect.stringMatching(/^blob:pdf-2#/))
    expect(fetchWithRefresh).toHaveBeenCalledTimes(1)
  })

  /**
   * REB-463: a `blob:` URL has the page's origin. `application/xml` is the one a writer
   * can really store on the invoice's document today (an XHTML root renders as a page);
   * `text/html` is refused all the same.
   */
  it.each([
    ['application/xml', '<html xmlns="http://www.w3.org/1999/xhtml"><script>parent.alert(1)</script></html>'],
    ['text/html', '<script>parent.alert(1)</script>'],
  ])('refuses to frame a %s body, and says so in Italian', async (type, body) => {
    vi.mocked(fetchWithRefresh).mockResolvedValue(
      new Response(body, { status: 200, headers: { 'Content-Type': type } }),
    )
    wrap(<InvoicePdfPreview invoice={ISSUED} />)
    await waitFor(() =>
      expect(
        screen.getByText(
          'Il file archiviato per questa fattura non è un PDF, quindi l’anteprima non lo mostra. «Rigenera documenti» genera di nuovo il PDF.',
        ),
      ).toBeInTheDocument(),
    )
    expect(screen.queryByTitle(/Anteprima PDF/)).not.toBeInTheDocument()
    expect(URL.createObjectURL).not.toHaveBeenCalled()
  })

  it('tells a readonly role which button fixes a file that is not a PDF, and that it cannot press it', async () => {
    mockAuth.may = false
    vi.mocked(fetchWithRefresh).mockResolvedValue(
      new Response('<note/>', { status: 200, headers: { 'Content-Type': 'application/xml' } }),
    )
    wrap(<InvoicePdfPreview invoice={ISSUED} />)
    await waitFor(() =>
      expect(
        screen.getByText(
          'Il file archiviato per questa fattura non è un PDF, quindi l’anteprima non lo mostra. Si genera di nuovo con «Rigenera documenti», che il tuo ruolo non può usare.',
        ),
      ).toBeInTheDocument(),
    )
  })

  it('names no button for a proforma whose file is not a PDF', async () => {
    vi.mocked(fetchWithRefresh).mockResolvedValue(
      new Response('<note/>', { status: 200, headers: { 'Content-Type': 'application/xml' } }),
    )
    wrap(<InvoicePdfPreview invoice={{ ...CONSUMED, pdf_document_id: 'doc-3' } as Invoice} />)
    await waitFor(() =>
      expect(
        screen.getByText('Il file archiviato per questa proforma non è un PDF, quindi l’anteprima non lo mostra.'),
      ).toBeInTheDocument(),
    )
    expect(URL.createObjectURL).not.toHaveBeenCalled()
  })

  it('still frames a PDF whose Content-Type carries a parameter', async () => {
    vi.mocked(fetchWithRefresh).mockResolvedValue(
      new Response('%PDF-1.7', {
        status: 200,
        headers: { 'Content-Type': 'application/pdf; name=fattura-2026-1.pdf' },
      }),
    )
    wrap(<InvoicePdfPreview invoice={ISSUED} />)
    const frame = await screen.findByTitle('Anteprima PDF fattura')
    expect(frame).toHaveAttribute('src', expect.stringMatching(/^blob:pdf-1#/))
  })

  it('asks the server for nothing when a consumed proforma has no PDF, and says so', () => {
    wrap(<InvoicePdfPreview invoice={CONSUMED} />)
    expect(screen.getByText('Nessun PDF archiviato per questa proforma.')).toBeInTheDocument()
    expect(fetchWithRefresh).not.toHaveBeenCalled()
  })

  it('does not send an imported invoice to a button it does not have', () => {
    const imported = { ...ISSUED, pdf_document_id: null, imported_from: 'external' } as Invoice
    wrap(<InvoicePdfPreview invoice={imported} />)
    expect(screen.getByText(/PDF originale non è archiviato/)).toBeInTheDocument()
    expect(fetchWithRefresh).not.toHaveBeenCalled()
  })

  it('shows the server refusal instead of an empty frame', async () => {
    vi.mocked(fetchWithRefresh).mockResolvedValue(
      new Response(JSON.stringify({ code: 'conflict', detail: 'archivio documenti non raggiungibile' }), {
        status: 409,
      }),
    )
    wrap(<InvoicePdfPreview invoice={ISSUED} />)
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent(/non raggiungibile/))
    expect(screen.queryByTitle(/Anteprima PDF/)).not.toBeInTheDocument()
  })

  /** REB-168: a 404 is a file that is not there, never the server's log line. */
  it('says in Italian that the PDF is missing when the server answers 404, and where it comes from', async () => {
    vi.mocked(fetchWithRefresh).mockResolvedValue(
      new Response(
        JSON.stringify({
          code: 'not_found',
          detail: 'invoice_artifact inv-1#pdf not found',
          entity: 'invoice_artifact',
        }),
        { status: 404 },
      ),
    )
    wrap(<InvoicePdfPreview invoice={ISSUED} />)
    await waitFor(() =>
      expect(
        screen.getByText(
          'Il PDF di questa fattura non è disponibile. «Rigenera documenti» lo genera di nuovo.',
        ),
      ).toBeInTheDocument(),
    )
    expect(screen.queryByText(/invoice_artifact/)).not.toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('does not send a readonly role to a button its bar does not show when the PDF is missing', async () => {
    mockAuth.may = false
    vi.mocked(fetchWithRefresh).mockResolvedValue(
      new Response(JSON.stringify({ code: 'not_found', detail: 'document_blob k not found' }), {
        status: 404,
      }),
    )
    wrap(<InvoicePdfPreview invoice={ISSUED} />)
    await waitFor(() =>
      expect(
        screen.getByText(
          'Il PDF di questa fattura non è disponibile. Si genera di nuovo con «Rigenera documenti», che il tuo ruolo non può usare.',
        ),
      ).toBeInTheDocument(),
    )
  })

  it('names no button for a lost PDF of a consumed proforma, since none is left on its page', async () => {
    vi.mocked(fetchWithRefresh).mockResolvedValue(
      new Response(JSON.stringify({ code: 'not_found', detail: 'document_blob k not found' }), {
        status: 404,
      }),
    )
    wrap(<InvoicePdfPreview invoice={{ ...CONSUMED, pdf_document_id: 'doc-3' } as Invoice} />)
    await waitFor(() =>
      expect(screen.getByText('Il PDF di questa proforma non è disponibile.')).toBeInTheDocument(),
    )
  })

  describe('while the document can still change (REB-1188)', () => {
    function previewCalls() {
      return vi
        .mocked(fetchWithRefresh)
        .mock.calls.filter(([path]) => path === '/api/invoices/inv-2/preview')
        .map(([, init]) => JSON.parse(String(init?.body)) as unknown)
    }

    it('renders the draft from what is on screen, saved or not, and says where the real one comes from', async () => {
      vi.mocked(fetchWithRefresh).mockResolvedValue(pdfResponse())
      const unsaved = { lines: [{ description: 'Revisione', unit_price: '750' }] }
      wrap(<InvoicePdfPreview invoice={DRAFT} unsaved={unsaved as never} />)
      const frame = await screen.findByTitle('Anteprima PDF bozza')
      expect(frame).toHaveAttribute('src', expect.stringMatching(/^blob:pdf-1#/))
      expect(previewCalls()).toEqual([unsaved])
      expect(vi.mocked(fetchWithRefresh).mock.calls[0]?.[1]?.method).toBe('POST')
      expect(screen.getByText(/arrivano con «Emetti»/)).toBeInTheDocument()
    })

    it('asks again once the typing pauses, not for every keystroke', async () => {
      vi.mocked(fetchWithRefresh).mockImplementation(() => Promise.resolve(pdfResponse()))
      const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
      const view = wrap(<InvoicePdfPreview invoice={DRAFT} unsaved={{}} />, client)
      await screen.findByTitle('Anteprima PDF bozza')
      for (const price of ['7', '75', '750']) {
        view.rerender(
          <QueryClientProvider client={client}>
            <InvoicePdfPreview invoice={DRAFT} unsaved={{ lines: [{ description: 'R', unit_price: price }] } as never} />
          </QueryClientProvider>,
        )
      }
      await waitFor(() => expect(previewCalls()).toHaveLength(2))
      expect(previewCalls()[1]).toEqual({ lines: [{ description: 'R', unit_price: '750' }] })
    })

    it('keeps the last render on screen and says why a refused body did not update it', async () => {
      vi.mocked(fetchWithRefresh)
        .mockResolvedValueOnce(pdfResponse())
        .mockResolvedValueOnce(
          new Response(
            JSON.stringify({ code: 'validation_failed', detail: 'invoice.accrual_to: indicali entrambi' }),
            { status: 422 },
          ),
        )
      const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
      const view = wrap(<InvoicePdfPreview invoice={DRAFT} unsaved={{}} />, client)
      await screen.findByTitle('Anteprima PDF bozza')
      view.rerender(
        <QueryClientProvider client={client}>
          <InvoicePdfPreview invoice={DRAFT} unsaved={{ accrual_from: '2026-01-01', accrual_to: null }} />
        </QueryClientProvider>,
      )
      await waitFor(() =>
        expect(screen.getByRole('alert')).toHaveTextContent('Anteprima non aggiornata: invoice.accrual_to: indicali entrambi'),
      )
      expect(screen.getByTitle('Anteprima PDF bozza')).toBeInTheDocument()
    })

    it('previews a proforma that is not consumed, pointing at the button that writes its PDF', async () => {
      vi.mocked(fetchWithRefresh).mockResolvedValue(pdfResponse())
      wrap(<InvoicePdfPreview invoice={PROFORMA} />)
      await screen.findByTitle('Anteprima PDF proforma')
      expect(fetchWithRefresh).toHaveBeenCalledWith('/api/invoices/pf-1/preview', expect.objectContaining({ body: '{}' }))
      expect(screen.getByText(/si genera con «Genera PDF proforma»/)).toBeInTheDocument()
    })
  })
})
