"""Spark job: parse 10-K HTML files, write sentence and stats Parquet.
Usage: spark-submit ... parse_job.py <input_glob> <output_dir>
"""
import sys
import time

from pyspark.sql import SparkSession
from pyspark.sql.types import LongType, StringType, StructField, StructType

import parse_lib as P

STAT_COLS = ["accession", "total_chars", "len_1", "len_1a", "len_7", "ai_1", "ai_1a", "ai_7", "error"]
STAT_SCHEMA = StructType([StructField(c, StringType() if c in ("accession", "error") else LongType())
                          for c in STAT_COLS])
SENT_SCHEMA = StructType([StructField(c, StringType()) for c in ("accession", "section", "sentence")])


def proc(kv):
    path, data = kv
    acc = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    stat = dict(accession=acc, total_chars=0, len_1=0, len_1a=0, len_7=0, ai_1=0, ai_1a=0, ai_7=0, error="")
    sents = []
    try:
        text = P.html_to_text(data)
        secs = P.extract_sections(text)
        stat["total_chars"] = len(text)
        for key, name in P.SECTION_NAME.items():
            ss = P.ai_sentences(secs[key])
            stat["len_" + key] = len(secs[key])
            stat["ai_" + key] = len(ss)
            sents += [(acc, name, s) for s in ss]
    except Exception as e:
        stat["error"] = (type(e).__name__ + ": " + str(e))[:200]
    return tuple(stat[c] for c in STAT_COLS), sents


def main():
    src, out = sys.argv[1], sys.argv[2]
    spark = SparkSession.builder.appName("parse-10k").getOrCreate()
    print("ENV driver " + P.env_versions(), flush=True)
    execs = spark.sparkContext.parallelize(range(64), 64).mapPartitions(lambda _: [P.env_versions()]).distinct().collect()
    print("ENV executors " + "; ".join(sorted(execs)), flush=True)
    t0 = time.time()
    res = spark.sparkContext.binaryFiles(src, 16).map(proc).cache()
    stats = spark.createDataFrame(res.map(lambda r: r[0]), STAT_SCHEMA)
    sents = spark.createDataFrame(res.flatMap(lambda r: r[1]), SENT_SCHEMA)
    stats.write.mode("overwrite").parquet(out + "/stats")
    sents.write.mode("overwrite").parquet(out + "/sentences")
    n_files = stats.count()
    errs = stats.filter("error != ''").count()
    by_sec = {r["section"]: r["count"] for r in sents.groupBy("section").count().collect()}
    tot = stats.selectExpr("sum(total_chars)", "sum(ai_1)", "sum(ai_1a)", "sum(ai_7)").collect()[0]
    print(f"RESULT files={n_files} errors={errs} sentences={sum(by_sec.values())} by_section={by_sec} "
          f"total_chars={tot[0]} elapsed_s={time.time() - t0:.1f}", flush=True)
    spark.stop()


if __name__ == "__main__":
    main()
