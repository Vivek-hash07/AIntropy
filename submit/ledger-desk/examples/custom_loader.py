"""Drop a pending bank line before it is categorized. The memo is not read."""


class DropPending:
    def run(self, rows):
        return [row for row in rows if "PENDING" not in (row.get("description") or "").upper()]
