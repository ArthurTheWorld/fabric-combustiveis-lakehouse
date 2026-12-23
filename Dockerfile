# Mesmas versoes principais do Fabric Runtime 2.0:
# Python 3.13, Java 21, Spark 4.1, Delta 4.2
FROM python:3.13-slim-trixie

RUN apt-get update \
    && apt-get install -y --no-install-recommends openjdk-21-jre-headless procps \
    && rm -rf /var/lib/apt/lists/* \
    && ln -s "$(dirname "$(dirname "$(readlink -f /usr/bin/java)")")" /opt/java

ENV JAVA_HOME=/opt/java \
    PYTHONPATH=/app/src \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Os JARs do Delta ficam na imagem: os testes nao dependem de rede.
ADD https://repo1.maven.org/maven2/io/delta/delta-spark_4.1_2.13/4.2.0/delta-spark_4.1_2.13-4.2.0.jar /opt/delta/
ADD https://repo1.maven.org/maven2/io/delta/delta-storage/4.2.0/delta-storage-4.2.0.jar /opt/delta/
RUN chmod 644 /opt/delta/*.jar && cp /opt/delta/*.jar "$(python -c 'import pyspark,os;print(os.path.dirname(pyspark.__file__))')/jars/"

COPY . .
CMD ["pytest", "-q"]
