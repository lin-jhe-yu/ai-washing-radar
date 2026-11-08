# Decisions

## 2026-11-01

- Batch Spark over the full corpus is the main proof of scale; the stream is a time-boxed demo.
- Corpus floor: full-scale run must cover at least filing years 2022 to 2026.
- All numbers in docs must be labeled measured, estimated, or assumed.

## 2026-11-0X  Sentence splitting loses part of some sentences (measured on dev sample)
- Dev sample, 1,534 AI sentences from 399 10-Ks. Measured: 100 (6.5%) end without terminal punctuation
  (Business 57, Risk Factors 34, MD&A 9); 85 (5.5%) start with a bullet or list marker.
  94 lowercase-start fragments were dropped from label candidates. Overlap between these groups not measured.
- Cause (from 5 inspected cases, not verified more widely): hard line breaks inside a paragraph and
  bullet items are treated as sentence boundaries.
- Not measured: AI keywords split across a line break (those sentences are missing from the table).
- Effect: concrete claims may be under-counted, mostly in Business. Biased, not random.
- Plan: fix in the Spark parse stage (join hard-wrapped lines, keep prev/next sentence, add is_fragment),
  then re-measure before and after.
- Dev labels (ids 1-256) are labeled on the sentence text as extracted, not on the repaired text.
