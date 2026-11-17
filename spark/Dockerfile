FROM apache/spark:3.5.9
USER root
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-pip curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
# lxml is pinned with pip, not the apt package python3-lxml: the older apt build (libxml2 2.9.x) decodes some HTML entities
# differently and changed total_chars in 17 of 6,431 files (docs/decisions.md, 2026-11-17).
# A: 6.1.3 is the version assumed to reproduce the single-machine numbers (tested on 8 files with lxml 6.1.3 and libxml2 2.14.6).
RUN pip3 install --no-cache-dir lxml==6.1.3
RUN curl -fSL -o /opt/spark/jars/gcs-connector-shaded.jar \
      https://repo1.maven.org/maven2/com/google/cloud/bigdataoss/gcs-connector/hadoop3-2.2.26/gcs-connector-hadoop3-2.2.26-shaded.jar \
 || curl -fSL -o /opt/spark/jars/gcs-connector-shaded.jar \
      https://repo1.maven.org/maven2/com/google/cloud/bigdataoss/gcs-connector/hadoop3-2.2.21/gcs-connector-hadoop3-2.2.21-shaded.jar
COPY parse_lib.py parse_job.py shard_parse.py parse_shards_job.py /opt/app/
ENV PYTHONPATH=/opt/app PYSPARK_PYTHON=python3
USER 185
