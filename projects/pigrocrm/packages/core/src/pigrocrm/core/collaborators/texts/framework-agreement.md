---
title: "{{#if contratto.a_canone}}Contratto di collaborazione{{else}}Contratto quadro{{/if}}"
subtitle: "{{#if contratto.a_canone}}Una collaborazione continuativa a compenso fisso mensile tramite rebase{{else}}Le regole di ogni lavoro che un membro della community svolge tramite rebase{{/if}}"
version: "1.2"
date: 30 dicembre 2026
status: final
---

Tra **{{rebase-ragione-sociale}}**, con sede in {{rebase-sede}}, codice fiscale
{{rebase-cf}}, partita IVA {{rebase-piva}}, codice destinatario per la fatturazione
elettronica {{rebase-codice-destinatario}}, PEC {{rebase-pec}}, in persona di
{{rebase-rappresentante}} («**rebase**»)

e **{{professionista-nome}}**, codice fiscale {{professionista-cf}}, partita IVA
{{professionista-piva}}, con domicilio professionale in {{professionista-domicilio}},
email {{professionista-email}}, PEC {{professionista-pec}} (il «**Professionista**»),

insieme le «**Parti**».

**Segnalato da:** {{segnalato-da}}.

## Premesse

A. rebase gestisce la community di freelance raccolta su letsrebase.com: developer, AI
engineer, CTO e fractional CTO che lavorano in proprio. Quando un'azienda cerca una di
queste figure, rebase le presenta i membri adatti e, se l'azienda lo chiede, assume il
lavoro a proprio nome e ne affida l'esecuzione a un membro.

