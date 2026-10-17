# Frame index

Frame index is a retrieval engine over video transcripts. This project overview says what the repository does.

## Install

Install the package and run a query from the checkout.

```bash
python -m frame_index query "How many bridges?"
```

## API

This example shows the API function call.

```python
frame_index.search("How many bridges?", scope="section")
```

## Limitations

The ranker reads subtitles. It does not watch pixels.
