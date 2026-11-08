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

## 2026-11-08  GCP quotas (measured with gcloud, project-level, us-central1)
- CPUS_ALL_REGIONS=12 (binding), CPUS(us-central1)=32, N2_CPUS=32, E2_CPUS=8, INSTANCES=8,
  IN_USE_ADDRESSES=4, SSD_TOTAL_GB=250, DISKS_TOTAL_GB=2048, GPUs=0. Quota increases are not allowed on the trial.
- Consequence (inference, to be tested): cluster compute is at most ~1.5x the laptop (12 vCPU vs 8 threads), so
  wall-clock speedup may be small or negative. Scale argument rests on data size vs RAM, parallel reads from
  Cloud Storage, and the heavy stages; the speedup is reported as measured, whatever it is.
- Cluster plan: one zonal GKE Standard cluster, n2-standard-4 nodes, max 2 for Spark, pd-standard boot disks,
  create per run and delete after each run.
- Prices (list, estimated): n2-standard-4 about $0.194/h; GKE fee $0.10/h, offset by the $74.40 monthly free tier for one zonal cluster (not verified on the trial account).
- Quotas may still change: Google showed a notice that per-family CPU values are being updated over 2-3 weeks. Re-check before the smoke test.
