"""
add_item.py - adds a product link to watchlist.json (run by the "Add item"
workflow when you tap Share -> Add to Tracker on your iPhone), checks its
price right away, and pings your phone to confirm.

Reads ITEM_URL and optional ITEM_TARGET from the environment.
"""
import json, os, re, sys, html
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
import price_watch as pw

TRACKING = re.compile(r"^(utm_|fbclid$|gclid$|mc_|ref$|ref_|_branch|igshid$|si$|tag$|ascsubtag$|cmpid$|icid$|clickid$)", re.I)


def clean(url):
    m = re.search(r"https?://\S+", url or "")
    if not m:
        return None
    parts = urlsplit(m.group(0).rstrip(').,'))
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return None
    q = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not TRACKING.match(k)]
    return urlunsplit(("https", parts.netloc.lower(), parts.path, urlencode(q), ""))


def title_of(page, url):
    for pat in (r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)',
                r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:title',
                r"<title[^>]*>(.*?)</title>"):
        m = re.search(pat, page, re.I | re.S)
        if m:
            t = re.sub(r"\s+", " ", html.unescape(m.group(1))).strip()
            t = re.split(r"\s+[|\-–:]\s+(?=[^|\-–:]*$)", t)[0] if len(t) > 60 else t
            if t:
                return t[:80]
    return urlsplit(url).netloc.replace("www.", "")


def main():
    cfg = pw.load(pw.WATCHLIST, {"items": []})
    url = clean(os.environ.get("ITEM_URL", ""))
    if not url:
        pw.notify(cfg, "Tracker: link not added", "That didn't look like a product link. Try sharing from the product page.")
        sys.exit(0)
    raw_t = (os.environ.get("ITEM_TARGET") or "").strip()
    target = pw._num(raw_t) if raw_t else None

    items = cfg.setdefault("items", [])
    existing = next((i for i in items if clean(i.get("url", "")) == url), None)

    page = None
    try:
        page = pw.fetch(url)
    except Exception as e:
        print("Could not load page now:", e)

    if existing:
        if target is not None:
            existing["target"] = target
        existing.pop("paused", None)
        item = existing
        verb = "Updated"
    else:
        item = {"name": title_of(page, url) if page else urlsplit(url).netloc, "url": url}
        if target is not None:
            item["target"] = target
        items.insert(0, item)
        verb = "Added"

    with open(pw.WATCHLIST, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
        f.write("\n")

    state = pw.load(pw.STATE, {})
    price = None
    if page:
        price, _ = pw.extract(page, item)
    # record the first price so later checks can spot a drop
    if price is not None:
        now_iso = pw.datetime.now().astimezone().isoformat(timespec="seconds")
        st = state.setdefault(url, {})
        hist = st.get("history", [])
        if not hist or hist[-1][1] != price:
            hist.append([now_iso, price])
        st.update(name=item["name"], target=item.get("target"), price=price,
                  low=min(price, st.get("low", price)), high=max(price, st.get("high", price)),
                  checked=now_iso, history=hist[-60:])
        st.pop("error", None)
        pw.save_state(state)

    t = item.get("target")
    tgt = f", target ${t:,.2f}" if t is not None else ", alerts on any drop"
    if price is not None:
        msg = f"{item['name']}: now ${price:,.2f}{tgt}"
    else:
        msg = f"{item['name']}: couldn't read the price yet (the site may block checks){tgt}"
    pw.notify(cfg, f"Tracker: {verb.lower()} item", msg, url)


if __name__ == "__main__":
    main()
