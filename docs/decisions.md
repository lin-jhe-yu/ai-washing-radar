

## 2026-11-26 Atlas load of all sentences and the company-year table
Docs only. Loader src/serve/atlas_load.py, commit 24d91fd, run by the owner. M unless marked E or A.
- Database aiwr. company_year 29,900 documents (113.3 s) and sentences 145,414 documents (563.9 s, 15 batches of 10,000); insert errors 0. Server data size 67.12 MB, storage 32.64 MB after loading (34.66 MB on the resume runs). company_year 9.75 MB; sentences about 57.4 MB (estimate 55.1 MB, E).
- Regular indexes: accession, cik and year, section. Verification by aggregation from the owner's machine: counts equal the routed file; by year 8,120; 9,945; 23,413; 39,818; 64,118; by section Business 52,213, MD&A 12,238, Risk Factors 80,963.
- Search index text_idx on text: the first two creation attempts failed with OperationFailure code 20 (IllegalOperation). The Atlas UI states: M0 free clusters allow 3 search and vector indexes per cluster (M, owner screenshot). The probe indexes (2) plus the sample dataset index (1) used all 3; after the probe collections were dropped and some time passed, the third attempt succeeded (queryable, status READY). The cause is the index limit plus delayed release (A; the first retry came right after the drop).
- Search index check ($searchMeta): 145,414 documents indexed with text; 10,435 matches for "generative"; 20,164 for "machine learning" (probably either word, A). Index count now 2 of 3, so one slot is left: no vector index in the full corpus (also about 490 MB with the text, E).
- Probe collections aiwr_probe dropped 2026-11-26. No cost: free tier only. The sample dataset (sample_mflix) holds one search index; whether it is deleted is the owner's decision (free, irreversible).
