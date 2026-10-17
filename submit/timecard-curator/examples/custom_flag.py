"""A flag an operator can drop in. A long unpaid break is listed and does not hold pay."""

from timecard.taxonomy import Flag


class LongBreak:
    def run(self, member, entry, day, expected):
        text = (entry.break_text or "").strip()
        if text == "90":
            return Flag(member.code, day.isoformat(), "long_break", "low", "break is 90 minutes")
        return None
