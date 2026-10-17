"""A sponsorship with no deck field is listed. It does not, by itself, make the calendar due."""

from confdesk.taxonomy import Alert


class SponsorshipNeedsDeck:
    def run(self, event, company, as_of):
        if event.kind == "sponsorship" and "deck" not in event.needs:
            return Alert(event.id, "needs_deck", "low", "no deck field on the form")
        return None
