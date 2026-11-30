import { useState } from 'react'
import { toast } from '@rebase/ui/sonner'
import { Button } from '@rebase/ui/button'
import { Checkbox } from '@rebase/ui/checkbox'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '@rebase/ui/dialog'
import { Input } from '@rebase/ui/input'
import { Label } from '@rebase/ui/label'
import { Textarea } from '@rebase/ui/textarea'
import { fieldErrorFrom, toProblem } from '@/lib/api'
import { useModules } from '@/lib/modules'
import {
  useCreateEmailTemplate,
  useEmailVariables,
  useUpdateEmailTemplate,
  type AttachmentKind,
  type EmailTemplate,
} from './emailQueries'

const ATTACHMENTS: { kind: AttachmentKind; label: string }[] = [
  { kind: 'invoice_pdf', label: 'PDF della fattura' },
  { kind: 'register_pdf', label: 'PDF del registro giornate' },
]

const STARTING_BODY =
  'Gentile {{cliente}},\n\nin allegato la fattura {{numero_fattura}} del {{data_fattura}} di {{importo}} ' +
  'e il registro delle giornate di {{periodo}}.\n\nCordiali saluti\n{{emittente.ragione_sociale}}'

/** The starting email of a space without `days`: no register to attach, none to mention. */
const STARTING_BODY_WITHOUT_REGISTER =
  'Gentile {{cliente}},\n\nin allegato la fattura {{numero_fattura}} del {{data_fattura}} di {{importo}}.' +
  '\n\nCordiali saluti\n{{emittente.ragione_sociale}}'

interface Values {
  name: string
  subject: string
  body: string
  attachments: AttachmentKind[]
}

function startingValues(template: EmailTemplate | undefined, daysOn: boolean): Values {
  return template === undefined
    ? {
        name: '',
        subject: 'Fattura {{numero_fattura}} - {{contratto}}',
        body: daysOn ? STARTING_BODY : STARTING_BODY_WITHOUT_REGISTER,
        attachments: daysOn ? ['invoice_pdf', 'register_pdf'] : ['invoice_pdf'],
      }
    : {
        name: template.name,
        subject: template.subject,
        body: template.body,
        attachments: template.attachments,
      }
}

interface Props {
  contractId: string
  template?: EmailTemplate
  open: boolean
  onOpenChange: (open: boolean) => void
}

/** A saved email of a contract: its name, subject and body with `{{variables}}`, and the
 *  files it carries. An unknown variable is refused by the server when it is saved, and
 *  the refusal is shown on the field it names. */
export function EmailTemplateDialog({ contractId, template, open, onOpenChange }: Props) {
  // Seeded once per opening: the caller mounts this fresh (`key`) for each template.
  // The register is the day register, `days`'s (REB-1179): offered with it on, or when the saved
  // template already carries it, so no stored choice is hidden.
  const daysOn = useModules().on('days')
  const [values, setValues] = useState(() => startingValues(template, daysOn))
  const variables = useEmailVariables(contractId)
  const create = useCreateEmailTemplate(contractId)
  const update = useUpdateEmailTemplate(contractId, template?.id ?? '')
  const busy = create.isPending || update.isPending
  const error = create.error ?? update.error
  const fieldError = error === null ? null : fieldErrorFrom(toProblem(error))

  function set<K extends keyof Values>(key: K, value: Values[K]) {
    setValues((previous) => ({ ...previous, [key]: value }))
  }

  function toggle(kind: AttachmentKind, on: boolean) {
    set('attachments', on ? [...values.attachments, kind] : values.attachments.filter((k) => k !== kind))
  }

  function submit() {
    const done = () => {
      toast.success('Modello salvato')
      onOpenChange(false)
    }
    if (template === undefined) create.mutate(values, { onSuccess: done })
    else update.mutate(values, { onSuccess: done })
  }

  const errorOn = (field: string) =>
    fieldError?.field === field ? (
      <p className="text-sm text-destructive">{fieldError.message}</p>
    ) : null

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[85vh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{template === undefined ? 'Nuovo modello' : 'Modifica il modello'}</DialogTitle>
        </DialogHeader>

        <div className="space-y-2">
          <Label htmlFor="email-template-nome">Nome</Label>
          <Input
            id="email-template-nome"
            value={values.name}
            onChange={(event) => set('name', event.target.value)}
          />
          {errorOn('name')}
        </div>
        <div className="space-y-2">
          <Label htmlFor="email-template-subject">Oggetto</Label>
          <Input
            id="email-template-subject"
            value={values.subject}
            onChange={(event) => set('subject', event.target.value)}
          />
          {errorOn('subject')}
        </div>
        <div className="space-y-2">
          <Label htmlFor="email-template-body">Testo</Label>
          <Textarea
            id="email-template-body"
            rows={9}
            value={values.body}
            onChange={(event) => set('body', event.target.value)}
          />
          {errorOn('body')}
          {fieldError !== null && fieldError.field !== 'name' && fieldError.field !== 'subject' && fieldError.field !== 'body' && (
            <p className="text-sm text-destructive">{fieldError.message}</p>
          )}
          <p className="text-xs text-muted-foreground">
            Variabili:{' '}
            {(variables.data ?? []).map((variable) => `{{${variable.name}}}`).join(' ')}
          </p>
        </div>
        <fieldset className="space-y-2">
          <legend className="text-sm font-medium">Allegati</legend>
          {ATTACHMENTS.filter(
            ({ kind }) => kind !== 'register_pdf' || daysOn || values.attachments.includes(kind),
          ).map(({ kind, label }) => (
            <div key={kind} className="flex items-center gap-2">
              <Checkbox
                id={`email-template-${kind}`}
                checked={values.attachments.includes(kind)}
                onCheckedChange={(checked) => toggle(kind, checked === true)}
              />
              <Label htmlFor={`email-template-${kind}`} className="font-normal">
                {label}
              </Label>
            </div>
          ))}
        </fieldset>

        {error !== null && fieldError === null && (
          <p className="text-sm text-destructive">{toProblem(error).detail}</p>
        )}

        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Annulla
          </Button>
          <Button onClick={submit} disabled={busy}>
            {busy ? 'Salvataggio…' : 'Salva'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
