FROM python:3.12-slim

WORKDIR /app
COPY burn ./burn
COPY examples ./examples

RUN useradd --create-home --uid 10001 checker
USER checker

ENTRYPOINT ["python", "-m", "burn"]
CMD ["explain"]
