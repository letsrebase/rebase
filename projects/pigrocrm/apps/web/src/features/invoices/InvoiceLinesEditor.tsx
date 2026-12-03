import { Plus, Trash2 } from 'lucide-react'
import { useEffect, useMemo, useState } from 'react'
import { toast } from '@rebase/ui/sonner'
import { Button } from '@rebase/ui/button'
import { Input } from '@rebase/ui/input'
import { Label } from '@rebase/ui/label'
import { QueryErrorBanner } from '@/components/QueryErrorBanner'
import { ScrollRegion } from '@rebase/ui/table'
import { toProblem, type ProblemDetail } from '@/lib/api'
import type { UnsavedPart } from './editable'
import { emptyLine, type DraftLine } from './lineDraft'
import { formatMoney, formatQuantity, sumLineTotals } from './format'
import { useReplaceLines, type Invoice, type InvoiceLine, type InvoiceLineInput } from './queries'

function draftFrom(line: InvoiceLine): DraftLine {
  return {
    description: line.description,
    quantity: line.quantity,
    unit_of_measure: line.unit_of_measure ?? '',
    unit_price: line.unit_price,
    discount_percentage: line.discount_percentage ?? '',
    discount_amount: line.discount_amount ?? '',
  }
}

/**
 * An emptied optional field becomes `null`, never an omitted key.
 *
 * `replace_lines` swaps the whole set, so a key left out is a value the caller never
 * mentioned rather than one they cleared — and the row would keep its old unit or its
 * old discount while the screen showed the field empty. That is the same defect the
 * entity forms had to fix, and it is why `''` maps to `null` here explicitly.
 *
 * `'0'` is *not* empty. A zero discount is a value, exactly as `is_blank` treats `0`
 * and `false` as values on the backend, and it must survive the round trip as `0`.
 */
function optional(value: string): string | null {
  return value.trim() === '' ? null : value.trim()
}

function toInput(draft: DraftLine): InvoiceLineInput {
  return {
    description: draft.description,
    quantity: draft.quantity,
    unit_of_measure: optional(draft.unit_of_measure),
    unit_price: draft.unit_price,
    discount_percentage: optional(draft.discount_percentage),
    discount_amount: optional(draft.discount_amount),
  } as InvoiceLineInput
}

/** A line as the server will hold it, for telling an edit from the stored row: numbers by
 *  value, since the row comes back as `1.000000` where the person typed `1`. */
function stored(input: InvoiceLineInput): string {
  const number = (value: string | null | undefined) =>
    value === null || value === undefined || Number.isNaN(Number(value)) ? value : Number(value)
  return JSON.stringify([
    input.description,
    number(input.quantity as string | undefined),
    input.unit_of_measure,
    number(input.unit_price as string),
    number(input.discount_percentage as string | null | undefined),
    number(input.discount_amount as string | null | undefined),
  ])
}

