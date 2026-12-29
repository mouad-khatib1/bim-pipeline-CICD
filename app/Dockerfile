# The deployable artifact: code + Python + pandas + reference data, built ONCE per commit.
# The landing data is NOT baked in: it is mounted at run time (docker run -v ...:/app/data/landing).
FROM python:3.12-slim

RUN useradd --create-home --uid 10001 pipeline
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY bim_pipeline/ bim_pipeline/
COPY data/reference/ data/reference/
RUN mkdir -p /app/output && chown pipeline /app/output

# The commit is baked into the image: a rollback to an old image reports the OLD commit, as it should.
ARG GIT_SHA=local
ENV GIT_SHA=${GIT_SHA}
USER pipeline

ENTRYPOINT ["python", "-m", "bim_pipeline.pipeline"]
