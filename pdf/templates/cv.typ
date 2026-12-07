#let data = json("../.cache/data.json")
#let lang = sys.inputs.at("lang", default: "en")
#let has-photo = sys.inputs.at("has-photo", default: "0") == "1"
#let tailored = sys.inputs.at("tailored", default: "0") == "1"
#let layout = data.pdf_layout
// Active CV anatomy; pdf/styles.typ is not used by this renderer.
#let rhythm = (
  attachment: 5pt,
  title-to-rule: 4pt,
  rule-width: 0.7pt,
  rule-to-content: 9pt,
  supporting-section: 22pt,
  supporting-group: 8pt,
  profile-to-metrics: 8pt,
  bullet: 5pt,
  entry: 22pt,
  main-section: 28pt,
)

#let ink = rgb("#25384a")
#let blue = rgb("#55718c")
#let gold = rgb("#a17a45")
#let sand = rgb("#f6f0e5")
#let pale-blue = rgb("#edf2f5")
#let muted = rgb("#68747d")
#let rule = rgb("#d9d2c6")

#set document(
  title: data.personal.name.given + " " + data.personal.name.family + " — CV",
  author: data.personal.name.given + " " + data.personal.name.family,
)
#set page(
  paper: "a4",
  margin: (top: 10mm, bottom: 13mm, x: 13mm),
  footer: context {
    block(
      width: 100%,
      fill: sand,
      inset: (x: 4mm, y: 2mm),
      grid(
        columns: (1fr, auto),
        align: (left, right),
        text(size: 6.8pt, weight: 600, fill: ink)[JIN-HO LEE · #upper(layout.target)],
        text(size: 6.8pt, fill: muted)[jinholee.is-a.dev · #counter(page).display()],
      ),
    )
  },
)
#set text(font: "IBM Plex Sans", size: 9pt, fill: ink)
#set par(leading: 0.52em, justify: false)
#set heading(numbering: none)
#show heading.where(level: 1): item => item.body

// Only the body components normalize automatic paragraph/block margins;
// masthead, focus panel and footer retain their existing frame and typography.
#let component(body) = {
  // Typst leading is added to the cap-height frame, not a CSS line-height.
  // At 8.5pt this yields a 12.053pt baseline advance (about 1.42em).
  set par(leading: 0.72em)
  set par(spacing: 0pt)
  set block(above: 0pt, below: 0pt)
  body
}

// Parent owns BETWEEN siblings exactly once; never append a terminal spacer.
#let siblings(items, gap) = stack(dir: ttb, spacing: gap, ..items)

#let cv-section(title, destination, body) = component(siblings((
  block(sticky: true, siblings((
    [#heading(level: 1, outlined: true, bookmarked: true)[
      #text(size: 9.2pt, weight: 700, fill: ink)[#upper(title)]
    ]#label(destination)],
    line(length: 100%, stroke: rhythm.rule-width + gold),
  ), rhythm.title-to-rule)),
  body,
), rhythm.rule-to-content))

#let contact-line(label, value, url: none) = {
  let value = text(fill: muted)[#value]
  let row = grid(
    columns: (11mm, 1fr),
    column-gutter: 2mm,
    text(weight: 600, fill: ink)[#label],
    value,
  )
  if url == none { row } else { link(url, row) }
}

#let masthead-contact-row-gap = 3pt
#let public-contact = grid(
  columns: (1fr,),
  row-gutter: masthead-contact-row-gap,
  text(size: 7.4pt)[#contact-line("Email", data.personal.email, url: "mailto:" + data.personal.email)],
  text(size: 7.4pt)[#contact-line("Based", data.personal.location.city + ", " + data.personal.location.country)],
  text(size: 7.4pt)[#contact-line("Web", "jinholee.is-a.dev", url: data.personal.links.website)],
  [#move(dy: -0.5pt)[#text(size: 7.4pt)[
    #if "phone" in data.personal {
      contact-line("Phone", data.personal.phone)
    } else {
      contact-line("", [
        #link(data.personal.links.linkedin)[LinkedIn]
        #text(fill: muted)[ · ]
        #link(data.personal.links.github)[GitHub]
      ])
    }
  ]]],
)

