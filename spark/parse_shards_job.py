"""Spark job: parse 8-K Parquet shards, write filing and sentence Parquet. The 10-K job (parse_job.py) is separate and unchanged.
Usage: spark-submit ... parse_shards_job.py <shard_glob> <output_dir>
Example glob: gs://<bucket>/raw8k/v1-s1000/phase*/shard-*.parquet
The shards are read with Spark's own Parquet reader (no extra Python package in the image); each partition goes through
shard_parse.parse_rows(), the same function the local wrapper uses. Output: <output_dir>/filings and <output_dir>/sentences.
Partitions follow Spark's file splitting, so one task can hold the rows of several shards; the counts do not depend on that.
"""
import sys
import time

from pyspark.sql import SparkSession
from pyspark.sql.types import LongType, StringType, StructField, StructType

import shard_parse as S

STRING_COLS = {"accession", "cik", "form", "filing_date", "items", "error"}
FILING_SCHEMA = StructType([StructField(c, StringType() if c in STRING_COLS else LongType()) for c in S.FILING_COLS])
SENT_SCHEMA = StructType([StructField(c, StringType()) for c in S.SENT_COLS])


def proc_partition(rows):
    filings, sents, counts = S.parse_rows(r.asDict() for r in rows)
    yield ([tuple(f[c] for c in S.FILING_COLS) for f in filings], sents, counts)


def add_counts(a, b):
    return {k: a[k] + b[k] for k in S.COUNT_KEYS}


def main():
    src, out = sys.argv[1], sys.argv[2]
    spark = SparkSession.builder.appName("parse-8k-shards").getOrCreate()
    print("ENV driver " + S.P.env_versions(), flush=True)
    execs = spark.sparkContext.parallelize(range(64), 64).mapPartitions(lambda _: [S.P.env_versions()]).distinct().collect()
    print("ENV executors " + "; ".join(sorted(execs)), flush=True)
    t0 = time.time()
    df = spark.read.parquet(src).select(*S.INPUT_COLS)
    n_shards = len(df.inputFiles())
    res = df.rdd.mapPartitions(proc_partition).cache()
    spark.createDataFrame(res.flatMap(lambda r: r[0]), FILING_SCHEMA).write.mode("overwrite").parquet(out + "/filings")
    spark.createDataFrame(res.flatMap(lambda r: r[1]), SENT_SCHEMA).write.mode("overwrite").parquet(out + "/sentences")
    tot = res.map(lambda r: r[2]).fold(dict.fromkeys(S.COUNT_KEYS, 0), add_counts)
    print(f"RESULT shards={n_shards} filings={tot['filings']} skipped_non_200={tot['skipped_non_200']} "
          f"errors={tot['errors']} ai_sentences={tot['ai_sentences']} total_chars={tot['total_chars']} "
          f"elapsed_s={time.time() - t0:.1f}", flush=True)
    spark.stop()


if __name__ == "__main__":
    main()
