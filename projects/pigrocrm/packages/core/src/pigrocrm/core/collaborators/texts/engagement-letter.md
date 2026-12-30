---
title: Lettera di incarico
subtitle: "n. {{numero}}, secondo il Contratto quadro firmato il {{data-contratto-quadro}}"
version: "1.3"
date: 30 dicembre 2026
status: final
---

Tra **{{rebase-ragione-sociale}}** («**rebase**») e **{{professionista-nome}}**, partita
IVA {{professionista-piva}} (il «**Professionista**»), che hanno firmato il Contratto
quadro il {{data-contratto-quadro}}, si conviene l'Incarico descritto qui sotto. Le
parole con l'iniziale maiuscola hanno il significato che dà loro il Contratto quadro,
che vale per tutto ciò che questa Lettera non dice.

## 1. Cliente

{{cliente-ragione-sociale}}, partita IVA {{cliente-piva}}, con sede in
{{cliente-sede}}.

## 2. Attività

**Ruolo:** {{ruolo}}.

**Cosa fa il Professionista:** {{attivita}}

**Risultati da consegnare** (solo per un Incarico a corpo): {{risultati}}

**Come il Cliente accetta i risultati** (solo per un Incarico a corpo): {{accettazione}}

## 3. Tempi e impegno

- **Inizio:** {{data-inizio}}.
- **Fine prevista:** {{data-fine}}.
- **Impegno:** {{impegno}}.
- **Periodo iniziale di verifica:** {{periodo-verifica}}.

## 4. Modalità di lavoro

- **Luogo:** {{luogo}}.
- **Coordinamento concordato con il Cliente:** {{coordinamento}}.
- **Referente del Cliente:** {{referente-cliente}}.
- **Referente di rebase:** {{referente-rebase}}.

Il Professionista organizza autonomamente la propria attività (articolo 4 del Contratto
quadro). Il coordinamento qui sopra è stabilito di comune accordo ed è il solo previsto.

## 5. Condizioni economiche

| Voce                          | Condizione                                                       |
|-------------------------------|------------------------------------------------------------------|
| Modalità                      | {{modalita}}                                                     |
| {{#if professionista.forfettario}}Compenso{{else}}Compenso, IVA esclusa{{/if}} | {{compenso}} {{unita}}                                           |
| Lavoro festivo o fuori fascia | {{lavoro-extra}}                                                 |
| Spese                         | {{spese}}                                                        |
| Pagamento                     | {{termine-pagamento}}                                            |
| Fatture, solo a corpo         | {{scadenze-fatturazione}}                                        |

Il Compenso è concordato a partire dalla tariffa giornaliera che il Professionista ha
chiesto (articolo 5 del Contratto quadro). Il Professionista invia il Rendiconto e
fattura a rebase come dice l'articolo 6 del Contratto quadro.
{{#if professionista.forfettario}}
**Regime forfettario.** Il Professionista applica il regime forfettario: il Compenso è
un'operazione effettuata ai sensi dell'art. 1, commi 54-89, L. 190/2014 e s.m.i., non
soggetta a IVA né a ritenuta d'acconto, e rebase lo paga per intero.
{{/if}}
<!-- REB-979: the pay-on-collection clause was written on 2026-11-09 and awaits the overall legal review of the contracts. -->

{{se giorni-incasso}}

**Pagamento a incasso.** Il termine della riga «Pagamento» decorre dal pagamento del
Cliente: rebase paga il Compenso quando sono passati i giorni indicati nella riga,
contati dal giorno in cui il Cliente ha saldato rebase per lo stesso lavoro. Quel
pagamento decide solo quando rebase paga, non se paga: se il Cliente paga in ritardo o
non paga, rebase paga entro 60 giorni dal ricevimento della fattura e il rischio resta
di rebase. Con questa Lettera le Parti convengono questo termine per questo Incarico; se
il Contratto quadro firmato non lo prevede ancora, vale come eccezione all'articolo 7.2
del Contratto quadro.

{{fine se}}

**Consuntivazione.** Il Professionista registra le ore lavorate per l'incarico in
PigroCRM, nel progetto che rebase predispone nel suo spazio all'avvio dell'incarico, con
cadenza almeno settimanale e comunque prima di ogni fattura. rebase legge le ore di quel
progetto per rendicontare l'incarico al Cliente e per riscontrare le fatture del
Professionista, e non accede ad altro dello spazio.

## 6. Preavviso

Ciascuna Parte può recedere dall'Incarico con {{giorni-preavviso}} giorni di preavviso
(articolo 10 del Contratto quadro).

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

- **Esclusiva verso il Cliente:** {{esclusiva}}.
- **Citazione nel portfolio:** {{portfolio}}.
- **Assicurazione di responsabilità civile professionale:** {{assicurazione}}.
- **Segnalato da:** {{azienda-segnalata-da}}.
- **Altro:** {{altre-condizioni}}.

## 9. Rapporti precedenti con il Cliente

Il Professionista dichiara, secondo l'articolo 3.3 del Contratto quadro:
{{rapporti-precedenti}}.

## Firme

Luogo e data: {{luogo-firma}}, {{data-firma}}

| Per rebase                           | Il Professionista                    |
|--------------------------------------|--------------------------------------|
| {{rebase-rappresentante}}            | {{professionista-nome}}              |
| {{firma-rebase}}                     | {{firma-professionista}}             |
