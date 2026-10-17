FROM python:3.12-slim

WORKDIR /app
COPY site_health ./site_health
COPY examples ./examples

RUN useradd --create-home --uid 10001 checker
USER checker

ENTRYPOINT ["python", "-m", "site_health"]
CMD ["explain"]