{{#if contratto.a_canone}}B. Il Professionista lavora in proprio, con partita IVA, ha l'esperienza e
l'organizzazione per svolgere le attività descritte nel Contratto ed è membro della community.

C. Le Parti vogliono regolare una collaborazione continuativa, per un periodo determinato e
a compenso fisso mensile, nell'ambito descritto all'articolo 2.

D. Il compenso è un importo fisso mensile, che non dipende dalle giornate o dalle ore
lavorate.{{else}}B. Il Professionista lavora in proprio, con partita IVA, ha l'esperienza e
l'organizzazione per svolgere le attività che accetterà ed è membro della community.

C. Le Parti vogliono fissare una volta sola le regole che valgono per ogni lavoro che il
Professionista svolgerà tramite rebase. Ogni lavoro sarà descritto in una lettera di
incarico, con il cliente, le attività, i tempi e i numeri.

D. Il compenso di ogni lavoro è concordato con il Professionista a partire dalla
tariffa giornaliera che lui stesso chiede.{{/if}}

Tutto ciò premesso, le Parti convengono quanto segue.

## 1. Definizioni

Nel Contratto le parole che seguono, scritte con l'iniziale maiuscola, hanno questo
significato.

- **Contratto**: {{#if contratto.a_canone}}questo contratto, con l'Allegato A e le eventuali
  Lettere di incarico che lo integrano.{{else}}questo contratto quadro, con l'Allegato A. Ogni
  Lettera di incarico firmata lo integra per il proprio Incarico.{{/if}}
- **Cliente**: l'azienda o l'ente per cui rebase svolge il lavoro affidato al
  Professionista.
- **Azienda presentata**: un'azienda o un ente a cui rebase presenta il Professionista,
  per email o nell'Area riservata, anche se poi l'Incarico non nasce. Un Cliente è
  sempre anche un'Azienda presentata.
- **Incarico**: {{#if contratto.a_canone}}le attività che il Professionista svolge
  nell'Ambito, per un Cliente o per rebase.
- **Ambito**: le attività e i Clienti indicati all'articolo 2.2.
- **Lettera di incarico**: l'eventuale accordo scritto, anche per email, che fissa
  condizioni particolari di un Incarico, per esempio il coordinamento con un Cliente o
  il trattamento di dati personali. Non serve per svolgere le attività dell'Ambito.
- **Compenso**: il compenso fisso mensile che rebase paga al Professionista secondo
  l'articolo 5.{{else}}un singolo lavoro che il Professionista svolge per un Cliente
  tramite rebase.
- **Lettera di incarico**: il documento che descrive un Incarico e ne fissa le
  condizioni particolari.
- **Compenso**: quanto rebase paga al Professionista per un Incarico, a giornata, a ora
  o a corpo, come indicato nella Lettera di incarico.{{/if}}
- **Area riservata**: la sezione di letsrebase.com/hub a cui il Professionista accede
  con il proprio account.
{{#if contratto.a_canone}}{{else}}- **Rendiconto**: il riepilogo mensile delle giornate o delle ore lavorate su un
  Incarico.
{{/if}}- **Lavori**: tutto ciò che il Professionista realizza per un Incarico: codice,
  documentazione, progetti, analisi, configurazioni e ogni altro materiale.
- **Informazioni riservate**: ciò che il Professionista viene a sapere per un Incarico e
  che non è pubblico, comprese le informazioni tecniche e commerciali del Cliente e di
  rebase, i dati personali e le condizioni economiche dell'Incarico.

## 2. Oggetto

{{#if contratto.a_canone}}2.1 Con il Contratto il Professionista mette a disposizione di rebase la propria
attività professionale per le attività dell'Ambito, per tutta la durata del Contratto, e
rebase gli paga il Compenso fisso mensile dell'articolo 5.

2.2 L'Ambito della collaborazione è: {{contratto.ambito}}.{{else}}2.1 Il Contratto regola tutti gli Incarichi che rebase propone al Professionista e che
il Professionista accetta. Le condizioni di ciascun Incarico sono nella sua Lettera di
incarico.{{#if contratto.con_ambito}} Gli Incarichi riguardano in particolare:
{{contratto.ambito}}.{{/if}}

2.2 Il Contratto non obbliga rebase a proporre Incarichi, né il Professionista ad
accettarli. Il Professionista può rifiutare una proposta senza spiegarne il motivo e
senza conseguenze sulla sua partecipazione alla community.{{/if}}

2.3 Non c'è esclusiva, in nessuna delle due direzioni. Il Professionista può lavorare
per chiunque, anche tramite altre piattaforme o altri intermediari, e rebase può
proporre ai propri Clienti qualunque membro della community. Un obbligo di esclusiva
verso un singolo Cliente vale solo se la Lettera di incarico lo prevede espressamente.

2.4 Se una Lettera di incarico dice qualcosa di diverso dal Contratto, vale la Lettera
di incarico, solo per quell'Incarico e solo sul punto che deroga espressamente.

{{#if contratto.a_canone}}## 3. Come si assegnano le attività

3.1 rebase indica al Professionista per iscritto, anche per email o nell'Area riservata,
le attività dell'Ambito da svolgere e i Clienti per cui svolgerle. Il Professionista le
organizza in autonomia, secondo l'articolo 4.

3.2 Le attività dell'Ambito non richiedono una Lettera di incarico. Un lavoro fuori
dall'Ambito si svolge solo se entrambe le Parti lo accettano per iscritto, anche per
email, con le condizioni che concordano.

3.3 Quando rebase gli presenta un'azienda, il Professionista le dichiara entro sette
giorni se ha lavorato con quell'azienda, in qualunque forma, nei 24 mesi precedenti.
Serve all'articolo 12.

3.4 Una modifica del Contratto (Ambito, durata, Compenso) vale solo se entrambe le Parti
la accettano per iscritto, anche per email. Se un Cliente chiede al Professionista
attività fuori dall'Ambito, il Professionista le segnala a rebase prima di svolgerle.{{else}}## 3. Come nasce un Incarico

3.1 rebase propone l'Incarico al Professionista per iscritto, per email o nell'Area
riservata, indicando almeno il Cliente, le attività, i tempi previsti e il Compenso.

3.2 L'Incarico nasce quando entrambe le Parti hanno firmato la Lettera di incarico.
Prima di quel momento nessuna delle due è obbligata, anche se il Professionista ha già
incontrato il Cliente.

3.3 Quando rebase gli presenta un'azienda, il Professionista le dichiara entro sette
giorni se ha lavorato con quell'azienda, in qualunque forma, nei 24 mesi precedenti. Se
l'Incarico nasce, la dichiarazione è riportata nella Lettera di incarico. Serve
all'articolo 12.

3.4 Una modifica a un Incarico in corso (attività, durata, impegno, Compenso)
vale solo se entrambe le Parti la accettano per iscritto, anche per email. Se il
Cliente chiede al Professionista attività diverse o ulteriori, il Professionista le
segnala a rebase prima di svolgerle, perché vanno concordate con il Cliente e pagate.{{/if}}

## 4. Autonomia

4.1 Il Professionista svolge ogni Incarico come lavoratore autonomo, secondo gli
articoli 2222 e seguenti del codice civile e, per le prestazioni intellettuali, gli
articoli 2229 e seguenti. Tra le Parti, e tra il Professionista e il Cliente, non nasce
alcun rapporto di lavoro subordinato.

4.2 Il Professionista organizza autonomamente la propria attività: tempi, luogo e
strumenti. Si coordina con il Cliente solo secondo le modalità stabilite di comune
accordo{{#if contratto.a_canone}}, anche per email{{else}} nella Lettera di incarico{{/if}}, per esempio un incontro di allineamento o giornate in
sede concordate. Né il Cliente né rebase gli impongono orari o esercitano su di lui un
potere direttivo o disciplinare.

4.3 Il Professionista lavora con strumenti propri. Se per ragioni di sicurezza il
Cliente fornisce account, dispositivi o accessi, il Professionista li usa solo per
l'Incarico e li restituisce alla fine.

4.4 L'Incarico è personale. Il Professionista non può farsi sostituire né affidare
parti del lavoro ad altri senza il consenso scritto di rebase. Se il consenso c'è, il
Professionista risponde di chi ha coinvolto come di sé stesso.

4.5 Il Professionista non rappresenta rebase né il Cliente e non può prendere impegni
in loro nome.

## 5. Compenso

{{#if contratto.a_canone}}5.1 Per la collaborazione rebase paga al Professionista un compenso fisso di
{{contratto.compenso_mensile}} al mese, per {{contratto.mesi}}, pari a
{{contratto.compenso_totale}} in tutto. Il Compenso non dipende dalle giornate o dalle
ore lavorate né dal numero delle attività svolte.

5.2 Il Compenso non cambia per tutta la durata del Contratto, salvo un accordo scritto
secondo l'articolo 3.4.

5.3 Le condizioni economiche che rebase concorda con i Clienti sono accordi separati tra
rebase e ciascun Cliente, e non modificano il Compenso.

5.4 Il Compenso matura mese per mese. Per un mese in cui il Contratto vale solo in parte,
perché inizia o finisce durante il mese, il Compenso si paga in proporzione ai giorni di
calendario in cui il Contratto vale.{{else}}5.1 Il Professionista indica a rebase la tariffa giornaliera che chiede, nell'Area
riservata o quando riceve una proposta. Il Compenso di ogni Incarico è concordato con lui
a partire da quella tariffa ed è indicato nella Lettera di incarico.

5.2 Il Compenso non cambia per tutta la durata dell'Incarico, salvo un accordo scritto
secondo l'articolo 3.4.

5.3 Le condizioni economiche che rebase concorda con il Cliente sono un accordo separato
tra rebase e il Cliente, e non modificano il Compenso.

5.4 Il Compenso è a giornata, a ora o a corpo, come dice la Lettera di incarico. Una
giornata vale otto ore; le frazioni di giornata si pagano in proporzione, fino a una
giornata per ciascun giorno di calendario. Il lavoro nei giorni festivi o fuori dalla
fascia 8-20 si svolge solo se il Professionista è d'accordo, e si paga come indica la
Lettera di incarico.{{/if}}

{{#if professionista.forfettario}}5.5 Il Professionista applica il regime forfettario: ogni sua prestazione è
un'operazione effettuata ai sensi dell'art. 1, commi 54-89, L. 190/2014 e s.m.i., non
soggetta a IVA né a ritenuta d'acconto. Il Compenso è quindi l'importo che rebase gli paga
per intero, senza IVA e senza ritenuta. La rivalsa previdenziale, se il Professionista la
applica, è compresa nel Compenso.{{else}}5.5 Il Compenso è al netto dell'IVA, se dovuta. La rivalsa previdenziale, se il
Professionista la applica, è compresa nel Compenso.{{/if}}

5.6 Le spese (viaggi, trasferte, licenze) sono rimborsate solo se rebase le ha
autorizzate per iscritto prima che siano sostenute, e se sono documentate in fattura.
Il tempo di viaggio non è tempo di lavoro, salvo che la Lettera di incarico dica
altrimenti.

{{#if contratto.a_canone}}## 6. Fattura

6.1 Alla fine di ogni mese il Professionista emette a rebase fattura elettronica per il
Compenso del mese, con i dati e il codice destinatario indicati in apertura. La fattura
non dipende da rendiconti, da approvazioni di rebase o dei Clienti, né da altri termini
di verifica.

6.2 Se rebase lo chiede, il Professionista le invia un breve riepilogo delle attività
svolte nel mese. Il riepilogo serve solo a informare rebase e i Clienti e non condiziona
la fattura né il Compenso.

{{#if professionista.forfettario}}6.3 Ogni fattura riporta la dicitura «Operazione effettuata ai sensi dell'art. 1, commi
54-89, L. 190/2014 e s.m.i., non soggetta a IVA né a ritenuta d'acconto». rebase non
applica la ritenuta d'acconto, come prevede l'articolo 1, comma 67, della stessa legge.
Il Professionista avvisa subito rebase per iscritto se esce dal regime forfettario, e
da quel momento le fatture seguono il nuovo regime.{{else}}6.3 rebase opera la ritenuta d'acconto quando la legge la prevede. Il Professionista
indica nell'Area riservata il proprio regime fiscale e lo tiene aggiornato.{{/if}}{{else}}## 6. Rendiconto e fattura

6.1 Per gli Incarichi a giornata o a ora, entro il terzo giorno lavorativo di ogni mese
il Professionista invia a rebase il Rendiconto del mese precedente, nell'Area riservata
o nel modo indicato da rebase, con le giornate o le ore lavorate e una breve
descrizione delle attività.

6.2 rebase sottopone il Rendiconto al Cliente e comunica l'esito al Professionista entro
sette giorni lavorativi dal ricevimento. Se in quel termine non arriva una
contestazione motivata, il Rendiconto si considera approvato. Se il Cliente contesta una
parte del Rendiconto, rebase lo dice subito al Professionista, con i motivi, e la parte
non contestata si fattura comunque.

6.3 Approvato il Rendiconto, il Professionista emette a rebase fattura elettronica, con i
dati e il codice destinatario indicati in apertura, per il Compenso del mese. Per gli Incarichi a corpo fattura alle scadenze indicate nella
Lettera di incarico, dopo che il Cliente ha accettato i risultati o, se non arriva una
contestazione motivata, dieci giorni lavorativi dopo la consegna.

{{#if professionista.forfettario}}6.4 Il Professionista applica il regime forfettario e ogni fattura riporta la dicitura
«Operazione effettuata ai sensi dell'art. 1, commi 54-89, L. 190/2014 e s.m.i., non
soggetta a IVA né a ritenuta d'acconto»: rebase non applica la ritenuta d'acconto, come
prevede l'articolo 1, comma 67, della stessa legge. Il Professionista avvisa subito
rebase per iscritto se esce dal regime forfettario, e lo indica nell'Area
riservata.{{else}}6.4 rebase opera la ritenuta d'acconto quando la legge la prevede. Il Professionista
indica nell'Area riservata il proprio regime fiscale e lo tiene aggiornato.{{/if}}{{/if}}

## 7. Pagamento

{{#if contratto.a_canone}}7.1 rebase paga ogni fattura con bonifico a {{contratto.termine_pagamento}}{{#if contratto.termine_concordato}}.{{else}}, e in
ogni caso entro 60 giorni dal ricevimento della fattura, come prevede l'articolo 3 della
legge 81/2017.{{/if}}{{else}}7.1 rebase paga ogni fattura con bonifico a {{contratto.termine_pagamento}}, salvo che
la Lettera di incarico indichi un altro termine{{#if contratto.termine_concordato}}.{{else}}, e in ogni caso entro 60 giorni dal
ricevimento della fattura, come prevede l'articolo 3 della legge 81/2017.{{/if}}{{/if}}

<!-- REB-979: the sentence on a letter that waits for the client was written on 2026-11-09 and awaits the overall legal review of the contracts. -->

{{#if contratto.a_canone}}7.2 Il pagamento al Professionista non dipende dal pagamento dei Clienti: se un Cliente
paga in ritardo o non paga, il rischio è di rebase.{{else}}7.2 Il pagamento al Professionista non dipende dal pagamento del Cliente: se il Cliente
paga in ritardo o non paga, il rischio è di rebase. La Lettera di incarico può però
legare il termine di pagamento a quello del Cliente, indicando che rebase paga un certo
numero di giorni dopo che il Cliente ha saldato rebase per lo stesso lavoro: anche in quel
caso rebase paga entro 60 giorni dal ricevimento della fattura (articolo 7.1) e il
rischio resta di rebase.{{/if}}

7.3 Sulle somme pagate in ritardo maturano gli interessi di mora previsti dal decreto
legislativo 231/2002.

{{#if contratto.a_canone}}{{else}}7.4 rebase può sospendere il pagamento solo della parte di Compenso che il Cliente ha
contestato per iscritto, e solo per il tempo necessario a chiarire la contestazione. Ne
informa il Professionista per iscritto, con i motivi. La parte non contestata si paga
alla scadenza.

{{/if}}## 8. Come si lavora

{{#if contratto.a_canone}}8.1 Il Professionista svolge le attività dell'Ambito con la diligenza e la competenza
che la natura della prestazione richiede (articolo 1176 del codice civile). Si impegna a
lavorare bene, non a garantire un risultato.{{else}}8.1 Il Professionista svolge l'Incarico con la diligenza e la competenza che la natura
della prestazione richiede (articolo 1176 del codice civile). Negli Incarichi a
giornata o a ora si impegna a lavorare bene, non a garantire un risultato; negli
Incarichi a corpo risponde dei risultati descritti nella Lettera di incarico.{{/if}}

8.2 Il Professionista rispetta le regole del Cliente sulla sicurezza informatica,
sull'accesso ai sistemi e sui luoghi di lavoro che il Cliente o rebase gli comunicano.

8.3 Il Professionista può usare strumenti di intelligenza artificiale nel proprio
lavoro, rispettando le regole del Cliente. Non inserisce Informazioni riservate in
servizi che le conservano o le usano per addestrare modelli, salvo che il Cliente lo
abbia autorizzato.

8.4 Il Professionista avvisa rebase senza ritardo di tutto ciò che può incidere
sull'Incarico: un ritardo, un'assenza prevista, un problema con il Cliente, una
contestazione, un conflitto di interessi.

8.5 rebase segue l'Incarico dall'inizio alla fine. È il riferimento del Professionista
per ogni questione con il Cliente, gli riferisce ciò che il Cliente dice del suo lavoro
e interviene quando serve.

8.6 I ritardi causati dal Cliente, per esempio accessi, dati o decisioni che non
arrivano, non sono imputabili al Professionista e spostano le scadenze di un tempo
corrispondente.

## 9. Durata e recesso dal Contratto

9.1 Il Contratto dura {{contratto.durata}}{{#if contratto.rinnovo_automatico}} e si rinnova automaticamente per periodi di 12
mesi, salvo disdetta di una delle Parti comunicata almeno {{contratto.preavviso}} prima della scadenza,
come dice l'articolo 17.2.{{else}}. Alla scadenza cessa senza bisogno di disdetta e non si
rinnova automaticamente: un rinnovo vale solo se le Parti lo concordano per
iscritto.{{/if}}

9.2 Ciascuna Parte può recedere dal Contratto in qualunque momento con un preavviso di
{{contratto.preavviso}}, comunicato come dice l'articolo 17.2.{{#if contratto.a_canone}} Il Compenso è dovuto fino
all'ultimo giorno di preavviso, in proporzione ai giorni di calendario (articolo
5.4).{{/if}}

{{#if contratto.a_canone}}{{else}}9.3 Il recesso dal Contratto non chiude gli Incarichi in corso, che continuano fino alla
loro fine con le regole del Contratto, salvo che chi recede receda anche dall'Incarico
secondo l'articolo 10.

{{/if}}{{#if contratto.a_canone}}## 10. Fine del Contratto

10.1 Quando il Contratto finisce, per qualunque ragione, il Professionista ha diritto al
Compenso maturato fino all'ultimo giorno, in proporzione ai giorni di calendario
(articolo 5.4); nessuna Parte deve altro all'altra per il solo fatto della fine del
Contratto.

10.2 Il Professionista consegna il lavoro fatto fino a quel momento e, se rebase lo
chiede, dedica al passaggio di consegne fino a due giornate entro l'ultimo giorno del
Contratto, comprese nel Compenso.{{else}}## 10. Recesso da un Incarico

10.1 Ciascuna Parte può recedere da un Incarico con il preavviso indicato nella Lettera
di incarico o, se la Lettera non lo indica, con {{contratto.preavviso}} di preavviso.

10.2 Se il Cliente interrompe il progetto, rebase può chiudere l'Incarico prima che
scada il preavviso dell'articolo 10.1, pagando al Professionista il Compenso delle
giornate che avrebbe lavorato nel preavviso mancante, secondo l'impegno indicato nella
Lettera di incarico. Ne avvisa il Professionista appena lo sa. Ridurre l'impegno è una
modifica dell'Incarico e segue l'articolo 3.4.

10.3 Se la Lettera di incarico prevede un periodo iniziale di verifica, durante quel
periodo ciascuna Parte può chiudere l'Incarico con due giorni lavorativi di
preavviso.

10.4 Quando un Incarico si chiude, per qualunque ragione, il Professionista ha diritto
al Compenso per tutto il lavoro svolto fino all'ultimo giorno e, nel caso dell'articolo
10.2, a quello del preavviso mancante; nessuna Parte deve altro all'altra per il solo
fatto della chiusura. Il Professionista consegna il lavoro
fatto fino a quel momento e, se rebase lo chiede, dedica al passaggio di consegne fino
a due giornate, pagate.{{/if}}

## 11. Risoluzione

11.1 Ciascuna Parte può dichiarare risolto il Contratto, o il singolo Incarico, con una
comunicazione scritta, secondo l'articolo 1456 del codice civile, se l'altra:

a. viola gli obblighi di correttezza verso la community (articolo 12) o di riservatezza
   (articolo 13);
b. ha reso dichiarazioni false nel Contratto o in una Lettera di incarico;
c. nel caso di rebase, non paga un Compenso dovuto entro 30 giorni da un sollecito
   scritto.

11.2 Per ogni altro inadempimento importante, la Parte che lo subisce può intimare
all'altra di adempiere entro 15 giorni (articolo 1454 del codice civile). Se
l'inadempimento continua, il Contratto o l'Incarico si risolve.

11.3 La risoluzione non toglie il diritto al Compenso per il lavoro già svolto, né il
diritto al risarcimento del danno.

11.4 Se il Professionista perde la partita IVA o i requisiti per svolgere l'attività,
ciascuna Parte può recedere dal Contratto e dagli Incarichi in corso con effetto
immediato, e il Professionista ha diritto al Compenso per il lavoro già svolto.

## 12. Correttezza verso la community

12.1 Per i 12 mesi successivi alla presentazione di un'Azienda presentata o, se più
tardi, alla fine dell'ultimo Incarico presso di lei, il Professionista non lavora per
quell'azienda senza passare da rebase, né direttamente né tramite altri: una propria
società, un'altra piattaforma, un altro intermediario.

12.2 Se il Professionista vuole lavorare direttamente con un'Azienda presentata prima
della scadenza, lo dice a rebase e può farlo riconoscendole, fino alla scadenza, il
15% degli importi che fattura a quell'azienda, IVA esclusa. In alternativa rebase può
liberarlo per iscritto.

12.3 Il limite non vale per un'Azienda presentata con cui il Professionista aveva già
lavorato nei 24 mesi precedenti alla presentazione, se lo ha dichiarato come previsto
dall'articolo 3.3.

12.4 Se il Professionista lavora con un'Azienda presentata senza passare da rebase e
senza averlo detto, deve a rebase la percentuale dell'articolo 12.2 su tutti gli importi
fatturati a quell'azienda nel periodo dell'articolo 12.1, più una penale pari a
{{#if contratto.a_canone}}tre volte il Compenso mensile{{else}}tre volte il Compenso medio mensile dell'ultimo Incarico presso quell'azienda{{/if}}, e
comunque non inferiore a 5.000 euro, salvo il maggior danno.

12.5 A sua volta rebase, per tutta la durata del Contratto e nei 12 mesi successivi, non
presenta ad altri membri i clienti che il Professionista le ha fatto conoscere, senza il
suo consenso.

12.6 Fuori da questo articolo non ci sono altri divieti: il Professionista può lavorare
per chiunque, anche in concorrenza con rebase.

## 13. Riservatezza

13.1 Il Professionista usa le Informazioni riservate solo per l'Incarico e non le
comunica a nessuno, salvo a chi deve conoscerle per svolgerlo ed è vincolato allo
stesso obbligo.

13.2 Non sono riservate le informazioni che sono o diventano pubbliche senza colpa del
Professionista, che il Professionista conosceva già o riceve lecitamente da altri, o
che deve comunicare per legge o per ordine di un'autorità, nel qual caso avvisa prima
rebase quando è possibile.

13.3 L'obbligo dura per tutto il Contratto e per i tre anni successivi alla fine
dell'ultimo Incarico. Per i segreti commerciali e i dati personali dura finché restano
tali.

13.4 Alla fine di ogni Incarico il Professionista restituisce o cancella le Informazioni
riservate e i dati del Cliente, compresi quelli sui propri dispositivi, e se gli viene
chiesto lo conferma per iscritto. Conserva solo ciò che la legge gli impone di
conservare.

13.5 rebase tratta con la stessa riservatezza le informazioni sul Professionista: non
comunica il suo Compenso e le sue condizioni ad altri membri o a terzi, salvo al
Cliente per quanto serve all'Incarico.

## 14. Diritti sui Lavori

14.1 I diritti di utilizzazione economica sui Lavori realizzati per un Incarico passano
a rebase, che li trasferisce al Cliente, dal momento in cui il Professionista ha
ricevuto il Compenso per quei Lavori. Fino a quel momento rebase e il Cliente possono
usarli per le finalità dell'Incarico. Realizzare i Lavori è l'oggetto dell'Incarico e
il Compenso remunera anche questo trasferimento, come richiede l'articolo 4 della legge
81/2017.

14.2 Restano del Professionista le conoscenze e l'esperienza generali, e gli strumenti,
le librerie, i modelli e il codice che aveva prima dell'Incarico o che sviluppa fuori
da esso («Materiali preesistenti»). Se un Materiale preesistente entra nei Lavori, il
Professionista lo segnala prima di usarlo e concede al Cliente una licenza non
esclusiva, gratuita, perpetua e trasferibile a usarlo come parte dei Lavori.

14.3 Il software open source entra nei Lavori solo con licenze compatibili con l'uso
che il Cliente ne farà. Il Professionista indica quali componenti usa e con quale
licenza, quando il Cliente lo chiede.

14.4 Il Professionista garantisce che i Lavori sono originali e non violano diritti di
terzi, salvo per ciò che il Cliente o rebase gli hanno fornito.

14.5 Il Professionista può citare l'Incarico nel proprio curriculum e nel portfolio (il
nome del Cliente, il ruolo, le tecnologie, i risultati in termini generali) senza
rivelare Informazioni riservate, salvo che la Lettera di incarico lo escluda.

14.6 I diritti morali d'autore, che la legge non permette di cedere, restano del
Professionista.

## 15. Responsabilità e assicurazione

15.1 Ciascuna Parte risponde verso l'altra dei danni che causa non rispettando il
Contratto.

15.2 Per i danni causati con colpa lieve, la responsabilità del Professionista verso
rebase non supera{{#if contratto.a_canone}} il Compenso complessivo previsto dal Contratto o, se il
Contratto dura più di 12 mesi, il Compenso dei suoi primi 12 mesi{{else}}, per ciascun Incarico, il Compenso complessivo previsto dalla Lettera
di incarico o, se l'Incarico dura più di 12 mesi, il Compenso dei suoi primi 12 mesi{{/if}}. Il
limite non vale per il dolo e la colpa grave (articolo 1229 del codice civile), né per
le violazioni degli articoli 12, 13 e 16 e dell'Allegato A.

15.3 Il Professionista tiene indenne rebase dalle pretese di terzi che nascono da una
violazione della garanzia dell'articolo 14.4 o dai suoi obblighi fiscali e
previdenziali.

15.4 rebase consiglia al Professionista un'assicurazione di responsabilità civile
professionale. Diventa un obbligo, con il massimale indicato, se la Lettera di incarico
lo prevede.

## 16. Dati personali

16.1 rebase tratta i dati personali del Professionista come titolare del trattamento,
per gestire il Contratto e gli Incarichi e per gli obblighi di legge, come descritto
nell'informativa su letsrebase.com/privacy.

16.2 Se un Incarico comporta il trattamento di dati personali di cui il Cliente è
titolare, rebase è responsabile del trattamento per conto del Cliente e, con
l'autorizzazione scritta del Cliente, nomina il Professionista sub-responsabile secondo
l'articolo 28 del Regolamento (UE) 2016/679, alle condizioni dell'Allegato A. La nomina
avviene con la firma della Lettera di incarico, che indica la finalità del trattamento,
i dati e gli interessati.

## 17. Firma, comunicazioni e modifiche

17.1 Il Contratto e le Lettere di incarico si firmano nell'Area riservata, che registra
il testo firmato, la sua versione, la data, l'ora e l'account di chi firma, e ne
conserva una copia che entrambe le Parti possono scaricare. Le Parti accettano questa
firma elettronica come espressione valida del proprio consenso. Possono anche firmare
su carta o con firma digitale.

17.2 Le comunicazioni ordinarie avvengono per email: per rebase a ciao@letsrebase.com,
per il Professionista all'indirizzo del suo account nell'Area riservata. Recesso,
diffida e risoluzione si comunicano per PEC agli indirizzi indicati in apertura o, se
il Professionista non ha una PEC, per email con conferma di ricezione.

17.3 rebase può proporre una nuova versione del Contratto pubblicandola nell'Area
riservata almeno 30 giorni prima e indicando cosa cambia. La nuova versione vale per il
Professionista solo se la firma. Se non la firma, continua a valere la versione
precedente e ciascuna Parte può recedere secondo l'articolo 9.2. Gli Incarichi in corso
restano regolati dalla versione con cui sono stati firmati.

## 18. Legge applicabile e controversie

18.1 Il Contratto è regolato dalla legge italiana.

18.2 Prima di rivolgersi a un giudice, le Parti cercano un accordo, incontrandosi entro
15 giorni dalla richiesta scritta di una di loro.

18.3 Per ogni controversia è competente in via esclusiva il foro di Milano.

## 19. Disposizioni finali

19.1 Il Contratto, con le Lettere di incarico firmate, è l'intero accordo tra le Parti
sui temi che tratta e sostituisce ogni intesa precedente sugli stessi temi.

19.2 Se una clausola risulta invalida, le altre restano valide, e le Parti la
sostituiscono con una clausola valida che si avvicini il più possibile al suo scopo.

19.3 Il Professionista non può cedere il Contratto senza il consenso scritto di rebase.

19.4 Gli articoli 12, 13, 14, 15 e 16 e l'Allegato A continuano a valere anche dopo la
fine del Contratto, per il tempo che ciascuno indica.

## Firme

Luogo e data: {{luogo-firma}}, {{data-firma}}

| Per rebase                           | Il Professionista                    |
|--------------------------------------|--------------------------------------|
| {{rebase-rappresentante}}            | {{professionista-nome}}              |
| {{firma-rebase}}                     | {{firma-professionista}}             |

## Approvazione specifica

Secondo gli articoli 1341 e 1342 del codice civile, il Professionista approva
specificamente queste clausole:

- 4.4, divieto di farsi sostituire o di affidare il lavoro ad altri;
{{#if contratto.a_canone}}{{else}}- 7.4, sospensione del pagamento della parte di Compenso contestata dal Cliente;
{{/if}}{{#if contratto.rinnovo_automatico}}- 9.1, rinnovo automatico del Contratto ogni 12 mesi;
{{/if}}- 9.2, recesso di rebase dal Contratto con {{contratto.preavviso}} di preavviso;
{{#if contratto.a_canone}}- 10.1, esclusione di ogni altra somma, compreso il mancato guadagno, alla fine del
  Contratto;
{{else}}- 10.1, 10.2 e 10.3, recesso di rebase da un Incarico, anche prima della fine del
  preavviso e durante il periodo di verifica;
- 10.4, esclusione di ogni altra somma, compreso il mancato guadagno, alla chiusura di un
  Incarico;
{{/if}}- 11.1, risoluzione di diritto per le violazioni elencate;
- 12.1, 12.2 e 12.4, limiti al lavoro diretto con le Aziende presentate, percentuale
  dovuta e penale;
- 15.3, obbligo di tenere indenne rebase;
- 18.3, foro competente esclusivo;
- 19.3, divieto di cedere il Contratto.

Il Professionista: {{professionista-nome}}, firma {{firma-professionista}}

## Allegato A. Nomina a sub-responsabile del trattamento

Questo allegato vale per ogni Incarico la cui Lettera di incarico indica che il
Professionista tratta dati personali di cui il Cliente è titolare.

A.1 **Oggetto.** Con la firma della Lettera di incarico, rebase, responsabile del
trattamento per conto del Cliente, nomina il Professionista sub-responsabile secondo
l'articolo 28, paragrafo 4, del Regolamento (UE) 2016/679 («GDPR»), con
l'autorizzazione scritta del Cliente. La Lettera di incarico indica la natura e la
finalità del trattamento, le categorie di dati e di interessati e l'autorizzazione del
Cliente; il trattamento dura quanto l'Incarico.

A.2 **Istruzioni.** Il Professionista tratta i dati solo per svolgere l'Incarico e solo
secondo le istruzioni documentate di rebase e del Cliente, anche per quanto riguarda i
trasferimenti fuori dall'Unione europea, che non fa senza un'autorizzazione scritta. Se
ritiene che un'istruzione violi il GDPR, lo dice subito a rebase.

A.3 **Riservatezza.** Il Professionista tiene riservati i dati e, se con il consenso di
rebase coinvolge altre persone, le vincola per iscritto allo stesso obbligo.

A.4 **Sicurezza.** Il Professionista adotta misure adeguate al rischio (articolo 32 del
GDPR), e almeno queste: il disco dei dispositivi che usa è cifrato; l'accesso ai
dispositivi e ai servizi è protetto da password robuste e, dove disponibile, da un
secondo fattore; il sistema operativo e i programmi sono aggiornati e protetti dal
malware; i dati del Cliente sono tenuti separati da quelli di altri clienti e, quando è
possibile, restano sui sistemi del Cliente; nessuna copia finisce su servizi personali
o su strumenti non autorizzati dal Cliente, compresi quelli di intelligenza
artificiale.

A.5 **Altri sub-responsabili.** Il Professionista non affida il trattamento ad altri
senza l'autorizzazione scritta di rebase e del Cliente. Se è autorizzato, impone per
iscritto a chi coinvolge gli stessi obblighi di questo allegato e risponde verso rebase
del loro rispetto.

A.6 **Assistenza.** Il Professionista aiuta rebase e il Cliente a rispondere alle
richieste degli interessati, a garantire la sicurezza del trattamento, a gestire le
violazioni dei dati e, se serve, a svolgere la valutazione d'impatto (articoli da 32 a
36 del GDPR).

A.7 **Violazioni dei dati.** Il Professionista comunica a rebase ogni violazione dei
dati personali entro 24 ore da quando ne viene a conoscenza, con le informazioni che
ha, e la aiuta a gestirla.

A.8 **Fine del trattamento.** Alla fine dell'Incarico il Professionista cancella o
restituisce i dati, come sceglie il Cliente, e ne cancella le copie, salvo che la legge
ne imponga la conservazione.

A.9 **Verifiche.** Il Professionista mette a disposizione di rebase e del Cliente le
informazioni che servono a dimostrare il rispetto di questo allegato e consente
verifiche ragionevoli, con un preavviso adeguato.
