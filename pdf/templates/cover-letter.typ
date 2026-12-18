#import "attachment.typ": *

#let data = json("../.cache/letter.json")
#let lang = sys.inputs.at("lang", default: "en")
#let has-signature = sys.inputs.at("has-signature", default: "0") == "1"
#let letter = data.letter
#let author = data.personal.name.given + " " + data.personal.name.family
#let document-label = if lang == "de" { "Anschreiben" } else { "Cover Letter" }

#attachment-document(
  letter.subject,
  author,
  data.personal,
  document-label,
)[
  // The formal letterhead intentionally omits the sender street address. The
  // phone remains an explicit per-letter opt-in from application.yaml.
  #grid(
    columns: (1fr, auto),
    column-gutter: 5mm,
    align: (left + horizon, right + horizon),
    [
      #text(size: 19pt, weight: 700, fill: attachment-ink)[#author]
      #linebreak()
      #text(size: 9pt, weight: 500, fill: attachment-blue)[#data.personal.headline]
      #v(2.5pt)
      #_attachment-contact(data.personal, show-phone: letter.include_phone)
    ],
    [
      #text(size: 6.8pt, weight: 700, fill: attachment-gold)[#upper(document-label)]
      #linebreak()
      #text(size: attachment-small-size, fill: attachment-muted)[#letter.date_display]
    ],
  )
  #v(7pt)
  #line(length: 100%, stroke: 0.7pt + attachment-rule)
  #v(8pt)

  #if letter.recipient != none {
    attachment-recipient(letter.recipient)
    v(10pt)
  }

  #attachment-subject(letter.subject)
  #v(8pt)

  #letter.salutation
  #v(8pt)

  // Body blocks: paragraphs (with **bold** spans) and accent-bullet lists.
  // Parsing lives in scripts/cover_letter_core.py so PDF + text never diverge.
  #let render-spans(spans) = {
    for s in spans {
      if s.bold { text(weight: 700)[#s.text] } else { [#s.text] }
    }
  }
  #for blk in letter.body_blocks {
    if blk.at("type") == "bullet_list" {
      for (i, item) in blk.items.enumerate() {
        if i > 0 { v(2pt) }
        grid(
          columns: (8pt, 1fr),
          gutter: 4pt,
          text(fill: attachment-gold)[•],
          render-spans(item),
        )
      }
      parbreak()
    } else {
      render-spans(blk.spans)
      parbreak()
    }
  }

  #v(4pt)
  #letter.closing
  #v(4pt)
  #if has-signature {
    image("/assets/signature.png", height: 36pt)
    v(2pt)
  }
  #letter.signer_name
]