#let identity-text = [
  #text(size: 20pt, weight: 700, fill: ink)[#data.personal.name.given #data.personal.name.family]
  #linebreak()
  #text(size: 9pt, weight: 500, fill: blue)[#data.personal.headline]
]
#let identity = if has-photo {
  grid(
    columns: (14mm, 1fr),
    column-gutter: 4mm,
    align: (left, center),
    box(clip: true, width: 14mm, height: 14mm, radius: 1.2mm)[
      #image("/assets/photo.jpg", width: 14mm, height: 14mm, fit: "cover")
    ],
    identity-text,
  )
} else {
  identity-text
}

#grid(
  columns: (1fr, 65mm),
  column-gutter: 8mm,
  align: (left, bottom),
  [#identity],
  public-contact,
)

#v(4.5mm - 1.5pt)
#block(
  width: 100%,
  fill: sand,
  radius: 1.5mm,
  inset: (x: 6mm, y: 4mm),
  [
    #text(size: 6.8pt, weight: 700, fill: gold)[ROLE / TARGET]
    #v(2.5pt)
    #text(size: 16pt, weight: 650, fill: ink)[
      #for (index, line) in layout.focus.title_lines.enumerate() {
        if index > 0 { linebreak() }
        line
      }
    ]
    #v(2.5pt)
    #text(size: 8pt, fill: muted)[#layout.focus.subtitle]
  ],
)

#v(4.5mm)

#let year-span(period) = {
  let start = period.start.slice(0, 4)
  let finish = if "end" in period and period.end != none {
    period.end.slice(0, 4)
  } else if lang == "de" {
    "heute"
  } else {
    "now"
  }
  if start == finish { start } else { start + "–" + finish }
}

#let evidence-bullet(bullet) = grid(
  columns: (5pt, 1fr),
  column-gutter: 2.5pt,
  text(fill: gold)[•],
  text(size: 8.5pt, fill: ink)[#bullet],
)

#let experience-entry(entry) = block(
  breakable: false,
  grid(
    columns: (14mm, 1fr),
    column-gutter: 3.5mm,
    align: (right, top),
    text(size: 7.5pt, weight: 600, fill: blue)[#year-span(entry.period)],
    block(
      stroke: (left: 0.8pt + blue),
      inset: (left: 4mm),
      siblings((
        [
          #text(size: 9.5pt, weight: 650, fill: ink)[#entry.role]
          #linebreak()
          #text(size: 7.8pt, weight: 600, fill: gold)[#entry.org]
        ],
        siblings(entry.bullets.map(evidence-bullet), rhythm.bullet),
      ), rhythm.attachment),
    ),
  ),
)

#let proof-card-content(proof) = component({
  let title = grid(
    columns: (1fr, auto),
    column-gutter: 2mm,
    link(proof.url)[#text(size: 8.7pt, weight: 650, fill: ink)[#proof.title]],
    if proof.links.len() > 1 {
      text(size: 6.3pt, fill: muted)[
        #for (index, item) in proof.links.enumerate() {
          if index > 0 { [ · ] }
          link(item.url)[#item.id]
        }
      ]
    },
  )
  let description = if tailored and layout.target == "comp-bio" {
    proof.short_text
  } else {
    proof.text
  }
  siblings((title, text(size: 7.8pt, fill: muted)[#description]), rhythm.attachment)
})

#let proof-card(proof, height) = block(
  height: height,
  fill: pale-blue,
  radius: 1.2mm,
  inset: 3.5mm,
  proof-card-content(proof),
)

#let metric(metric) = block(
  fill: sand,
  radius: 1mm,
  inset: (x: 2.5mm, y: 2mm),
  [
    #text(size: 10.8pt, weight: 700, fill: ink)[#metric.value]
    #linebreak()
    #text(size: 6.6pt, fill: muted)[#metric.label]
  ],
)

