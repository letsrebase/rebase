import { useState } from 'react'
import { dealLabel } from '@/features/deals/label'
import { toast } from '@rebase/ui/sonner'
import { Link } from '@tanstack/react-router'
import { Button } from '@rebase/ui/button'
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@rebase/ui/dialog'
import { Input } from '@rebase/ui/input'
import { Label } from '@rebase/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@rebase/ui/select'
import { TaskDialog } from '@/features/tasks/TaskDialog'
import { TaskItem } from '@/features/tasks/TaskItem'
import { PanelDays } from '@/features/days/CalendarDays'
import { useDeals } from '@/features/deals/queries'
import { useLogTime } from '@/features/time/queries'
import { toProblem } from '@/lib/api'
import { useAuth, useCanWrite } from '@/lib/auth'
import { useModules } from '@/lib/modules'
import { formatIsoDateItalian } from '@/lib/dates'
import { formatItalianQuantity } from '@/lib/decimal'
import { FULL_DAY, HALF, normaliseHours } from './hours'
import type { CalendarDay } from './queries'

/**
 * One day, opened from a cell: what was worked, what falls due, and the two things that
 * can be added to it.
 *
 * The write paths are deliberately the ordinary ones. Hours go through `POST
 * /api/time-entries`, so the rate is frozen, a closed period refuses and the activity
 * row is written exactly as for any other hour -- this dialog is a way of filling that
 * form, not a second way of writing the table. Commitments go through `POST
 * /api/activities` with this day as `scadenza`.
 *
 * An invoice falling due is shown and linked, and cannot be changed from here: its due
 * date belongs to the invoice.
 */
export function DayPanel({
  day,
  data,
  onClose,
}: {
  day: string
  data: CalendarDay | undefined
  onClose: () => void
}) {
  const canWrite = useCanWrite()
  // Hours are `time`'s and worked days `contracts`': the part of a switched-off module is
  // not drawn, whatever the day holds (REB-953).
  const modules = useModules()
  const [problem, setProblem] = useState<string | null>(null)

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      {/* REB-792: the dialog is as tall as the window at most and its middle row scrolls, so
          a date with many rows keeps every one reachable and the header and «Chiudi» in view. */}
      <DialogContent className="max-h-[calc(100%-2rem)] grid-rows-[auto_minmax(0,1fr)_auto] sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{formatIsoDateItalian(day)}</DialogTitle>
        </DialogHeader>

        <div className="min-h-0 space-y-5 overflow-y-auto">
          {modules.on('time') && <Worked data={data} />}
          {modules.on('days') && <PanelDays day={day} days={data?.work_units ?? []} />}
          <Due data={data} />
          {canWrite && (
            <>
              {modules.on('time') && <LogHours day={day} onProblem={setProblem} />}
              <NewCommitment day={day} />
            </>
          )}
        </div>

        <div className="space-y-3">
          {problem !== null && (
            <p role="alert" className="text-sm text-destructive">
              {problem}
            </p>
          )}
          <DialogFooter>
            <Button variant="outline" onClick={onClose}>
              Chiudi
            </Button>
          </DialogFooter>
        </div>
      </DialogContent>
    </Dialog>
  )
}

function Worked({ data }: { data: CalendarDay | undefined }) {
  const lines = data?.per_deal ?? []
  if (lines.length === 0) return <p className="text-sm text-muted-foreground">Nessuna ora.</p>
  return (
    <section aria-labelledby="hours-of-day" className="space-y-1">
      <h3 id="hours-of-day" className="text-sm font-medium">
        Ore ({data ? formatItalianQuantity(data.hours) : ''})
      </h3>
      <ul className="space-y-1 text-sm">
        {lines.map((row) => (
          <li key={row.deal_id} className="flex justify-between gap-4">
            <span>
              {row.customer ? `${row.customer} · ` : ''}
              {row.deal_name}
            </span>
            <span className="tabular-nums">{formatItalianQuantity(row.hours)} h</span>
          </li>
        ))}
      </ul>
    </section>
  )
}

/** The day's deadlines: commitments, which can be closed from here, and invoices, which
 *  cannot be touched from here at all. */
