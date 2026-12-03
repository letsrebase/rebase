import { FileText } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { QueryErrorBanner } from '@/components/QueryErrorBanner'
import { useDebounced } from '@/hooks/useDebounced'
import { isMissingFile, toProblem } from '@/lib/api'
import { useCan } from '@/lib/auth'
import { LoadingState } from '@/components/LoadingState'
import { isEditableDocument } from './editable'
import {
  useInvoicePdf,
  useInvoicePreviewPdf,
  type Invoice,
  type InvoicePreviewBody,
} from './queries'

/** How long the typing has to pause before the pane renders again (REB-1188). */
const LIVE_DELAY_MS = 500
const NOTHING_UNSAVED: InvoicePreviewBody = {}

/**
 * The document itself, beside its numbers (ORB-30).
 *
 * While the document can still change (a draft, a proforma until it is consumed) the pane
 * is live (REB-1188): it renders the PDF from what the page has on screen, saved or not,
 * through `POST .../preview`, which stores nothing. Once it is issued or consumed the
 * pane shows the stored PDF, the document of record.
 *
 * The bytes come through `fetchWithRefresh`, the same authenticated path the «PDF» button
 * downloads from: the API is the only place authorisation exists on either storage
 * backend (slice 2 §5), so an `<iframe src="/api/...">` would be wrong twice -- it could
 * not carry the tenant prefix and the refresh, and the stored PDF's route answers
 * `Content-Disposition: attachment`, which a frame would turn into a download.
 *
 * The object URL is made here from the cached Blob and revoked when the frame leaves:
 * cached in the query instead, it would come back revoked on the next mount. It is made
 * in `PdfFrame`'s effect, after the render commits, never during a render: a render
 * React throws away runs no cleanup, so a URL made there would never be revoked.
 *
 * Only a PDF reaches the frame (REB-463). The Blob's type is the response's
 * `Content-Type`, which is the current version's own. Until REB-480 anyone who may write
 * could add a version of any allowed type to the invoice's document, `application/xml`
 * among them, and a `blob:` URL has this page's origin, so an XML file in the XHTML
 * namespace rendered here as a page of the app: its markup always, a form included, and
 * its script wherever no CSP forbids inline script. The server now refuses such a
 * version and answers 404 for one written before, so this check is the second line: a
 * Blob that is not `application/pdf` still gets no object URL, and the pane says so.
 */
export function InvoicePdfPreview({
  invoice,
  unsaved,
}: {
  invoice: Invoice
  /** What the editors hold and have not saved; absent or empty is the document as stored. */
  unsaved?: InvoicePreviewBody
}) {
  return isEditableDocument(invoice) ? (
    <LivePane invoice={invoice} unsaved={unsaved ?? NOTHING_UNSAVED} />
  ) : (
    <StoredPane invoice={invoice} />
  )
}

function Pane({ busy, children }: { busy: boolean; children: ReactNode }) {
  return (
    <aside
      aria-label="Anteprima PDF"
      aria-busy={busy}
      // Sticky in its grid column from `xl`, as tall as the viewport minus the page
      // header (PageHeader, its tabs: 10.25rem today). The panel's own 12px top margin
      // went with REB-328, and the scrollport is the whole window now, so the offset
      // drops by that margin and the pane still ends where it did. `self-start` is what
      // keeps a sticky item from being stretched to the row.
      className="bg-muted/40 flex min-h-[32rem] flex-col overflow-hidden border xl:sticky xl:top-6 xl:h-[calc(100vh-10.25rem)] xl:self-start"
    >
      {children}
    </aside>
  )
}

/**
 * The live pane. The previous render stays in the frame while the next one is made, and
 * a body the server refuses (a half period, a price that is not a number) keeps it too,
 * with the reason above it: the pane never goes blank because of a keystroke.
 */
