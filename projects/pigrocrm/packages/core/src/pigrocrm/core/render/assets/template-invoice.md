```{=typst}
#set text(font: "Inter", size: 9pt, fill: ink, number-type: "lining")
#set par(leading: 0.55em)
// Tabular figures where numbers stack (the band, the amount columns, the totals), never
// in running text: Inter's tabular hyphen would space out `PROV-2026-0001` and `1-2`.
#show table.cell: it => if it.x > 0 { set text(number-width: "tabular"); it } else { it }

#grid(
  columns: (1fr, auto),
  align: (left + top, right + top),
  emitter,
  [
    #align(right)[
      #text(size: 9pt, fill: muted)[{{fattura.etichetta}}]
      #v(1pt)
      #text(size: 18pt, weight: "semibold")[{{fattura.numero}}]
      {{#if fattura.dichiarazione_documento}}
      #v(4pt)
      #box(stroke: 0.75pt + ink, inset: (x: 5pt, y: 3pt), radius: 2pt)[#text(size: 7pt, weight: "semibold", tracking: 0.04em)[{{fattura.dichiarazione_documento}}]]
      {{/if}}
    ]
  ],
)

#v(16pt)
#block(fill: tint, stroke: 0.5pt + hairline, radius: 3pt, inset: (x: 12pt, y: 11pt), width: 100%)[
  #set text(number-width: "tabular")
  #grid(
    // Every cell as wide as its content and the free width shared between them, so an
    // eight-figure amount and a full IBAN still fit on one line each.
    columns: (auto, auto, auto, auto),
    column-gutter: 1fr,
    row-gutter: 5pt,
    align: (left + bottom),
    caption[Totale da pagare], caption[Data], caption[Scadenza], caption[{{pagamento.titolo_banda}}],
    text(size: 19pt, weight: "semibold")[{{fattura.netto}}],
    text(size: 11pt, weight: "medium")[{{fattura.data}}],
    text(size: 11pt, weight: "medium")[{{fattura.data_scadenza}}],
    text(size: 9pt, weight: "medium")[{{pagamento.valore_banda}}],
  )
]

#v(18pt)
#grid(
  columns: (1fr, 1fr),
  column-gutter: 14pt,
  [
    #caption[Cliente]
    #v(4pt)
    #text(size: 10pt, weight: "semibold")[{{cliente.ragione_sociale}}]
    #v(2pt)
    #stack(
      spacing: 3pt,
      {{#if cliente.indirizzo_display}}text(size: 8.5pt, fill: muted)[{{cliente.indirizzo_display}}],{{/if}}
      {{#if cliente.riga_fiscale}}text(size: 8.5pt, fill: muted)[{{cliente.riga_fiscale}}],{{/if}}
      {{#if cliente.riga_recapiti}}text(size: 8.5pt, fill: muted)[{{cliente.riga_recapiti}}],{{/if}}
    )
  ],
  [
    #caption[Dettagli]
    #v(4pt)
    #stack(
      spacing: 4pt,
      {{#if pagamento.descrizione}}text(size: 8.5pt)[Pagamento: {{pagamento.descrizione}}],{{/if}}
      {{#if fattura.periodo_competenza}}text(size: 8.5pt)[Periodo di competenza: {{fattura.periodo_competenza}}],{{/if}}
      {{#if fattura.riferimento_ordine}}text(size: 8.5pt)[Riferimento ordine: {{fattura.riferimento_ordine}}],{{/if}}
    )
  ],
)

#v(20pt)
#table(
  columns: (1fr, auto, auto, auto, auto),
  align: (left, right, right, right, right),
  inset: (x: 6pt, y: 7pt),
  fill: (x, y) => if y == 0 { tint },
  stroke: (x, y) => (bottom: 0.5pt + hairline, top: if y == 0 { 0.5pt + hairline }),
  table.header(
    text(size: 7.5pt, weight: "semibold", fill: muted)[Descrizione],
    text(size: 7.5pt, weight: "semibold", fill: muted)[Q.tà],
    text(size: 7.5pt, weight: "semibold", fill: muted)[Prezzo],
    text(size: 7.5pt, weight: "semibold", fill: muted)[IVA],
    text(size: 7.5pt, weight: "semibold", fill: muted)[Importo],
  ),
  {{#each righe}}[{{descrizione}}{{#if sconto}} #linebreak() #text(size: 7.5pt, fill: muted)[{{sconto}}]{{/if}}], [{{quantita}}], [{{prezzo_unitario}}], [{{iva}}], [{{prezzo_totale}}],{{/each}}
)

#v(10pt)
#align(right)[
  #block(width: 70mm)[
    #set text(number-width: "tabular")
    #grid(
      columns: (1fr, auto),
      row-gutter: 7pt,
      column-gutter: 16pt,
      align: (right, right),
      {{#if fattura.mostra_totali}}text(fill: muted)[Imponibile], [{{fattura.imponibile}}],
      text(fill: muted)[Imposta], [{{fattura.imposta}}],{{/if}}
      text(size: 10pt, weight: "semibold")[Totale documento], text(size: 10pt, weight: "semibold")[{{fattura.totale}}],
      {{#if fattura.ritenuta}}text(fill: muted)[Ritenuta d'acconto], [-{{fattura.ritenuta}}],{{/if}}
      {{#if fattura.iva_scissione}}text(fill: muted)[IVA versata dal cliente (scissione dei pagamenti)], [-{{fattura.iva_scissione}}],{{/if}}
      {{#if fattura.mostra_netto}}text(size: 10pt, weight: "semibold")[Netto a pagare], text(size: 10pt, weight: "semibold")[{{fattura.netto}}],{{/if}}
    )
  ]
]

#v(1fr)
// The declarations at the foot, under a rule only when there is at least one: a proforma
// of the ordinary regime has none.
#let foot = (
  {{#if fattura.dichiarazione_regime}}[{{fattura.dichiarazione_regime}}],{{/if}}
  {{#if fattura.dichiarazione_bollo}}[{{fattura.dichiarazione_bollo}}],{{/if}}
  {{#if fattura.dichiarazione_copia}}[{{fattura.dichiarazione_copia}}],{{/if}}
)
#if foot.len() > 0 {
  line(length: 100%, stroke: 0.5pt + hairline)
  v(4pt)
  set text(size: 7.5pt, fill: muted)
  stack(spacing: 4pt, ..foot)
}
```
