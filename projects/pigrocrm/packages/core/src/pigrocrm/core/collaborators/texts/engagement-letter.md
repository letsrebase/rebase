---
title: Lettera di incarico
subtitle: "n. {{numero}}, secondo il Contratto quadro firmato il {{data-contratto-quadro}}"
version: "1.4"
date: 30 dicembre 2026
status: final
---

Tra **{{rebase-ragione-sociale}}**, in persona di {{rebase-rappresentante}} («**rebase**»),
e **{{professionista-nome}}**, partita IVA {{professionista-piva}} (il «**Professionista**»),
che hanno firmato il Contratto quadro il {{data-contratto-quadro}}, si conviene l'Incarico
descritto qui sotto. Le parole con l'iniziale maiuscola hanno il significato che dà loro il
Contratto quadro, che vale per tutto ciò che questa Lettera non dice.

## 1. {{#if contratto.a_canone}}Committente e Clienti{{else}}Cliente{{/if}}

{{#if contratto.a_canone}}L'Incarico è affidato e pagato da rebase, che ne è il solo committente. Il
Professionista svolge le attività dell'Incarico per rebase e per i Clienti di rebase indicati
qui sotto, che non sono parti di questa Lettera: il Compenso è dovuto da rebase e non dipende
da loro.{{#if contratto.con_ambito}}

**Ambito e Clienti:** {{contratto.ambito}}.{{/if}}{{else}}{{cliente-ragione-sociale}}, partita IVA {{cliente-piva}}, con sede in
{{cliente-sede}}.{{/if}}

## 2. Attività

**Ruolo:** {{ruolo}}.

**Cosa fa il Professionista:** {{attivita}}
{{#if contratto.a_canone}}{{else}}
**Risultati da consegnare** (solo per un Incarico a corpo): {{risultati}}

**Come il Cliente accetta i risultati** (solo per un Incarico a corpo): {{accettazione}}
{{/if}}
## 3. Tempi{{#if contratto.a_canone}}{{else}} e impegno{{/if}}

- **Inizio:** {{data-inizio}}.
- **Fine{{#if contratto.a_canone}}{{else}} prevista{{/if}}:** {{data-fine}}.
{{#if contratto.a_canone}}{{else}}- **Impegno:** {{impegno}}.
{{/if}}- **Periodo iniziale di verifica:** {{periodo-verifica}}.

## 4. Modalità di lavoro

- **Luogo:** {{luogo}}.
- **Coordinamento concordato con {{#if contratto.a_canone}}rebase e con i Clienti{{else}}il Cliente{{/if}}:** {{coordinamento}}.
{{#if contratto.a_canone}}{{else}}- **Referente del Cliente:** {{referente-cliente}}.
{{/if}}- **Referente di rebase:** {{referente-rebase}}.

Il Professionista organizza autonomamente la propria attività (articolo 4 del Contratto
quadro). Il coordinamento qui sopra è stabilito di comune accordo ed è il solo previsto.

## 5. Condizioni economiche

| Voce                          | Condizione                                                       |
|-------------------------------|------------------------------------------------------------------|
{{#if contratto.a_canone}}| Modalità                      | Compenso fisso mensile                                           |
| {{#if professionista.forfettario}}Compenso{{else}}Compenso, IVA esclusa{{/if}} | {{contratto.compenso_mensile}} al mese, per {{contratto.mesi}}: {{contratto.compenso_totale}} in tutto |
| Spese                         | {{spese}}                                                        |
| Pagamento                     | {{#if contratto.termine_concordato}}{{contratto.termine_pagamento}}{{else}}{{termine-pagamento}}{{/if}} |
| Fattura                       | A fine mese, per il Compenso del mese                            |
{{else}}| Modalità                      | {{modalita}}                                                     |
| {{#if professionista.forfettario}}Compenso{{else}}Compenso, IVA esclusa{{/if}} | {{compenso}} {{unita}}                                           |
| Lavoro festivo o fuori fascia | {{lavoro-extra}}                                                 |
| Spese                         | {{spese}}                                                        |
| Pagamento                     | {{termine-pagamento}}                                            |
| Fatture, solo a corpo         | {{scadenze-fatturazione}}                                        |
{{/if}}
{{#if contratto.a_canone}}**Compenso fisso mensile.** Come consente l'articolo 2.4 del Contratto quadro, questa Lettera
deroga espressamente agli articoli 5.4, 6, 7.4 e 10.2 del Contratto quadro, nei punti che
seguono. Il Compenso di questo Incarico non è a giornata, a ora o a corpo: è un importo fisso
mensile, che non dipende dalle giornate o dalle ore lavorate né dal numero delle attività
svolte. Il Compenso matura mese per mese. Per un mese in cui l'Incarico vale solo in parte,
perché inizia o finisce durante il mese, il Compenso si paga in proporzione ai giorni di
calendario in cui l'Incarico vale.

**Fattura senza Rendiconto.** Per questo Incarico non c'è Rendiconto. Alla fine di ogni mese
il Professionista emette a rebase fattura elettronica per il Compenso del mese, con i dati e
il codice destinatario indicati nel Contratto quadro. La fattura non dipende da rendiconti, da
approvazioni di rebase o dei Clienti, né da altri termini di verifica, e rebase non ne
sospende il pagamento per contestazioni dei Clienti. Se rebase lo chiede, il Professionista
le invia un breve riepilogo delle attività svolte nel mese. Il riepilogo serve solo a
informare rebase e i Clienti e non condiziona la fattura né il Compenso.{{else}}Il Compenso è concordato a partire dalla tariffa giornaliera che il Professionista ha
chiesto (articolo 5 del Contratto quadro). Il Professionista invia il Rendiconto e
fattura a rebase come dice l'articolo 6 del Contratto quadro.{{/if}}
{{#if professionista.forfettario}}
**Regime forfettario.** Il Professionista applica il regime forfettario: il Compenso è
un'operazione effettuata ai sensi dell'art. 1, commi 54-89, L. 190/2014 e s.m.i., non
soggetta a IVA né a ritenuta d'acconto, e rebase lo paga per intero.
{{/if}}
<!-- REB-979: the pay-on-collection clause was written on 2026-11-09 and awaits the overall legal review of the contracts. -->

{{#if contratto.a_canone}}{{else}}{{se giorni-incasso}}

**Pagamento a incasso.** Il termine della riga «Pagamento» decorre dal pagamento del
Cliente: rebase paga il Compenso quando sono passati i giorni indicati nella riga,
contati dal giorno in cui il Cliente ha saldato rebase per lo stesso lavoro. Quel
pagamento decide solo quando rebase paga, non se paga: se il Cliente paga in ritardo o
non paga, rebase paga entro 60 giorni dal ricevimento della fattura e il rischio resta
di rebase. Con questa Lettera le Parti convengono questo termine per questo Incarico; se
il Contratto quadro firmato non lo prevede ancora, vale come eccezione all'articolo 7.2
del Contratto quadro.

{{fine se}}{{/if}}

{{#if contratto.a_canone}}{{else}}**Consuntivazione.** Il Professionista registra le ore lavorate per l'incarico in
PigroCRM, nel progetto che rebase predispone nel suo spazio all'avvio dell'incarico, con
cadenza almeno settimanale e comunque prima di ogni fattura. rebase legge le ore di quel
progetto per rendicontare l'incarico al Cliente e per riscontrare le fatture del
Professionista, e non accede ad altro dello spazio.

{{/if}}## 6. Preavviso

Ciascuna Parte può recedere dall'Incarico con {{#if contratto.con_preavviso}}{{contratto.preavviso}} di preavviso{{else}}{{giorni-preavviso}} giorni di preavviso{{/if}}
(articolo 10 del Contratto quadro).{{#if contratto.a_canone}} Il Compenso è dovuto fino all'ultimo giorno di preavviso,
in proporzione ai giorni di calendario. Se rebase chiude l'Incarico prima che il preavviso
scada, paga al Professionista, al posto delle giornate dell'articolo 10.2 del Contratto
quadro, il Compenso del preavviso mancante, in proporzione ai giorni di calendario.{{/if}}

## 7. Dati personali

- **Il Professionista tratta dati personali di cui il Cliente è titolare:**
  {{dati-personali}}.
- **Natura e finalità del trattamento:** {{dati-finalita}}.
- **Categorie di dati:** {{dati-categorie}}.
- **Categorie di interessati:** {{dati-interessati}}.
- **Autorizzazione scritta del Cliente alla nomina:** {{dati-autorizzazione}}.

Se il Professionista tratta questi dati, con questa Lettera rebase lo nomina
sub-responsabile del trattamento per la durata dell'Incarico, alle condizioni
dell'Allegato A del Contratto quadro.

## 8. Condizioni particolari

- **Esclusiva verso {{#if contratto.a_canone}}i Clienti{{else}}il Cliente{{/if}}:** {{esclusiva}}.
- **Citazione nel portfolio:** {{portfolio}}.
- **Assicurazione di responsabilità civile professionale:** {{assicurazione}}.
- **Segnalato da:** {{azienda-segnalata-da}}.
- **Altro:** {{altre-condizioni}}.

## 9. Rapporti precedenti con {{#if contratto.a_canone}}i Clienti{{else}}il Cliente{{/if}}

Il Professionista dichiara, secondo l'articolo 3.3 del Contratto quadro:
{{rapporti-precedenti}}.

## Firme

Luogo e data: {{luogo-firma}}, {{data-firma}}

| Per rebase                           | Il Professionista                    |
|--------------------------------------|--------------------------------------|
| {{rebase-rappresentante}}            | {{professionista-nome}}              |
| {{firma-rebase}}                     | {{firma-professionista}}             |
