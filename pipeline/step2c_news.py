"""Step 2c - Save WAPA's latest press releases, so the page can show what WAPA is saying.

WAPA's outage map sometimes stops updating for days (it froze on December 10, 2026). The
map is then no help, but WAPA keeps announcing generation progress, rotation changes and
service interruptions in press releases. This step keeps a short list of the newest ones
for the "Latest from WAPA" panel on the dashboard.

    1. Read WAPA's press-release list page and take the newest releases: title, the date
       WAPA shows and the link.
    2. Open the newest few and keep the opening of each, cut at a sentence end, so the
       panel can show a short excerpt. The full text stays on WAPA's site.
    3. Write lake/_state/wapa_news.json (it travels with the lake release between runs).

Like the map poll, this step may fail without stopping the run; the last saved list is
kept and the failure is recorded in source health.
"""
import html as htmllib
import json
import re
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import STATE, get, now_utc, record_health  # noqa: E402

SITE = "https://www.viwapa.vi"
LIST_PAGE = f"{SITE}/news-information/press-releases"
KEEP = 6          # releases listed on the page
EXCERPTS = 3      # releases we open for an excerpt
OUT = STATE / "wapa_news.json"

ITEM = re.compile(r'<li class="news".*?href="([^"]+)"[^>]*>(.*?)</a>.*?<em>(.*?)</em>', re.S)


def text_of(fragment):
    t = re.sub(r"<[^>]+>", " ", fragment)
    return re.sub(r"\s+", " ", htmllib.unescape(t)).strip()


def excerpt(url, limit=320):
    """The opening of a release, ending at a full sentence, plus its subheading if it has
    one (the subheading often carries the news, for example "suspension of rotations")."""
    page = get(url).text
    i = page.find('data-sf-field="Content"')
    if i < 0:
        return None, None, ""
    body = text_of(page[i:i + 6000].split(">", 1)[1])
    subhead = None
    m = re.search(r"\(\w{3,9}\.? \d{1,2}, \d{4}\)\s*[–-]\s*", body[:500])
    if m:  # "<subheading> ST. THOMAS, U.S. VIRGIN ISLANDS (Dec. 18, 2026) – <text>"
        head = re.sub(r"\s*[A-Z][A-Z .,\-–]+VIRGIN ISLANDS\s*$", "", body[:m.start()]).strip()
        subhead = head if 15 <= len(head) <= 200 else None
        body = body[m.end():]
    full = (subhead or "") + " " + body
    if len(body) <= limit:
        return body, subhead, full
    # sentence ends, but not the dot in "St." or "Dec."
    ends = [e.end() for e in re.finditer(r"(?<!\bSt)(?<!\bDec)(?<!\bNo)\.[\u201d\"]?(?=\s+[A-Z\u201c\"])", body[:limit])]
    ends = [e for e in ends if e > 120]
    return (body[:ends[-1]] if ends else body[:limit].rsplit(" ", 1)[0] + "…").strip(), subhead, full


SUSPENDED = re.compile(r"suspen\w*\s+(?:\w+\s+){0,2}rotations?|rotations?\s+(?:\w+\s+){0,3}suspended|"
                       r"no programmed service interruptions|end(?:ed)? (?:the )?rotations", re.I)
ACTIVE = re.compile(r"rotat\w+ (?:outages?|schedule)|scheduled (?:outages|interruptions)|rotations? (?:will|are expected|resume)", re.I)


def rotation_status(text):
    """What a release says about rotating outages: "suspended", "active" or None (silent).
    Also which district it is about, when only one is named."""
    if SUSPENDED.search(text):
        state = "suspended"
    elif ACTIVE.search(text):
        state = "active"
    else:
        return None
    stt, stx = bool(re.search(r"St\. Thomas", text)), bool(re.search(r"St\. Croix", text))
    return dict(state=state, district="STTJ" if stt and not stx else "STX" if stx and not stt else None)


def main():
    try:
        page = get(LIST_PAGE).text
        items = []
        for href, title, shown in ITEM.findall(page)[:KEEP]:
            url = href if href.startswith("http") else f"{SITE}/news-information/{href.lstrip('/')}"
            try:
                d = datetime.strptime(shown.strip(), "%b %d, %Y").date().isoformat()
            except ValueError:
                d = None
            items.append(dict(title=text_of(title), date=d, url=url, excerpt=None, subhead=None, rotation=None))
        if not items:
            raise RuntimeError("no press releases found on the list page; its layout may have changed")
        for it in items[:EXCERPTS]:
            try:
                it["excerpt"], it["subhead"], full = excerpt(it["url"])
                it["rotation"] = rotation_status(it["title"] + " " + full)
            except Exception as e:  # an excerpt is optional
                print(f"  no excerpt for {it['url']}: {e}")
        # the newest release that says anything about rotations sets the status
        latest = next((it for it in items if it.get("rotation")), None)
        rotation = dict(latest["rotation"], date=latest["date"], title=latest["title"], url=latest["url"]) if latest else None
        STATE.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(dict(rotation=rotation, checked_utc=now_utc().strftime("%Y-%m-%dT%H:%M"), source=LIST_PAGE,
                                       releases=items), indent=1))
        record_health("wapa_news", True, rows=len(items), detail=items[0]["title"][:120])
        print(f"  saved {len(items)} releases; newest: {items[0]['date']} {items[0]['title']}")
    except Exception as e:
        record_health("wapa_news", False, error=str(e))
        print(f"  could not read WAPA's press releases: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