function LivePane({ invoice, unsaved }: { invoice: Invoice; unsaved: InvoicePreviewBody }) {
  const body = useDebounced(unsaved, LIVE_DELAY_MS)
  const preview = useInvoicePreviewPdf(invoice.id, body)
  // `keepPreviousData` covers a render in flight, not a refused one: an errored query has
  // no data. The last render that came back is kept here, updated during render (React's
  // own pattern for state derived from a changing input), so the frame outlives a refusal.
  const [lastRender, setLastRender] = useState<Blob | undefined>(undefined)
  if (preview.data !== undefined && preview.data !== lastRender) setLastRender(preview.data)
  const blob = preview.data ?? lastRender
  const proforma = invoice.type === 'proforma'
  return (
    <Pane busy={preview.isFetching}>
      <div className="text-muted-foreground flex items-start justify-between gap-3 border-b px-3 py-2 text-xs">
        <p>
          {proforma
            ? 'Anteprima della proforma: segue quello che scrivi, anche prima di salvare. Il PDF da inviare si genera con «Genera PDF proforma».'
            : 'Anteprima della bozza: segue quello che scrivi, anche prima di salvare. Il numero e il PDF definitivo arrivano con «Emetti».'}
        </p>
        {preview.isFetching ? (
          <span role="status" className="shrink-0">
            Aggiornamento…
          </span>
        ) : null}
      </div>
      {preview.isError ? (
        <p role="alert" className="text-destructive border-b px-3 py-2 text-xs">
          Anteprima non aggiornata: {toProblem(preview.error).detail}
        </p>
      ) : null}
      {blob && isPdf(blob) ? (
        <PdfFrame blob={blob} title={`Anteprima PDF ${proforma ? 'proforma' : 'bozza'}`} />
      ) : preview.isError ? null : (
        <LoadingState label="Preparazione dell’anteprima…" className="m-4" />
      )}
    </Pane>
  )
}

function StoredPane({ invoice }: { invoice: Invoice }) {
  const pdf = useInvoicePdf(invoice)
  const blob = pdf.data

  const empty = invoice.pdf_document_id === null
  return (
    <Pane busy={!empty && pdf.isPending}>
      {empty ? (
        <Empty invoice={invoice} />
      ) : pdf.isError ? (
        isMissingFile(toProblem(pdf.error)) ? (
          <Missing invoice={invoice} />
        ) : (
          <div className="p-4">
            <QueryErrorBanner error={pdf.error} />
          </div>
        )
      ) : !blob ? (
        <LoadingState label="Caricamento del PDF…" className="m-4" />
      ) : !isPdf(blob) ? (
        <NotPdf invoice={invoice} />
      ) : (
        <PdfFrame blob={blob} title={`Anteprima PDF ${invoice.type === 'proforma' ? 'proforma' : 'fattura'}`} />
      )}
    </Pane>
  )
}

/** Only ever given an `application/pdf` Blob: the caller checks `isPdf` first. */
function PdfFrame({ blob, title }: { blob: Blob; title: string }) {
  const frame = useRef<HTMLIFrameElement>(null)
  useEffect(() => {
    const node = frame.current
    if (!node) return
    const url = URL.createObjectURL(blob)
    // A hint for the viewer's chrome: Chromium honours it, Firefox and Safari ignore
    // it. The bar's own «PDF» button is the download either way.
    // Snyk Code flags this as javascript/DOMXSS. It was real until REB-463: an XHTML
    // version of the invoice's document rendered here as the app. Now only an
    // application/pdf Blob reaches this component, and since REB-480 the server serves
    // nothing else on this route.
    node.src = `${url}#toolbar=0&navpanes=0`
    return () => URL.revokeObjectURL(url)
  }, [blob])
  return <iframe ref={frame} title={title} className="h-full w-full flex-1 border-0" />
}

/**
 * No stored PDF on a document that can no longer change. A draft and a live proforma never
 * get here: their pane is the live one. A consumed proforma whose PDF was never generated
 * has nothing to show and no button left; an imported invoice has no rendering of ours and
 * never will (the system that issued it holds the original); an issued one of ours gets it
 * from «Rigenera documenti», which is `produce_invoice_artifacts` on the bar, so a role
 * without it is told the button exists and is not theirs, as `InvoiceActions` says it.
 */
