# Brief: the Home of a company space (PigroCRM)

Status: approved by Lorenzo on 2026-11-30, on the artifact `pigrocrm-company-home` (A on the first
three questions, B on the fourth). Card: REB-1181,
project «Shape the CRM around a company space». Frame:
`projects/pigrocrm/docs/superpowers/specs/2026-11-09-space-profiles-modules-and-the-money-picture-design.md`
§ B5 (Home per profile: the company kept the five dashboard tabs «until C4»), § A3 (money in and
out on one calendar) and § B6 (the phone shell). The build card reads this file and the decision
row it ends in, never the artifact, which is closed once the answers are recorded.

## Why

The audit of 2026-11-30 read what rebase's own space (profile `company`, one srl) shows on its
Home: the five tabs the flat-rate product had («Economica», «Commerciale», «Scadenziario», «Anno»,
«Giornate»), the late tasks and the next tax dates above them. On desktop it shows no payables, no
balance (the four money figures of REB-1025 are drawn below 640 px only), no IVA settlement, and
nothing that waits for a person besides tasks: engagements' monthly reports, proposals, incoming
documents and expense notes each have a count in the sidebar and none on the Home. «Giornate» and
the freelancer lines of «Anno» leave with REB-1179 and REB-1180, so this brief starts from four tabs.

## Settled before asking

| Point | Settled as | Source |
|---|---|---|
| Tabs | The tabs a person has learned stay; the company Home adds to them, it does not replace them unless Lorenzo picks that (question 1). | Taste profile, «do not collapse a navigation to redesign one screen inside it» (2026-09-08) |
| Late tasks and tax dates | The late and due-today band and the next two tax dates stay above the tabs, on every tab. The IVA settlement joins the tax dates when the pack settles IVA by period. | DECISIONS 2026-11-02 (REB-872/874), REB-1026 |
| Phone | Figures before lists, the four money figures of REB-1025 first, a five-place bar with the centre «+», «Deal» as the third place for a company. | DECISIONS 2026-11-09 (REB-956), 2026-11-10 (REB-1025) |
| Look | The application variant: Outfit, squared, 1px Prussian lines, Paper ground, white cards, Watermelon Deep only on the primary action and on what is late or below zero, Royal Gold for «waiting». Tabular numerals, `1.500,00 €`, `30/11/2026`. One light scheme. | DECISIONS 2026-09-18 (REB-298); taste standing rules |
| Figures | Every figure is the server's string; the Home adds nothing up. A block whose module is off is not drawn and asks for nothing. | `test/no-browser-arithmetic.test.ts`; REB-953 |
| Loading, empty, error | `LoadingState` with its sentence; empty is one sentence and the action that fills it; `QueryErrorBanner` on failure. | DECISIONS 2026-11-10 (REB-981); taste axis 7 |
| Revenue | Net of VAT on every economic figure once REB-1177 lands; the Home reuses those figures and draws no second reading. | REB-1177 |

## The brief

```
Subject      The Home of a company space: where the money is today, what waits for a
             person, what can be invoiced, how the pipeline stands, before the analysis
             tabs.
Audience     The admin of a small company (rebase: two founders), who runs deals,
             pays suppliers and freelancers and owes IVA monthly. Knows the business,
             not the screens; opens the Home several times a day, often from the phone.
The job      Answer in one screen «are we fine on cash, and what do I have to do now»,
             each answer one click from the page where it is acted on.
Palette      Paper #f1f2f3 ground, white cards, Prussian Blue #011936 ink and lines,
             Charcoal Blue #465362 secondary text and forecasts, Royal Gold #f9dc5c
             for «waiting», Watermelon Deep #c50d33 only on late, below zero and the
             primary action.
Type         Outfit only: 24 px title, 14 px text, 12.5 px meta, figures one step up
             (BigNumber), tabular numerals.
Density      Middle: cards on a 16 px gap, rows of 40 px in the to-do blocks; airy
             around the four figures.
Signature    The four money figures of the phone (REB-1025) carried to desktop as the
             first band, with the late part of each in Watermelon under it.
States       Empty space (Primi passi, unchanged), module off (block gone), a count of
             zero (the row says «niente», not hidden), loading and error per block.
Constraints  Italian copy ~20% longer; phone first at 390 px; no browser arithmetic;
             every block from an endpoint that exists or is named as new.
Non-goals    The solo Home; a second economic reading; drawing a fiscal rule; issuing the
             client invoice from the Home (the row links to where it is issued).
```

## The questions

1. **Structure.** A: a first tab «Panoramica» holding the blocks below, the four analysis tabs
   after it. B: one page of blocks with no tabs; «Economica», «Commerciale» and «Anno» become
   links to their own pages.
2. **What leads.** A: the money now (saldo oggi, da incassare, da pagare, prossimi 7 giorni), as
   on the phone. B: the year (ricavi netti, costi, margine, tasse stimate), money now under it.
3. **What waits for a person.** A: three blocks side by side, «Da fare», «Da fatturare»,
   «Vendite», each a short list of counts that link to their page. B: one list ordered by
   urgency mixing every kind, each row with its action.
4. **Monthly reports to invoice to the client.** A: later, the Home shows only what exists today.
   B: now, a new server read and a row «Rendiconti approvati da fatturare al cliente».

## What Lorenzo decided

Lorenzo, 2026-11-30, on the artifact: A on questions 1 to 3, the recommended options, and B on
question 4, against the recommendation. The options not chosen are not built.

| # | Question | Decision |
|---|---|---|
| 1 | Structure | A first tab «Panoramica» in front of «Economica», «Commerciale», «Scadenziario» and «Anno», which stay as they are, and the tab the Home opens on. The period picker is hidden on «Panoramica», whose figures are today's. On the phone the same tab comes first with its blocks stacked, and the phone's money figures are the Panoramica's own, so they are not drawn twice above it. |
| 2 | What leads | The four money figures of the phone (REB-1025): «Saldo oggi», «Da incassare» and «Da pagare» each with its late part, «Prossimi 7 giorni». |
| 3 | What waits for a person | Three blocks side by side from 1024 px, stacked below: «Da fare» (monthly reports to approve, incoming documents, proposals, expense notes), «Da fatturare» (confirmed proformas, fees of a closed period, unbilled hours, approved monthly reports to invoice to the client), «Vendite» (open pipeline, closing this month, stale deals, won this month). Each row a count, an amount where it has one, and a link to its page; a zero says «niente». |
| 4 | Monthly reports to invoice to the client | Now, in the same card as the Home: a server read of the engagements' approved monthly reports (approved by a person or tacitly) whose month no sales invoice of the engagement's deal or contract covers yet, by the pairing rule the payment forecasts already use (`collaborators/forecast.py`), and the row «Rendiconti approvati da fatturare al cliente» with their count. The amount is shown when the engagement's client contract has a daily rate in force for the month (days times that rate), and the row says «importo da definire» for the others rather than guessing a price. |
