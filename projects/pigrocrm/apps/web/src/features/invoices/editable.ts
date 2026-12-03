import type { Invoice, InvoicePreviewBody } from './queries'

/**
 * Whether the document can still change, by its own state: a draft fattura, and a
 * proforma until it is consumed. The server's `is_editable` is the rule; this mirrors it
 * for what the page offers (inputs, the live preview), and the server refuses the rest.
 */
export function isEditableDocument(invoice: Pick<Invoice, 'type' | 'status'>): boolean {
  return invoice.status === 'draft' || (invoice.type === 'proforma' && invoice.status !== 'consumed')
}

/**
 * One editor's share of what the page holds and has not saved (REB-1188): only the fields
 * that differ from the stored row, so an empty `body` means "as saved". The invoice id
 * travels with it because the detail page outlives a change of invoice and an editor that
 * is gone sends nothing to clear its last report.
 */
export interface UnsavedPart {
  invoiceId: string
  body: InvoicePreviewBody
}
