// The manuscript supplies every equation, caption, citation and measurement.
#let zh = sys.inputs.lang == "zh"
#let author = if zh { "rjaq 项目贡献者" } else { "rjaq contributors" }
#set document(title: sys.inputs.title, author: author)
#set page(paper: "a4", margin: (x: 26mm, top: 24mm, bottom: 25mm),
          numbering: "1", number-align: center)
#set text(font: ("New Computer Modern", "Noto Serif SC"), lang: sys.inputs.lang,
          size: 11pt)
#set par(justify: true, leading: if zh { 0.75em } else { 0.53em }, spacing: 0.78em)
#show link: set text(fill: rgb("#173c67"))

#show title: it => block(width: 100%, above: 0pt, below: 0.9em,
  stroke: (top: 1.7pt, bottom: 0.65pt), inset: (y: 0.65em))[
  #set text(size: if zh { 18pt } else { 20pt }, weight: "bold")
  #set par(leading: 0.35em, justify: false)
  #align(center, it.body)
]
#title(sys.inputs.title)
#align(center)[
  #text(size: 12pt)[#author] \
  #text(size: 9.5pt)[
    #if zh [预印本] else [#smallcaps[Preprint]]
    #h(0.32em) · #h(0.32em)
    #link(sys.inputs.source)[#sys.inputs.edition]
  ]
]

#let abstract(body) = block(width: 100%, inset: (x: 1.9em), above: 1.15em, below: 1.15em)[
  #align(center)[#strong(if zh [摘#h(0.5em)要] else [#smallcaps[Abstract]])]
  #set text(size: 0.92em)
  #set par(leading: if zh { 0.62em } else { 0.5em })
  #body
]

#set heading(numbering: "1.1")
#show heading: set par(justify: false)
#show heading: set block(above: 1.2em, below: 0.7em, sticky: true)
#show heading.where(level: 1): set text(size: 14pt)
#show heading.where(level: 2): set text(size: 12pt)
#set math.equation(numbering: "(1)")
#show math.equation.where(block: true): set block(above: 0.75em, below: 0.75em)
#set raw(theme: none)
#show raw.where(block: false): it => box(it)
#show raw: set text(font: ("DejaVu Sans Mono", "Noto Serif SC"), size: 0.98em)
#show raw.where(block: true): set block(inset: (x: 1.25em, y: 0.34em), above: 0.7em, below: 0.7em)

#set image(width: 100%)
#show figure: set block(above: 0.9em, below: 0.9em)
#set figure(gap: 0.6em)
#show figure.where(kind: table): set figure.caption(position: top)
#set figure.caption(separator: if zh [　] else [. ])
#show figure.caption: set text(size: 0.93em)
#show figure.caption: set par(justify: false, leading: 0.5em)
#show table: set text(size: 0.95em)
#show table: it => block(stroke: (top: 0.8pt, bottom: 0.8pt), it)
#show table.cell.where(y: 0): strong
#set table(stroke: none, inset: (x: 0.85em, y: 0.4em))
#set table.hline(stroke: 0.4pt)
#set enum(numbering: "[1]", body-indent: 0.45em, spacing: 0.4em)
#show enum: set text(size: 0.86em)
#show enum: set par(justify: false)

// Recheck both layouts when the paper grows or equations stop rendering as math.
#context {
  assert.eq(counter(page).final().first(), if zh { 4 } else { 5 }, message: "Review preprint pagination")
  assert.eq(query(math.equation.where(block: true)).len(), int(sys.inputs.equations),
    message: "Missing typeset equation")
}
