import { useNavigate, useParams } from '@tanstack/react-router'
import { Receipt } from 'lucide-react'
import { useMemo, useState } from 'react'
import { EntityDetailLayout } from '@/components/EntityDetailLayout'
import { EntityTask } from '@/features/tasks/EntityTask'
import { QueryErrorBanner } from '@/components/QueryErrorBanner'
import { StatusPill } from '@/components/StatusPill'
import { LoadingState } from '@/components/LoadingState'
import { Loader } from '@rebase/ui/loader'
import { ConsumedProformaNotice } from '@/features/invoices/ConsumedProformaNotice'
import { InvoiceActions } from '@/features/invoices/InvoiceActions'
import { InvoiceHeaderEditor } from '@/features/invoices/InvoiceHeaderEditor'
import { InvoiceLinesEditor } from '@/features/invoices/InvoiceLinesEditor'
import { PurchaseOrderEditor } from '@/features/invoices/PurchaseOrderEditor'
import { InvoicePdfPreview } from '@/features/invoices/InvoicePdfPreview'
import { InvoiceStateBadge } from '@/features/invoices/InvoiceStateBadge'
import { isEditableDocument, type UnsavedPart } from '@/features/invoices/editable'
import {
  formatDate,
  formatInvoiceHeading,
  formatMoney,
  formatPeriod,
  formatPurchaseOrder,
} from '@/features/invoices/format'
import {
  PAYMENT_STATE_LABELS,
  PAYMENT_STATE_TONE,
  useInvoice,
  useInvoiceLines,
  type InvoicePreviewBody,
  type PaymentStatus,
} from '@/features/invoices/queries'
import { isZero } from '@/features/cash/schedule/labels'
import { useLegalEntity } from '@/lib/legalEntity'
import { useCan } from '@/lib/auth'

