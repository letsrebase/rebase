import { useEffect, useMemo, useRef, useState } from 'react'
import { toast } from '@rebase/ui/sonner'
import { QueryErrorBanner } from '@/components/QueryErrorBanner'
import { Button } from '@rebase/ui/button'
import { Input } from '@rebase/ui/input'
import { Label } from '@rebase/ui/label'
import { toProblem, type ProblemDetail } from '@/lib/api'
import {
  purchaseOrderChanges,
  purchaseOrderDraft,
  validatePurchaseOrder,
  type PurchaseOrderDraft,
} from './purchaseOrder'
import type { UnsavedPart } from './editable'
import { useUpdateInvoice, type Invoice, type InvoicePreviewBody } from './queries'

/**
 * The customer's purchase order on a document that is still editable (REB-693): the
 * number, its date, the tender code and the CUP, which the XML writes as `DatiOrdineAcquisto`
 * and the PDF prints under the accrual period. Its own section and button, beside
 * `InvoiceHeaderEditor`, whose section is the document's dates.
 *
 * Saved through `PATCH /api/invoices/{id}` with only the fields the person edited,
 * `null` for an empty one; the rest follows the stored order, so a tender code added elsewhere
 * (MCP, another tab) is shown and never erased by saving another field. The freeze is the server's: an issued invoice or a consumed proforma answers 409,
 * and the banner shows it as it comes.
 */
export function PurchaseOrderEditor({
  invoice,
  onUnsavedChange,
}: {
  invoice: Invoice
  /** The fields typed and not saved, as the save would send them, for the live preview
   *  (REB-1188). */
  onUnsavedChange?: (part: UnsavedPart) => void
}) {
  const update = useUpdateInvoice(invoice.id)
  const [draft, setDraft] = useState<PurchaseOrderDraft>(() => purchaseOrderDraft(invoice))
  const [touched, setTouched] = useState<ReadonlySet<keyof PurchaseOrderDraft>>(new Set())
  const touchedRef = useRef(touched)
  useEffect(() => {
    touchedRef.current = touched
  }, [touched])
  const [error, setError] = useState<string | undefined>(undefined)
  const [problem, setProblem] = useState<ProblemDetail | null>(null)
  // The stored order moved (a refetch after a change made elsewhere): every field the
  // person has not edited follows it, the ones they typed in keep their text.
  const { purchase_order_number, purchase_order_date, purchase_order_tender_code, purchase_order_project_code } = invoice
  useEffect(() => {
    const stored = purchaseOrderDraft({ purchase_order_number, purchase_order_date, purchase_order_tender_code, purchase_order_project_code })
    setDraft((current) => {
      const next = { ...current }
      for (const field of Object.keys(stored) as (keyof PurchaseOrderDraft)[]) {
        if (!touchedRef.current.has(field)) next[field] = stored[field]
      }
      return next
    })
  }, [purchase_order_number, purchase_order_date, purchase_order_tender_code, purchase_order_project_code])

  // The fields the save would send, as it sends them, where they differ from the stored
  // order: an edit undone by hand is no edit, and a save brings the stored order level.
  const unsaved = useMemo(() => {
    const stored: Record<string, string | null> = {
      purchase_order_number: purchase_order_number ?? null,
      purchase_order_date: purchase_order_date ?? null,
      purchase_order_tender_code: purchase_order_tender_code ?? null,
      purchase_order_project_code: purchase_order_project_code ?? null,
    }
    return Object.fromEntries(
      Object.entries(purchaseOrderChanges(draft, touched)).filter(
        ([field, value]) => value !== (stored[field] ?? null),
      ),
    ) as InvoicePreviewBody
  }, [draft, touched, purchase_order_number, purchase_order_date, purchase_order_tender_code, purchase_order_project_code])
  useEffect(() => {
    onUnsavedChange?.({ invoiceId: invoice.id, body: unsaved })
    // Gone from the page (another invoice, an emission): nothing of it is unsaved any more.
    return () => onUnsavedChange?.({ invoiceId: invoice.id, body: {} })
  }, [onUnsavedChange, invoice.id, unsaved])

  function set(field: keyof PurchaseOrderDraft, value: string) {
    setDraft((current) => ({ ...current, [field]: value }))
    setTouched((current) => new Set(current).add(field))
    setError(undefined)
    setProblem(null)
  }

  function submit() {
    setProblem(null)
    if (touched.size === 0) return
    // The order as it will stand: what the person edited over what is stored.
    const stored = purchaseOrderDraft(invoice)
    const merged = { ...stored }
    for (const field of touched) merged[field] = draft[field]
    const found = validatePurchaseOrder(merged)
    setError(found)
    if (found !== undefined) return
    update.mutate(purchaseOrderChanges(draft, touched), {
      onSuccess: (saved) => {
        setDraft(purchaseOrderDraft(saved))
        setTouched(new Set())
        toast.success('Ordine salvato')
      },
      onError: (failure) => setProblem(toProblem(failure)),
    })
  }

  return (
    <section className="space-y-3">
      <h2 className="text-sm font-medium">Riferimento ordine</h2>
      {problem ? <QueryErrorBanner error={problem} /> : null}

      <div className="grid max-w-2xl gap-4 sm:grid-cols-4">
        <div className="space-y-2">
          <Label htmlFor="purchase-order-number">Numero ordine</Label>
          <Input
            id="purchase-order-number"
            value={draft.purchase_order_number}
            disabled={update.isPending}
            onChange={(event) => set('purchase_order_number', event.target.value)}
          />
        </div>
        <div className="space-y-2">
          <Label htmlFor="purchase-order-date">Data ordine</Label>
          <Input
            id="purchase-order-date"
            type="date"
            value={draft.purchase_order_date}
            disabled={update.isPending}
            onChange={(event) => set('purchase_order_date', event.target.value)}
          />
        </div>
        <div className="space-y-2">
          <Label htmlFor="purchase-order-tender-code">CIG</Label>
          <Input
            id="purchase-order-tender-code"
            value={draft.purchase_order_tender_code}
            disabled={update.isPending}
            onChange={(event) => set('purchase_order_tender_code', event.target.value)}
          />
        </div>
        <div className="space-y-2">
          <Label htmlFor="purchase-order-project-code">CUP</Label>
          <Input
            id="purchase-order-project-code"
            value={draft.purchase_order_project_code}
            disabled={update.isPending}
            onChange={(event) => set('purchase_order_project_code', event.target.value)}
          />
        </div>
      </div>
      {error ? <p className="text-sm text-destructive">{error}</p> : null}

      <div className="flex items-center justify-between gap-4">
        <p className="text-muted-foreground text-xs">
          L’ordine del cliente finisce nell’XML della fattura (DatiOrdineAcquisto) e sul PDF. Data,
          CIG e CUP richiedono il numero; per togliere l’ordine svuota tutti i campi.
        </p>
        <Button variant="outline" size="sm" onClick={submit} disabled={update.isPending}>
          Salva ordine
        </Button>
      </div>
    </section>
  )
}
