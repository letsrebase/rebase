import { useEffect, useMemo, useState } from 'react'
import { toast } from '@rebase/ui/sonner'
import { QueryErrorBanner } from '@/components/QueryErrorBanner'
import { Button } from '@rebase/ui/button'
import { Input } from '@rebase/ui/input'
import { Label } from '@rebase/ui/label'
import { toProblem, type ProblemDetail } from '@/lib/api'
import { formatIsoDateItalian } from '@/lib/dates'
import { AccrualPeriodFields } from './AccrualPeriodFields'
import { accrualPeriodBody, validateAccrualPeriod, type AccrualPeriodDraft } from './accrualPeriod'
import type { UnsavedPart } from './editable'
import { useUpdateInvoice, type Invoice, type InvoicePreviewBody } from './queries'

interface Errors {
  data?: string
  accrual?: string
}

/**
 * The dates of a document that is still editable: a proforma's own date (ORB-63) and
 * the accrual period (ORB-61). The detail page renders this in place of the read-only
 * rows while the document can change, so a date is either stated or asked, never both.
 *
 * A draft invoice has no date to edit here: `issue_date` is assigned at emission
 * (`InvoiceService.issue`) and `InvoiceUpdate` refuses it on a invoice, so the input
 * exists only on a proforma. The period is asked on both.
 *
 * Saved through `PATCH /api/invoices/{id}`, the call `memo` and `note_interne`
 * already travel on. The freeze is the server's, not a prop: a consumed proforma or an
 * issued invoice answers 409, and the banner shows it as it comes.
 */
export function InvoiceHeaderEditor({
  invoice,
  onUnsavedChange,
}: {
  invoice: Invoice
  /** The dates as typed where they differ from the saved ones, for the live preview
   *  (REB-1188). */
  onUnsavedChange?: (part: UnsavedPart) => void
}) {
  const update = useUpdateInvoice(invoice.id)
  // `?? ''`: a `null` from the API, and also an absent key from an API that predates
  // the two columns, both read as "not set" rather than as the string "undefined".
  const [issueDate, setIssueDate] = useState(invoice.issue_date ?? '')
  // The due date (REB-326), on both kinds: written here it is what `issue` prints;
  // empty, the customer's terms decide at emission and `expected_due_date` (the
  // server's own forecast, never recomputed here) says what they would give today.
  const [dueDate, setDueDate] = useState(invoice.due_date ?? '')
  const [accrual, setAccrual] = useState<AccrualPeriodDraft>({
    accrual_from: invoice.accrual_from ?? '',
    accrual_to: invoice.accrual_to ?? '',
  })
  const [errors, setErrors] = useState<Errors>({})
  const [problem, setProblem] = useState<ProblemDetail | null>(null)

  const isProforma = invoice.type === 'proforma'

  // Compared with the stored row rather than tracked by a flag: a save brings the row up
  // to the inputs and the difference goes to nothing by itself. An emptied proforma date
  // is not sent, since the server refuses it: the preview keeps the stored one.
  const { issue_date, due_date, accrual_from, accrual_to } = invoice
  const unsaved = useMemo(() => {
    const body: InvoicePreviewBody = {}
    if (isProforma && issueDate !== '' && issueDate !== (issue_date ?? '')) body.issue_date = issueDate
    if (dueDate !== (due_date ?? '')) body.due_date = dueDate === '' ? null : dueDate
    const period = accrualPeriodBody(accrual)
    if (period.accrual_from !== (accrual_from ?? null) || period.accrual_to !== (accrual_to ?? null)) {
      Object.assign(body, period)
    }
    return body
  }, [isProforma, issueDate, dueDate, accrual, issue_date, due_date, accrual_from, accrual_to])
  useEffect(() => {
    onUnsavedChange?.({ invoiceId: invoice.id, body: unsaved })
    // Gone from the page (another invoice, an emission): nothing of it is unsaved any more.
    return () => onUnsavedChange?.({ invoiceId: invoice.id, body: {} })
  }, [onUnsavedChange, invoice.id, unsaved])

  function submit() {
    const found: Errors = {}
    if (isProforma && issueDate === '') found.data = 'La proforma ha bisogno di una data.'
    const periodError = validateAccrualPeriod(accrual)
    if (periodError !== undefined) found.accrual = periodError
    setErrors(found)
    setProblem(null)
    if (Object.keys(found).length > 0) return

    // The period always, `null` when cleared (see `accrualPeriodBody`); the date only
    // where the server accepts it.
    const body: Record<string, unknown> = accrualPeriodBody(accrual)
    if (isProforma) body.issue_date = issueDate
    // Sent only when it changed: an explicit `null` is how the server clears it back to
    // the terms, and an untouched empty input must not clear anything.
    if (dueDate !== (invoice.due_date ?? '')) {
      body.due_date = dueDate === '' ? null : dueDate
    }
    update.mutate(body, {
      onSuccess: () => toast.success('Date salvate'),
      onError: (error) => setProblem(toProblem(error)),
    })
  }

  return (
    <section className="space-y-3">
      <h2 className="text-sm font-medium">Date del documento</h2>
      {problem ? <QueryErrorBanner error={problem} /> : null}

      <div className="grid max-w-2xl gap-4 sm:grid-cols-3">
        {isProforma ? (
          <div className="space-y-2">
            <Label htmlFor="invoice-date">Data</Label>
            <Input
              id="invoice-date"
              type="date"
              required
              value={issueDate}
              onChange={(event) => setIssueDate(event.target.value)}
            />
          </div>
        ) : null}
        <AccrualPeriodFields idPrefix="invoice" value={accrual} onChange={setAccrual} />
        <div className="space-y-2">
          <Label htmlFor="invoice-due-date">Scadenza</Label>
          <Input
            id="invoice-due-date"
            type="date"
            value={dueDate}
            onChange={(event) => setDueDate(event.target.value)}
          />
        </div>
      </div>
      {dueDate === '' && invoice.expected_due_date ? (
        <p className="text-muted-foreground text-xs">
          Scadenza vuota: all’emissione viene calcolata dai termini del cliente:{' '}
          {formatIsoDateItalian(invoice.expected_due_date)} se emessa oggi.
        </p>
      ) : null}
      {errors.data ? <p className="text-sm text-destructive">{errors.data}</p> : null}
      {errors.accrual ? <p className="text-sm text-destructive">{errors.accrual}</p> : null}

      <div className="flex items-center justify-between gap-4">
        {/* Where each date goes, in one line: the period is what the P&L «per competenza»
            and the XML's DataInizioPeriodo/DataFinePeriodo read; a proforma's date is
            the customer's, and the fattura issued from it takes its own. */}
        <p className="text-muted-foreground text-xs">
          {isProforma
            ? 'La data è quella stampata sulla proforma; la fattura che ne nasce prende la propria all’emissione.'
            : 'La data di emissione viene assegnata all’emissione.'}{' '}
          La data della fattura è anche la data dell’operazione: da lei dipende il mese dell’IVA, i
          dodici giorni per l’invio allo SdI non la spostano. Il periodo di competenza dice a quale
          mese appartiene il lavoro. La scadenza scritta qui vince sui termini del cliente.
        </p>
        <Button variant="outline" size="sm" onClick={submit} disabled={update.isPending}>
          Salva date
        </Button>
      </div>
    </section>
  )
}
