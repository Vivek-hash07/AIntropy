FROM python:3.12-slim

WORKDIR /app
COPY docdesk ./docdesk
COPY examples ./examples
COPY config.example.json ./config.example.json

RUN useradd --create-home --uid 10001 checker
USER checker

ENTRYPOINT ["python", "-m", "docdesk"]
CMD ["explain"]
