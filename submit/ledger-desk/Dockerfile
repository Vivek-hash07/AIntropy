FROM python:3.12-slim

WORKDIR /app
COPY ledgerdesk ./ledgerdesk
COPY examples ./examples
COPY config.example.json ./config.example.json

RUN useradd --create-home --uid 10001 checker
USER checker

ENTRYPOINT ["python", "-m", "ledgerdesk"]
CMD ["explain"]
