import { useRef, useState, type FormEvent } from 'react'
import { useMutation } from '@tanstack/react-query'
import { toast } from '@rebase/ui/sonner'
import { Button } from '@rebase/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@rebase/ui/dialog'
import { Input } from '@rebase/ui/input'
import { Label } from '@rebase/ui/label'
import { QueryErrorBanner } from '@/components/QueryErrorBanner'
import { api, toProblem, unwrap, type ProblemDetail } from '@/lib/api'
import { toIsoDate } from '@/lib/dates'
import { useUploadVersion } from '@/features/documents/queries'
import { formatInvoiceNumber } from './format'
import { useMarkIssuedExternally, type ExternalIssueBody, type Invoice } from './queries'

const PDF = 'application/pdf'
// `documents.title` is `String(200)`, and `DocumentCreate` refuses anything longer.
const TitleMax = 200
// `MAX_NUMBER` in `invoices/schemas.py`: the SdI file name embeds the register number in four
// digits, so the server refuses a larger one, and so does this form before it files anything.
const MaxNumber = 9999

interface Values {
  number: number
  issueDate: string
  dueDate: string
  transmittedOn: string
  file: File | null
}

/**
 * «Segna come emessa» on a proforma (REB-1192): another system issued the invoice, and the
 * CRM's register, due dates and reminders have to follow it instead of issuing a second
 * one. The person types what the invoice they hold says (its number, its date), and the
 * server takes the rest from the proforma, so nothing here re-enters an amount.
 *
 * The issuer's PDF is optional and goes in as the invoice's original: a `documents` row of
 * the customer, filed here and named in `pdf_source`, the shape an import takes. It is
 * filed before the invoice is written, and only once the form is valid; the document is
 * remembered the moment it exists, so a refusal (a number already in the register) or a
 * failed upload is followed by a retry that reuses it instead of filing the PDF again.
 *
 * The form is its own component, mounted with the dialog's content, so each opening starts
 * from an empty form and today's date.
 */
export function ExternalIssueDialog({
  invoice,
  open,
  onOpenChange,
  onIssued,
}: {
  invoice: Invoice
  open: boolean
  onOpenChange: (open: boolean) => void
  /** Called with the new invoice: the proforma's page has become a consumed proforma, so
   *  the caller goes where the invoice is. */
  onIssued: (issued: Invoice) => void
}) {
  // The document the PDF was filed as, and the file its last version holds: kept across
  // refusals so a retry never files the same PDF twice.
  const documentId = useRef<string | null>(null)
  const uploaded = useRef<File | null>(null)
  const issue = useMarkIssuedExternally(invoice.id)
  const createDocument = useMutation({
    mutationFn: (title: string) =>
      unwrap(
        api.POST('/api/documents', {
          body: { customer_id: invoice.customer_id, type: 'invoice', title, custom_fields: {} },
        }),
      ),
  })
  const upload = useUploadVersion()

  async function pdfSource(file: File | null): Promise<ExternalIssueBody['pdf_source']> {
    if (file === null) return null
    if (documentId.current === null) {
      const title = (file.name.trim() || 'Fattura emessa').slice(0, TitleMax)
      // Remembered before the upload: when the upload fails the retry uses this document.
      documentId.current = (await createDocument.mutateAsync(title)).id
    }
    if (uploaded.current !== file) {
      await upload.mutateAsync({ documentId: documentId.current, file })
      uploaded.current = file
    }
    return { document_id: documentId.current }
  }

  async function submit(values: Values) {
    const body: ExternalIssueBody = {
      number: values.number,
      issue_date: values.issueDate,
      // Only what the person typed: left out, the server uses the proforma's own date and then
      // the customer's terms from the invoice date.
      ...(values.dueDate === '' ? {} : { due_date: values.dueDate }),
      ...(values.transmittedOn === '' ? {} : { transmitted_externally_at: values.transmittedOn }),
      pdf_source: await pdfSource(values.file),
    }
    const issued = await issue.mutateAsync(body)
    toast.success(`Fattura ${formatInvoiceNumber(issued)} registrata`)
    onOpenChange(false)
    onIssued(issued)
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <ExternalIssueForm onClose={() => onOpenChange(false)} submit={submit} />
      </DialogContent>
    </Dialog>
  )
}