export function InvoiceLinesEditor({
  invoice,
  lines,
  readOnly,
  onUnsavedChange,
}: {
  invoice: Invoice
  lines: InvoiceLine[]
  readOnly: boolean
  /** The lines as typed while they differ from the saved ones, for the live preview
   *  (REB-1188); an empty body once they are saved. */
  onUnsavedChange?: (part: UnsavedPart) => void
}) {
  const [draft, setDraft] = useState<DraftLine[]>(() => lines.map(draftFrom))
  const [problem, setProblem] = useState<ProblemDetail | null>(null)
  const replace = useReplaceLines(invoice.id)

  // The lines as typed while they differ from the stored ones: what the preview renders and
  // what keeps «Emetti» from issuing the stored lines while the screen shows others. Read
  // against the `lines` prop, so a save counts only once its answer is back, and an edit
  // undone by hand is no edit. A row just added and not filled in yet stays out of the
  // preview, which would otherwise answer with the missing price before anything is typed.
  const unsaved = useMemo(() => {
    const typed = draft.map(toInput)
    const same =
      typed.length === lines.length &&
      typed.every((input, index) => {
        const line = lines[index]
        return line !== undefined && stored(input) === stored(toInput(draftFrom(line)))
      })
    if (same) return {}
    return {
      lines: draft
        .filter((row) => row.description.trim() !== '' || row.unit_price.trim() !== '')
        .map(toInput),
    }
  }, [draft, lines])
  useEffect(() => {
    onUnsavedChange?.({ invoiceId: invoice.id, body: unsaved })
    // Gone from the page (another invoice, an emission): nothing of it is unsaved any more.
    return () => onUnsavedChange?.({ invoiceId: invoice.id, body: {} })
  }, [onUnsavedChange, invoice.id, unsaved])

  function update(index: number, field: keyof DraftLine, value: string) {
    setDraft((previous) =>
      previous.map((row, position) => (position === index ? { ...row, [field]: value } : row)),
    )
  }

  function submit() {
    setProblem(null)
    replace.mutate(draft.map(toInput), {
      onSuccess: () => toast.success('Righe salvate'),
      onError: (error) => setProblem(toProblem(error)),
    })
  }

  // An issued invoice's lines are immutable, and the guard is the row's own state, not
  // a prop a caller chose: the backend refuses the write either way, so rendering
  // inputs would only invite an edit that cannot be saved.
  if (readOnly) {
    return (
      <ScrollRegion label="Righe della fattura" className="space-y-3">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-muted-foreground text-left">
              <th className="pb-2 font-medium">Descrizione</th>
              <th className="pb-2 font-medium">Quantità</th>
              <th className="pb-2 font-medium">Unità</th>
              <th className="pb-2 font-medium">Prezzo</th>
              <th className="pb-2 text-right font-medium">Totale</th>
            </tr>
          </thead>
          <tbody>
            {lines.map((line) => (
              <tr key={line.id} className="border-t">
                <td className="py-2">{line.description}</td>
                <td className="py-2">{formatQuantity(line.quantity)}</td>
                <td className="py-2">{line.unit_of_measure ?? '—'}</td>
                <td className="py-2">{formatMoney(line.unit_price)}</td>
                <td className="py-2 text-right">{formatMoney(line.total_price)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollRegion>
    )
  }

  return (
    <div className="space-y-3">
      {problem ? <QueryErrorBanner error={problem} /> : null}

      {draft.map((row, index) => (
        <div key={index} className="grid items-end gap-2 sm:grid-cols-12">
          <div className="space-y-1 sm:col-span-4">
            <Label htmlFor={`riga-descrizione-${index}`} className="text-xs">
              Descrizione
            </Label>
            <Input
              id={`riga-descrizione-${index}`}
              value={row.description}
              onChange={(event) => update(index, 'description', event.target.value)}
            />
          </div>
          <div className="space-y-1 sm:col-span-2">
            <Label htmlFor={`riga-quantita-${index}`} className="text-xs">
              Quantità
            </Label>
            <Input
              id={`riga-quantita-${index}`}
              value={row.quantity}
              onChange={(event) => update(index, 'quantity', event.target.value)}
            />
          </div>
          <div className="space-y-1 sm:col-span-1">
            <Label htmlFor={`riga-unita-${index}`} className="text-xs">
              Unità
            </Label>
            <Input
              id={`riga-unita-${index}`}
              value={row.unit_of_measure}
              onChange={(event) => update(index, 'unit_of_measure', event.target.value)}
            />
          </div>
          <div className="space-y-1 sm:col-span-2">
            <Label htmlFor={`riga-prezzo-${index}`} className="text-xs">
              Prezzo
            </Label>
            <Input
              id={`riga-prezzo-${index}`}
              value={row.unit_price}
              onChange={(event) => update(index, 'unit_price', event.target.value)}
            />
          </div>
          <div className="space-y-1 sm:col-span-2">
            <Label htmlFor={`riga-sconto-${index}`} className="text-xs">
              Sconto %
            </Label>
            <Input
              id={`riga-sconto-${index}`}
              value={row.discount_percentage}
              onChange={(event) => update(index, 'discount_percentage', event.target.value)}
            />
          </div>
          <div className="sm:col-span-1">
            <Button
              variant="ghost"
              size="icon"
              aria-label={`Rimuovi riga ${index + 1}`}
              onClick={() =>
                setDraft((previous) => previous.filter((_, position) => position !== index))
              }
            >
              <Trash2 className="size-4" />
            </Button>
          </div>
        </div>
      ))}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <Button
          variant="outline"
          size="sm"
          onClick={() => setDraft((previous) => [...previous, emptyLine()])}
        >
          <Plus className="mr-2 size-4" />
          Aggiungi riga
        </Button>

        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          {/* Explicitly a preview. The authoritative totals are the ones the API
              stored -- `sumLineTotals` adds integer cents purely so the editor can
              show a running figure before saving, and the label is what stops anyone
              reading it as the document's total. */}
          <span className="text-muted-foreground text-sm">
            Anteprima imponibile: {formatMoney(sumLineTotals(lines))}
          </span>
          <Button onClick={submit} disabled={replace.isPending}>
            Salva righe
          </Button>
        </div>
      </div>
    </div>
  )
}