function Due({ data }: { data: CalendarDay | undefined }) {
  const tasks = data?.tasks ?? []
  const invoices = data?.invoices ?? []
  if (tasks.length === 0 && invoices.length === 0) return null

  return (
    <section aria-labelledby="due-on-day" className="space-y-2">
      <h3 id="due-on-day" className="text-sm font-medium">
        Scadenze
      </h3>
      <ul className="space-y-2 text-sm">
        {tasks.map((item) => (
          <TaskItem key={item.id} task={item} />
        ))}
        {invoices.map((invoice) => (
          <li key={invoice.id} className="flex items-center justify-between gap-3">
            <Link
              to="/app/invoices/$invoiceId"
              params={{ invoiceId: invoice.id }}
              className="underline underline-offset-4"
            >
              Fattura {invoice.number ?? '—'}
              {invoice.customer ? ` · ${invoice.customer}` : ''}
            </Link>
            <span className="tabular-nums">
              {invoice.total} €{invoice.overdue ? ' · scaduta' : ''}
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}

function LogHours({
  day,
  onProblem,
}: {
  day: string
  onProblem: (message: string | null) => void
}) {
  const { user } = useAuth()
  const deals = useDeals()
  const log = useLogTime()
  const [dealId, setDealId] = useState('')
  const [typed, setTyped] = useState(FULL_DAY)
  const [description, setDescription] = useState('')

  const valid = normaliseHours(typed)

  /**
   * `quante` is passed in rather than read from state, and that is not a style choice:
   * `setTyped(FULL_DAY)` followed by `submit()` sent whatever was in the field *before*
   * the click, because a `useState` setter does not update the current render's value.
   * Pressing «Giornata» after typing 4 logged four hours and said «giornata».
   */
  function submit(how_many: string) {
    const hours = normaliseHours(how_many)
    if (!user || dealId === '' || hours === null) return
    onProblem(null)
    log.mutate(
      {
        deal_id: dealId,
        user_id: user.id,
        date: day,
        hours: hours,
        description: description.trim() === '' ? 'Ore' : description.trim(),
      },
      {
        onSuccess: () => {
          toast.success('Ore registrate')
          setDescription('')
        },
        onError: (error) => onProblem(toProblem(error).detail),
      },
    )
  }

  return (
    <section aria-labelledby="log-hours" className="space-y-2 border-t pt-4">
      <h3 id="log-hours" className="text-sm font-medium">
        Registra ore
      </h3>
      <div className="grid gap-3 sm:grid-cols-[1fr_6rem]">
        <div className="space-y-1">
          <Label htmlFor="deal-of-day">Deal</Label>
          <Select value={dealId} onValueChange={setDealId}>
            <SelectTrigger id="deal-of-day">
              <SelectValue placeholder="Scegli il deal" />
            </SelectTrigger>
            <SelectContent>
              {(deals.data?.items ?? []).map((deal) => (
                <SelectItem key={deal.id} value={deal.id}>
                  {dealLabel(deal)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-1">
          {/* A visible label, not a screen-reader-only one: this field is half the
              point of the panel -- «oltre alla giornata piena, dammi modo di mettere le
              ore» -- and a bare box next to a Deal picker reads as part of it. */}
          <Label htmlFor="hours-of-day-input">Ore</Label>
          <Input
            id="hours-of-day-input"
            inputMode="decimal"
            value={typed}
            onChange={(event) => setTyped(event.target.value)}
            aria-invalid={typed.trim() !== '' && valid === null}
            aria-label="Ore"
          />
        </div>
      </div>
      <Input
        placeholder="Descrizione (facoltativa)"
        value={description}
        onChange={(event) => setDescription(event.target.value)}
        aria-label="Descrizione"
      />
      <div className="flex flex-wrap items-center gap-2">
        {/* The typed value first, because it is the general case: whatever is in the
            field, registered as it is. The two presets after it are shortcuts that fill
            the field *and* send, so eight hours on a deal stays two clicks. */}
        <Button
          size="sm"
          disabled={dealId === '' || valid === null || log.isPending}
          onClick={() => submit(typed)}
        >
          Registra {valid === null ? '—' : formatItalianQuantity(valid)} h
        </Button>
        <Button
          size="sm"
          variant="outline"
          disabled={dealId === '' || log.isPending}
          onClick={() => {
            setTyped(FULL_DAY)
            submit(FULL_DAY)
          }}
        >
          Giornata (8h)
        </Button>
        <Button
          size="sm"
          variant="outline"
          disabled={dealId === '' || log.isPending}
          onClick={() => {
            setTyped(HALF)
            submit(HALF)
          }}
        >
          Mezza (4h)
        </Button>
      </div>
      {typed.trim() !== '' && valid === null && (
        <p className="text-sm text-muted-foreground">
          Le ore vanno scritte come numero, da 0,25 a 24 — per esempio 7,5 oppure 3.
        </p>
      )}
    </section>
  )
}

/**
 * «Nuova attività» for this day: the full dialog (notes, assignee, linked record), with the
 * day prefilled as the deadline. It used to be a one-line title box that could write
 * nothing else, which is what the dialog replaced (REB-719).
 */
function NewCommitment({ day }: { day: string }) {
  const [open, setOpen] = useState(false)
  return (
    <section aria-labelledby="new-due-date" className="space-y-2 border-t pt-4">
      <h3 id="new-due-date" className="text-sm font-medium">
        Nuova attività
      </h3>
      <Button size="sm" variant="outline" onClick={() => setOpen(true)}>
        Aggiungi un’attività per questo giorno
      </Button>
      <TaskDialog open={open} onOpenChange={setOpen} defaults={{ due_date: day }} />
    </section>
  )
}
