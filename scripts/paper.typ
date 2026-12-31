// The renderer supplies the locale, title and release identity as literal strings.
#let zh = sys.inputs.lang == "zh"
#let ink = rgb("#173149")
#let accent = rgb("#08695d")
#let fine = rgb("#bed1d7")
#let muted = rgb("#456071")
#let divider = 0.6pt + fine
#set document(title: sys.inputs.title, author: "rjaq contributors", date: none)
#set text(font: ("Libertinus Serif", "Noto Serif SC"), lang: sys.inputs.lang,
          size: if zh { 12pt } else { 12.25pt }, fill: rgb("#152831"))
#set par(justify: true, leading: if zh { 0.82em } else { 0.60em }, spacing: 0.94em)
#set page(paper: "a4", margin: (x: 24mm, top: 27mm, bottom: 26mm),
  header-ascent: 32%,
  header: [
    #set text(size: 9pt, fill: muted)
    #text(fill: ink, weight: "bold", size: 13pt)[rjaq]
    #h(8pt) #if zh [程序语言与系统] else [Programming languages and systems]
    #h(1fr) #if zh [技术报告 · 中文] else [Technical report · English]
    #v(-2pt)
    #line(length: 100%, stroke: divider)
  ],
  footer-descent: 32%,
  footer: [
    #line(length: 100%, stroke: divider)
    #v(2pt)
    #set text(size: 9pt, fill: muted)
    #link(sys.inputs.source)[#sys.inputs.edition]
    #h(1fr) #context counter(page).display("1 / 1", both: true)
  ])
#show link: set text(fill: accent)
#show heading: set text(fill: ink)
#show heading: set par(justify: false)
#show heading.where(level: 1): it => block(above: 0pt, below: 1.15em)[
  #set text(size: if zh { 20pt } else { 24pt }, weight: "bold", fill: ink)
  #set par(leading: 0.38em)
  #it.body
  #v(7pt)
  #text(size: 11pt, fill: accent, weight: "regular")[
    #if zh [rjaq 项目贡献者 · 研究初稿] else [rjaq contributors · Working paper]
  ]
]
#let section = counter("section")
#show heading.where(level: 2): it => block(above: 1.25em, below: 0.8em)[
  #section.step()
  #set text(size: 16pt, weight: "bold")
  #text(fill: accent)[#context section.display("01")] #h(4pt) #it.body
]
#show heading.where(level: 3): set text(size: 13.5pt, fill: accent)
#show raw: set text(font: ("DejaVu Sans Mono", "Noto Serif SC"), size: 1em, fill: ink)
#set raw(theme: none)
#show raw.where(block: true): it => block(
  width: 100%, fill: rgb("#f2f6f7"), stroke: (left: 1.6pt + accent),
  inset: (x: 10pt, y: 7pt), above: 0.8em, below: 0.8em, it)
#set image(width: 100%)
#show table: set text(size: 11.2pt, fill: ink)
#show table.cell.where(y: 0): strong
#set table(stroke: none, inset: (x: 11pt, y: 5pt),
           fill: (_, y) => if y == 0 { rgb("#dcece9") } else if calc.even(y) { rgb("#f0f5f6") })
#set table.hline(stroke: 0.7pt + accent)
#show figure: set block(above: 0.9em, below: 0.9em)
#set list(indent: 0.25em, body-indent: 0.65em, spacing: 0.25em)
