FROM python:3.12-slim

WORKDIR /app
COPY timecard ./timecard
COPY examples ./examples

RUN useradd --create-home --uid 10001 checker
USER checker

ENTRYPOINT ["python", "-m", "timecard"]
CMD ["explain"]
