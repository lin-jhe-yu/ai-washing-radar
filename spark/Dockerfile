FROM apache/spark:3.5.9
USER root
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-lxml curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN curl -fSL -o /opt/spark/jars/gcs-connector-shaded.jar \
      https://repo1.maven.org/maven2/com/google/cloud/bigdataoss/gcs-connector/hadoop3-2.2.26/gcs-connector-hadoop3-2.2.26-shaded.jar \
 || curl -fSL -o /opt/spark/jars/gcs-connector-shaded.jar \
      https://repo1.maven.org/maven2/com/google/cloud/bigdataoss/gcs-connector/hadoop3-2.2.21/gcs-connector-hadoop3-2.2.21-shaded.jar
COPY parse_lib.py parse_job.py shard_parse.py parse_shards_job.py /opt/app/
ENV PYTHONPATH=/opt/app PYSPARK_PYTHON=python3
USER 185
