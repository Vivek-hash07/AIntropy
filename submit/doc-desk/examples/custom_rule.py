"""A missing python fence is listed. It does not, by itself, make the docs stale."""

from docdesk.taxonomy import Flag


class MissingExample:
    def run(self, files):
        text = "\n".join(body for path, body in files if path.endswith(".md"))
        if "```python" not in text:
            return Flag("docs", "example", "no_example", "low", "no python fence")
        return None