export function InvoiceDetail() {
  const { invoiceId } = useParams({ from: '/app/invoices/$invoiceId' })
  const navigate = useNavigate()
  // REB-294: the editors below save through `update_invoice`/`replace_invoice_lines`,
  // both `collaborator` in the service; a readonly person gets the stated rows rather
  // than inputs that could only answer 403. Called before the early returns below --
  // hooks cannot live after one.
  const canEditInvoice = useCan('update_invoice')
  const invoice = useInvoice(invoiceId)
  const lines = useInvoiceLines(invoiceId)
  const legal_entity = useLegalEntity()
  const issuedFrom = legal_entity.several ? legal_entity.byId(invoice.data?.legal_entity_id)?.name : undefined
  // What the three editors hold and have not saved (REB-1188): the live preview renders
  // it, and «Emetti» waits for it to be saved. Each editor reports its own share, tagged
  // with the invoice it belongs to, so a share left by the previous invoice is ignored.
  const [unsavedParts, setUnsavedParts] = useState<Record<'header' | 'order' | 'lines', UnsavedPart | undefined>>({
    header: undefined,
    order: undefined,
    lines: undefined,
  })
  // Stable callbacks: each editor reports from an effect that depends on its callback.
  const report = useMemo(
    () => ({
      header: (part: UnsavedPart) => setUnsavedParts((parts) => ({ ...parts, header: part })),
      order: (part: UnsavedPart) => setUnsavedParts((parts) => ({ ...parts, order: part })),
      lines: (part: UnsavedPart) => setUnsavedParts((parts) => ({ ...parts, lines: part })),
    }),
    [],
  )
  const unsaved = useMemo(() => {
    const body: InvoicePreviewBody = {}
    for (const part of Object.values(unsavedParts)) {
      if (part?.invoiceId === invoiceId) Object.assign(body, part.body)
    }
    return body
  }, [unsavedParts, invoiceId])
  if (invoice.isLoading) {
    return (
      <p className="flex items-center gap-2 p-8">
        <Loader className="size-4" />
        Caricamento…
      </p>
    )
  }
  if (invoice.isError) {
    return (
      <div className="p-8">
        <QueryErrorBanner error={invoice.error} />
      </div>
    )
  }
  if (!invoice.data) return <p className="p-8">Fattura non trovata.</p>

  const row = invoice.data
  // The row's own state decides, never a prop a caller chose: an issued invoice's lines
  // are immutable in the database, so offering inputs would invite an edit that cannot
  // be saved. A proforma stays editable until it is consumed. The role is the other
  // half (REB-294): a readonly person sees the same stated rows an issued invoice
  // already renders.
  const readOnly = !canEditInvoice || !isEditableDocument(row)
  // Only a fattura has money to collect: a proforma reads as a dash in the list for the
  // same reason (`columns.tsx`), and a second pill here would claim a state it has not.
  const payment = row.type === 'invoice' ? (row.payment_status as PaymentStatus) : null

  return (
    <EntityDetailLayout
      icon={Receipt}
      title={formatInvoiceHeading(row)}
      // The reason line, and from the second legal entity on who issued it (REB-626).
      subtitle={
        [row.memo, issuedFrom ? `Emessa da ${issuedFrom}` : undefined]
          .filter((part): part is string => typeof part === 'string' && part !== '')
          .join(' · ') || undefined
      }
      entityType="invoice"
      entityId={row.id}
      actions={
        <>
          <InvoiceStateBadge invoice={row} />
          {payment !== null ? (
            <StatusPill tone={PAYMENT_STATE_TONE[payment]}>
              {PAYMENT_STATE_LABELS[payment]}
            </StatusPill>
          ) : null}
        </>
      }
      overview={
        // Half and half from a wide screen (ORB-30): the numbers on the left as they
        // were, the document itself on the right. Below that width the preview follows
        // the data, since the numbers are what a phone came for.
        <div className="grid grid-cols-1 gap-8 xl:grid-cols-2">
          <div className="space-y-8">
            {/* A deleted draft has no page: back to the list, which the mutation has already
                invalidated. */}
            <InvoiceActions
              invoice={row}
              unsaved={!readOnly && Object.keys(unsaved).length > 0}
              onDeleted={() => void navigate({ to: '/app/invoices' })}
              // From a proforma the numbered row is a new one and this page has just
              // become a consumed proforma with nothing to do on it, so go where the
              // XML is. A draft fattura is issued in place and stays (ORB-134).
              onIssued={(issued) => {
                if (issued.id !== row.id)
                  void navigate({ to: '/app/invoices/$invoiceId', params: { invoiceId: issued.id } })
              }}
            />
            {row.type === 'proforma' && row.status === 'consumed' ? (
              <ConsumedProformaNotice proforma={row} />
            ) : null}

            {/* While the document can still change, its dates are inputs (ORB-61, ORB-63)
                and the list below states only what nobody can edit here; once frozen, the
                same facts come back as rows. Stated or asked, never both. */}
            {/* key on all three editors (REB-694): each seeds its draft once, and the
                route component stays mounted when only `invoiceId` changes, so without
                it (the two siblings get distinct keys, React refuses a shared one) the next invoice would show, and could save, this one's draft. */}
            {readOnly ? null : (
              <InvoiceHeaderEditor key={`header-${row.id}`} invoice={row} onUnsavedChange={report.header} />
            )}
            {readOnly ? null : (
              <PurchaseOrderEditor key={`order-${row.id}`} invoice={row} onUnsavedChange={report.order} />
            )}

            <dl className="grid max-w-lg grid-cols-2 gap-2 text-sm">
              {readOnly ? (
                <>
                  {/* «Data» on a proforma: it is the customer's document date and not
                      an emission, which is the fiscal act a fattura's date names. */}
                  <dt className="text-muted-foreground">
                    {row.type === 'proforma' ? 'Data' : 'Data emissione'}
                  </dt>
                  <dd>{formatDate(row.issue_date)}</dd>
                </>
              ) : null}
              <dt className="text-muted-foreground">Scadenza</dt>
              <dd>{formatDate(row.due_date)}</dd>
              {readOnly ? (
                <>
                  <dt className="text-muted-foreground">Periodo di competenza</dt>
                  <dd>{formatPeriod(row.accrual_from, row.accrual_to)}</dd>
                </>
              ) : null}
              {readOnly && row.purchase_order_number ? (
                <>
                  <dt className="text-muted-foreground">Riferimento ordine</dt>
                  <dd>{formatPurchaseOrder(row)}</dd>
                </>
              ) : null}
              <dt className="text-muted-foreground">Imponibile</dt>
              <dd>{formatMoney(row.taxable_amount)}</dd>
              <dt className="text-muted-foreground">Imposta</dt>
              <dd>{formatMoney(row.vat_amount)}</dd>
              {/* Stored but outside the total: DatiBollo declares that the issuer settled
                  it virtually, so adding it here would overstate what the customer owes. */}
              {isZero(row.stamp_duty) ? null : (
                <>
                  <dt className="text-muted-foreground">Bollo</dt>
                  <dd>{formatMoney(row.stamp_duty)}</dd>
                </>
              )}
              <dt className="text-muted-foreground font-medium">Totale</dt>
              <dd className="font-medium">{formatMoney(row.total)}</dd>
              {payment !== null ? (
                <>
                  <dt className="text-muted-foreground">Pagamento</dt>
                  <dd>
                    {PAYMENT_STATE_LABELS[payment]}
                    {row.payment_date !== null ? ` il ${formatDate(row.payment_date)}` : ''}
                  </dd>
                </>
              ) : null}
              {row.transmitted_externally_at !== null ? (
                <>
                  <dt className="text-muted-foreground">Trasmessa il</dt>
                  <dd>{formatDate(row.transmitted_externally_at)}</dd>
                </>
              ) : null}
              {row.cancelled_at !== null ? (
                <>
                  <dt className="text-muted-foreground">Annullata il</dt>
                  <dd>{formatDate(row.cancelled_at)}</dd>
                  <dt className="text-muted-foreground">Motivo</dt>
                  <dd>{row.cancellation_reason ?? '—'}</dd>
                </>
              ) : null}
            </dl>

            <section className="space-y-3">
              <h2 className="text-sm font-medium">Righe</h2>
              {lines.isError ? (
                <QueryErrorBanner error={lines.error} />
              ) : lines.data === undefined ? (
                // The editor seeds its rows once, on mount: mounted before the lines arrive
                // it starts empty, and «Salva righe» would then replace them with nothing.
                <LoadingState label="Caricamento delle righe…" />
              ) : (
                <InvoiceLinesEditor
                  key={row.id}
                  invoice={row}
                  lines={lines.data}
                  readOnly={readOnly}
                  onUnsavedChange={report.lines}
                />
              )}
            </section>

            <EntityTask link={{ kind: 'invoice', id: invoiceId }} />
          </div>
          {/* Keyed like the editors (REB-694): the pane keeps its last render while the next
              one is made, and that render must never be another invoice's document. */}
          <InvoicePdfPreview key={row.id} invoice={row} unsaved={readOnly ? undefined : unsaved} />
        </div>
      }
    />
  )
}
