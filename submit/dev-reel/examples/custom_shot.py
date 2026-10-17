"""Four extra seconds. The reel then crosses a minute, so it does not ship."""

class Credits:
    def run(self, passages):
        cite = passages[0].id if passages else ""
        return [{"id": "credits", "seconds": 4, "narration": "Built locally.", "cite": cite}]
