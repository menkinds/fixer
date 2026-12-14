"""Page numbers for list screens. The server slices rows with LIMIT/OFFSET. 100 items per page."""

from urllib.parse import urlencode

PAGE_SIZE = 100


def parse_page(raw) -> int:
    """Return the page number from a query value. A bad value (text, 0, negative) gives 1."""
    try:
        n = int(str(raw).strip())
    except (TypeError, ValueError):
        return 1
    return n if n >= 1 else 1


def clamp(raw, total: int) -> tuple[int, int, int]:
    """Return (page, pages, offset). A page past the end becomes the last page. Zero rows is 1 page."""
    pages = max(1, -(-max(total, 0) // PAGE_SIZE))
    page = min(parse_page(raw), pages)
    return page, pages, (page - 1) * PAGE_SIZE


def build(request, key: str, raw, total: int) -> dict:
    """Page data for a template. Links keep the other query values and set `key` to the new page."""
    page, pages, offset = clamp(raw, total)

    def url(n: int) -> str:
        q = [(k, v) for k, v in request.query_params.multi_items() if k != key]
        if n > 1:
            q.append((key, str(n)))
        return request.url.path + ("?" + urlencode(q) if q else "")

    return {"page": page, "pages": pages, "total": total, "offset": offset, "limit": PAGE_SIZE,
            "prev": url(page - 1) if page > 1 else None, "next": url(page + 1) if page < pages else None}
