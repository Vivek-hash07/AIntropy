"""A probe an operator can drop in. It is ordinary Python, loaded by path."""

from site_health.taxonomy import Finding


class ShopProbe:
    """Fails, at low severity, when the homepage has no cart link.

    A low miss is listed. It does not by itself mark the site degraded.
    """

    id = "shop"

    def run(self, ctx) -> Finding:
        ok = "add to cart" in ctx.page.body.lower() or "/cart" in ctx.page.body.lower()
        evidence = "cart link found" if ok else "no cart link"
        return Finding("shop", ok, "low", evidence, 0.0)