function ExternalIssueForm({
  onClose,
  submit,
}: {
  onClose: () => void
  submit: (values: Values) => Promise<void>
}) {
  const [number, setNumber] = useState('')
  const [issueDate, setIssueDate] = useState(() => toIsoDate(new Date()))
  const [dueDate, setDueDate] = useState('')
  const [transmittedOn, setTransmittedOn] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [fileProblem, setFileProblem] = useState<string | null>(null)
  const [problem, setProblem] = useState<ProblemDetail | null>(null)
  const [busy, setBusy] = useState(false)

  const today = toIsoDate(new Date())
  const numeric = /^\d+$/.test(number.trim()) ? Number(number.trim()) : null
  const numberProblem =
    number.trim() !== '' && (numeric === null || numeric < 1 || numeric > MaxNumber)
      ? `Il numero va da 1 a ${MaxNumber}.`
      : null
  // What the server refuses before it writes anything, said here before a PDF is filed.
  const dateProblem =
    issueDate !== '' && issueDate > today
      ? 'Una fattura non ha una data futura.'
      : transmittedOn !== '' && (transmittedOn > today || transmittedOn < issueDate)
        ? 'La trasmissione non è futura e non precede la fattura.'
        : null
  const ready = numeric !== null && numberProblem === null && issueDate !== '' && dateProblem === null

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (!ready || busy) return
    setProblem(null)
    setBusy(true)
    try {
      await submit({ number: numeric, issueDate, dueDate, transmittedOn, file })
    } catch (error) {
      setProblem(toProblem(error))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={(event) => void onSubmit(event)} className="space-y-4">
      <DialogHeader>
        <DialogTitle>Segna come emessa</DialogTitle>
        <DialogDescription>
          La fattura è già stata emessa da un altro sistema. Indica il numero e la data che porta:
          il registro segue quel numero e la fattura entra tra gli incassi da ricevere con gli
          importi della proforma. La registrazione non si può annullare: la proforma resta
          «Consumata» e il numero resta nel registro. La fattura, invece, segue le regole
          ordinarie di annullamento.
        </DialogDescription>
      </DialogHeader>
      <div className="grid grid-cols-2 gap-4">
        <div className="space-y-2">
          <Label htmlFor="external-number">Numero</Label>
          <Input
            id="external-number"
            inputMode="numeric"
            required
            aria-invalid={numberProblem !== null}
            value={number}
            onChange={(event) => setNumber(event.target.value)}
          />
          {numberProblem === null ? null : (
            <p role="alert" className="text-destructive text-xs">
              {numberProblem}
            </p>
          )}
        </div>
        <div className="space-y-2">
          <Label htmlFor="external-issue-date">Data della fattura</Label>
          <Input
            id="external-issue-date"
            type="date"
            required
            max={today}
            value={issueDate}
            onChange={(event) => setIssueDate(event.target.value)}
          />
        </div>
        <div className="space-y-2">
          <Label htmlFor="external-due-date">Scadenza</Label>
          <Input
            id="external-due-date"
            type="date"
            aria-describedby="external-due-date-hint"
            value={dueDate}
            onChange={(event) => setDueDate(event.target.value)}
          />
          <p id="external-due-date-hint" className="text-muted-foreground text-xs">
            Se la lasci vuota vale la scadenza della proforma; se non ne ha una, si calcola dai
            termini del cliente a partire dalla data della fattura.
          </p>
        </div>
        <div className="space-y-2">
          <Label htmlFor="external-transmitted">Trasmessa il</Label>
          <Input
            id="external-transmitted"
            type="date"
            min={issueDate}
            max={today}
            value={transmittedOn}
            onChange={(event) => setTransmittedOn(event.target.value)}
          />
        </div>
      </div>
      <div className="space-y-2">
        <Label htmlFor="external-pdf">PDF della fattura (facoltativo)</Label>
        <Input
          id="external-pdf"
          type="file"
          accept={PDF}
          onChange={(event) => {
            const chosen = event.target.files?.[0] ?? null
            const notPdf = chosen !== null && chosen.type !== PDF
            setFile(notPdf ? null : chosen)
            setFileProblem(notPdf ? 'Serve il PDF emesso dall’altro sistema.' : null)
          }}
        />
        {fileProblem === null ? null : (
          <p role="alert" className="text-destructive text-sm">
            {fileProblem}
          </p>
        )}
      </div>
      {dateProblem === null ? null : (
        <p role="alert" className="text-destructive text-sm">
          {dateProblem}
        </p>
      )}
      {problem === null ? null : <QueryErrorBanner error={problem} />}
      <DialogFooter>
        <Button type="button" variant="outline" onClick={onClose}>
          Chiudi
        </Button>
        <Button type="submit" disabled={!ready || busy}>
          Segna come emessa
        </Button>
      </DialogFooter>
    </form>
  )
}