function Empty({ invoice }: { invoice: Invoice }) {
  const mayProduce = useCan('produce_invoice_artifacts')
  const text =
    invoice.type === 'proforma'
      ? 'Nessun PDF archiviato per questa proforma.'
      : invoice.imported_from != null
        ? 'Fattura importata: il PDF originale non è archiviato qui.'
        : mayProduce
          ? 'Nessun PDF archiviato per questo documento. «Rigenera documenti» lo produce.'
          : 'Nessun PDF archiviato per questo documento. Si produce con «Rigenera documenti», che il tuo ruolo non può usare.'
  return <Notice text={text} />
}

/**
 * The row names a PDF and the server answers 404 for it: the document has no current
 * version, or its stored file is gone. The server's detail for either is a log line
 * (`invoice_artifact <uuid>#pdf not found`, `document_blob <key> not found`), so this says
 * it in Italian instead (REB-168), in the same voice as `Empty`, and names «Rigenera
 * documents» only where it is on the page: an issued invoice of ours, since that button
 * repairs a lost file with identical bytes, and only to a role that has it (REB-294
 * hides it from a readonly one, and `InvoiceActions` words it the same way). A consumed
 * proforma has no button left, and an imported invoice has no rendering of ours.
 */
function Missing({ invoice }: { invoice: Invoice }) {
  const regenerate = useRegenerateHint(invoice)
  const text =
    invoice.type === 'proforma'
      ? 'Il PDF di questa proforma non è disponibile.'
      : regenerate === 'press'
        ? 'Il PDF di questa fattura non è disponibile. «Rigenera documenti» lo genera di nuovo.'
        : regenerate === 'role'
          ? 'Il PDF di questa fattura non è disponibile. Si genera di nuovo con «Rigenera documenti», che il tuo ruolo non può usare.'
          : 'Il PDF di questa fattura non è disponibile.'
  return <Notice text={text} />
}

/**
 * The response carried bytes that are not a PDF (REB-463): a version of another type on
 * the invoice's document. Since REB-480 the server refuses one and answers 404 for one
 * written before, which `Missing` words, so this is the client's own second line. It
 * names «Rigenera documenti» where `Missing` does, since on an issued fattura of ours
 * that button stores a fresh PDF as the document's next version; elsewhere nothing on
 * the page makes one.
 */
function NotPdf({ invoice }: { invoice: Invoice }) {
  const regenerate = useRegenerateHint(invoice)
  const which = invoice.type === 'proforma' ? 'questa proforma' : 'questa fattura'
  const why = `Il file archiviato per ${which} non è un PDF, quindi l’anteprima non lo mostra.`
  const how =
    regenerate === 'press'
      ? ' «Rigenera documenti» genera di nuovo il PDF.'
      : regenerate === 'role'
        ? ' Si genera di nuovo con «Rigenera documenti», che il tuo ruolo non può usare.'
        : ''
  return <Notice text={why + how} />
}

/**
 * Whether «Rigenera documenti» is the way out of a missing or wrong file: `press` when
 * it is on this person's bar, `role` when it would be but their role hides it, `null`
 * when it is on nobody's bar (a proforma, an imported fattura).
 */
function useRegenerateHint(invoice: Invoice): 'press' | 'role' | null {
  const mayProduce = useCan('produce_invoice_artifacts')
  const ours = invoice.type !== 'proforma' && invoice.status === 'issued' && invoice.imported_from == null
  if (!ours) return null
  return mayProduce ? 'press' : 'role'
}

function Notice({ text }: { text: string }) {
  return (
    <div className="text-muted-foreground m-auto flex max-w-xs flex-col items-center gap-3 p-6 text-center text-sm">
      <FileText className="size-8" aria-hidden="true" />
      <p>{text}</p>
    </div>
  )
}

/** `application/pdf` by its essence: a parameter after `;` does not make it another type. */
function isPdf(blob: Blob): boolean {
  return (blob.type.split(';', 1)[0] ?? '').trim().toLowerCase() === 'application/pdf'
}