#let skill-group(skill) = block(breakable: false, siblings((
  text(size: 7.9pt, weight: 650, fill: ink)[#skill.label],
  text(size: 7.4pt, fill: muted)[#skill.items.join(" · ")],
), rhythm.attachment))

#let education-group(item) = block(breakable: false, siblings((
  text(size: 7.9pt, weight: 650)[#item.degree],
  text(size: 7.3pt, fill: muted)[#item.institution · #item.year],
), rhythm.attachment))

#let credential-group(award) = block(breakable: false, siblings((
  text(size: 7.6pt, weight: 650)[#award.title],
  text(size: 7pt, fill: muted)[#award.issuer · #award.year],
), rhythm.attachment))

#std.layout(size => {
  // Measure each card at its actual column width, then equalize only to the
  // taller card. This keeps the shared 3.5mm inset as the bottom padding.
  let left-width = (size.width - 8mm) * 1.62 / 2.62
  let card-width = (left-width - 3.5mm) / 2
  let card-heights = layout.proofs.map(proof =>
    measure(proof-card-content(proof), width: card-width - 7mm).height + 7mm
  )
  let proof-height = calc.max(card-heights.at(0), card-heights.at(1))
  // Keep Poppler's reading order when the shorter German role removes a line.
  let rhythm = rhythm
  if not tailored and lang == "de" and layout.target == "comp-bio" {
    rhythm.entry += 5pt
  }

  grid(
    columns: (1.62fr, 1fr),
    column-gutter: 8mm,
    align: (left, top),
    component(siblings((
      cv-section(
        data.labels.sections.experience,
        "section-experience",
        siblings(layout.experience.map(experience-entry), rhythm.entry),
      ),
      cv-section(
        data.labels.sections.selected_projects,
        "section-projects",
        grid(
          columns: (1fr, 1fr),
          column-gutter: 3.5mm,
          ..layout.proofs.map(proof => proof-card(proof, proof-height)),
        ),
      ),
    ), rhythm.main-section)),
    component(siblings((
      cv-section(
        data.labels.sections.profile,
        "section-profile",
        siblings((
          text(size: 8.2pt, fill: ink)[#layout.profile],
          grid(
            columns: (1fr, 1fr),
            column-gutter: 2.5mm,
            row-gutter: 2.5mm,
            ..layout.metrics.map(metric),
          ),
        ), rhythm.profile-to-metrics),
      ),
      cv-section(
        data.labels.sections.skills,
        "section-skills",
        siblings(layout.skills.map(skill-group), rhythm.supporting-group),
      ),
      cv-section(
        data.labels.sections.education,
        "section-education",
        siblings(layout.education.map(education-group), rhythm.supporting-group),
      ),
      cv-section(
        data.labels.sections.publications,
        "section-publications",
        siblings((
          text(size: 7.3pt, fill: muted)[#if layout.publication_boundary != none { layout.publication_boundary } else { data.publications_summary }],
          text(size: 7.1pt)[
            #for (index, item) in data.publication_links.enumerate() {
              if index > 0 { text(fill: muted)[ · ] }
              link(item.url)[#item.label]
            }
          ],
        ), rhythm.attachment),
      ),
      cv-section(
        data.labels.sections.awards,
        "section-awards",
        siblings(layout.credentials.map(credential-group), rhythm.supporting-group),
      ),
      cv-section(
        data.labels.sections.languages,
        "section-languages",
        text(size: 7.3pt, fill: muted)[
          #for (index, item) in layout.languages.enumerate() {
            if index > 0 { [ · ] }
            strong(item.name)
            [ (#item.proficiency)]
          }
        ],
      ),
    ), rhythm.supporting-section)),
  )
})
