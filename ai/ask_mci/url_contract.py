"""URL contract between the report's "Ask" button and the Insights Assistant.

    http://127.0.0.1:8765/?page=channel&year=2026&compare=QoQ&filters=region%3AEurope%3Bmodel%3AFirst%20Touch

page     overview | channel | projection   (also 1 | 2 | 3)           default overview
year     2024 | 2025 | 2026                                          default 2026
compare  YoY | QoQ | MoM                                             default YoY
filters  URL-encoded "key:value" pairs joined by ";" (empty = none). Keys:
         model    Linear | First Touch | Last Touch                  default Linear
         region   Americas | Europe | Asia | Others
         segment  Life Sciences | Diagnostics
         group    Online | Offline | Partner
         channel  one of the 8 channels, e.g. Paid Search

Unknown keys and invalid values are dropped with a warning shown on the page; the assistant still opens.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import parse_qs, unquote_plus

from ask_mci.metrics import ATTRIBUTION_MODELS, CHANNEL_GROUPS, CHANNELS, REGIONS, SEGMENTS

PAGES = {
    "overview": "Overview Performance",
    "channel": "Channel & Campaign Analysis",
    "projection": "Investment Projection",
}
PAGE_ALIASES = {"1": "overview", "2": "channel", "3": "projection"}
FILTER_KEYS = {
    "model": ("attribution_model", ATTRIBUTION_MODELS),
    "region": ("region", REGIONS),
    "segment": ("business_segment", SEGMENTS),
    "group": ("channel_group", CHANNEL_GROUPS),
    "channel": ("channel", CHANNELS),
}


@dataclass
class ViewContext:
    page: str = "overview"
    year: int = 2026
    compare: str = "YoY"
    attribution_model: str = "Linear"
    region: str | None = None
    business_segment: str | None = None
    channel_group: str | None = None
    channel: str | None = None
    warnings: list[str] = field(default_factory=list)

    @property
    def page_title(self) -> str:
        return PAGES[self.page]

    def filters(self) -> dict[str, str]:
        f = {
            "region": self.region,
            "business_segment": self.business_segment,
            "channel_group": self.channel_group,
            "channel": self.channel,
        }
        return {k: v for k, v in f.items() if v}

    def describe(self) -> str:
        filters = "; ".join(f"{k.replace('_', ' ')} = {v}" for k, v in self.filters().items()) or "none"
        return (
            f"Page: {self.page_title}. Year: {self.year}. Compare: {self.compare}. "
            f"Attribution model: {self.attribution_model}. Report filters: {filters}."
        )

    def as_dict(self) -> dict:
        return {
            "page": self.page,
            "page_title": self.page_title,
            "year": self.year,
            "compare": self.compare,
            "attribution_model": self.attribution_model,
            "filters": self.filters(),
            "warnings": self.warnings,
        }


def _first(params: dict, key: str) -> str | None:
    vals = params.get(key)
    return vals[0].strip() if vals and vals[0].strip() else None


def _match(value: str, allowed: list[str]) -> str | None:
    """Case-insensitive match; '&' may arrive as 'and'."""
    norm = value.strip().lower().replace(" and ", " & ")
    return next((a for a in allowed if a.lower() == norm), None)


def parse_filters(raw: str, ctx: ViewContext) -> None:
    for part in raw.split(";"):
        part = part.strip()
        if not part:
            continue
        if ":" not in part:
            ctx.warnings.append(f"Ignored filter '{part}' (expected key:value).")
            continue
        key, value = (s.strip() for s in part.split(":", 1))
        spec = FILTER_KEYS.get(key.lower())
        if not spec:
            ctx.warnings.append(f"Ignored unknown filter '{key}'.")
            continue
        attr, allowed = spec
        hit = _match(value, allowed)
        if hit is None:
            ctx.warnings.append(f"Ignored {key} '{value}' (not one of {', '.join(allowed)}).")
            continue
        setattr(ctx, attr, hit)
    if ctx.channel and ctx.channel_group:
        ctx.warnings.append("Both channel and group were set; kept the channel.")
        ctx.channel_group = None


def parse_view(query_string: str) -> ViewContext:
    """Parse the query string of the assistant URL (without the leading '?')."""
    params = parse_qs(query_string.lstrip("?"), keep_blank_values=True)
    ctx = ViewContext()
    page = _first(params, "page")
    if page:
        p = PAGE_ALIASES.get(page, page.lower())
        if p in PAGES:
            ctx.page = p
        else:
            ctx.warnings.append(f"Unknown page '{page}'; opened Overview Performance.")
    year = _first(params, "year")
    if year:
        if year in ("2024", "2025", "2026"):
            ctx.year = int(year)
        else:
            ctx.warnings.append(f"Unknown year '{year}'; used 2026.")
    compare = _first(params, "compare")
    if compare:
        hit = _match(compare, ["YoY", "QoQ", "MoM"])
        if hit:
            ctx.compare = hit
        else:
            ctx.warnings.append(f"Unknown compare '{compare}'; used YoY.")
    raw = _first(params, "filters")
    if raw:
        # parse_qs decodes once; a value encoded twice (ENCODEURL of an encoded string) is decoded again
        parse_filters(unquote_plus(raw) if "%" in raw else raw, ctx)
    return ctx
