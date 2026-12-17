"""
price_watch.py - checks product pages you list and pings your phone when
the price drops, hits your target, or the item comes back in stock.

Run:  python price_watch.py            (keeps running, checks on a timer)
      python price_watch.py --once     (one check of every item, then exit)
      python price_watch.py --test     (sends a test notification)

Edit watchlist.json to add products. On GitHub, set the NTFY_TOPIC secret. No extra packages needed (stdlib only).
"""
import json, re, sys, time, random, html, os, urllib.request, urllib.error
from html.parser import HTMLParser
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
WATCHLIST = os.path.join(HERE, "watchlist.json")
STATE = os.path.join(HERE, "state.json")
MIN_INTERVAL = 120  # seconds; never check one page more often than this (be polite, avoid blocks)
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")


# ---------- notifications ----------
def notify(cfg, title, message, url=None):
    stamp = datetime.now().strftime("%H:%M:%S")
    print(f"\n[{stamp}] *** {title} ***\n           {message}\n           {url or ''}")
    try:
        if os.name == "nt":
            import winsound
            for _ in range(3):
                winsound.Beep(1000, 250)
        else:
            print("\a", end="", flush=True)
    except Exception:
        pass
    topic = os.environ.get("NTFY_TOPIC") or cfg.get("ntfy_topic")
    if topic:  # free push to phone: install the ntfy app and subscribe to the same topic
        try:
            req = urllib.request.Request(
                "https://ntfy.sh/" + topic, data=message.encode("utf-8"),
                headers={"Title": title.encode("ascii", "ignore").decode(),
                         "Priority": "high", "Tags": "moneybag",
                         **({"Click": url} if url else {})})
            urllib.request.urlopen(req, timeout=15).read()
        except Exception as e:
            print("  (ntfy push failed:", e, ")")
    hook = os.environ.get("DISCORD_WEBHOOK") or cfg.get("discord_webhook")
    if hook:
        try:
            body = json.dumps({"content": f"**{title}**\n{message}\n{url or ''}"}).encode()
            req = urllib.request.Request(hook, data=body, headers={
                "Content-Type": "application/json", "User-Agent": UA})
            urllib.request.urlopen(req, timeout=15).read()
        except Exception as e:
            print("  (Discord push failed:", e, ")")


# ---------- fetching & price extraction ----------
def fetch(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept-Language": "en-US,en;q=0.9",
        "Accept": "text/html,application/xhtml+xml"})
    with urllib.request.urlopen(req, timeout=25) as r:
        raw = r.read()
        enc = r.headers.get_content_charset() or "utf-8"
    return raw.decode(enc, "replace")


class _Scan(HTMLParser):
    """Collects JSON-LD blocks, meta tags and itemprop=price values."""
    def __init__(self):
        super().__init__()
        self.ld, self.meta, self.itemprop = [], {}, []
        self._in_ld = False
        self._buf = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "script" and (a.get("type") or "").lower() == "application/ld+json":
            self._in_ld, self._buf = True, []
        if tag == "meta":
            k = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
            if k and a.get("content"):
                self.meta.setdefault(k, a["content"])
        if a.get("itemprop") in ("price", "lowPrice"):
            v = a.get("content") or a.get("value")
            if v:
                self.itemprop.append(v)

    def handle_data(self, data):
        if self._in_ld:
            self._buf.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self._in_ld:
            self._in_ld = False
            self.ld.append("".join(self._buf))


def _num(v):
    if v is None:
        return None
    s = re.sub(r"[^\d.,]", "", str(v))
    if not s:
        return None
    if "," in s and "." in s:          # 1,299.99  or  1.299,99
        s = s.replace(",", "") if s.rfind(".") > s.rfind(",") else s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".") if re.search(r",\d{2}$", s) else s.replace(",", "")
    try:
        f = float(s)
        return f if f > 0 else None
    except ValueError:
        return None


def _walk(o):
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from _walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v)


def extract(page, item):
    """Return (price, in_stock or None). Tries: custom regex, JSON-LD, meta, itemprop."""
    if item.get("price_regex"):
        m = re.search(item["price_regex"], page, re.S)
        if m:
            return _num(m.group(1)), None
    sc = _Scan()
    try:
        sc.feed(page)
    except Exception:
        pass
    for block in sc.ld:
        try:
            data = json.loads(html.unescape(block.strip()))
        except Exception:
            continue
        prices, stock = [], None
        for node in _walk(data):
            t = node.get("@type")
            t = t if isinstance(t, list) else [t]
            if any(x in ("Offer", "AggregateOffer") for x in t):
                p = _num(node.get("price") or node.get("lowPrice"))
                if p is None and isinstance(node.get("priceSpecification"), dict):
                    p = _num(node["priceSpecification"].get("price"))
                if p:
                    prices.append(p)
                av = str(node.get("availability", ""))
                if av:
                    s = ("InStock" in av or "LimitedAvailability" in av or "PreOrder" in av)
                    stock = s if stock is None else (stock or s)
        if prices:
            return min(prices), stock
    for k in ("product:price:amount", "og:price:amount", "price", "twitter:data1"):
        p = _num(sc.meta.get(k))
        if p:
            return p, None
    for v in sc.itemprop:
        p = _num(v)
        if p:
            return p, None
    return None, None


# ---------- main loop ----------
def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save_state(state):
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    os.replace(tmp, STATE)


def check(item, cfg, state):
    url, name = item["url"], item.get("name") or item["url"]
    st = state.setdefault(url, {})
    try:
        price, stock = extract(fetch(url), item)
    except urllib.error.HTTPError as e:
        print(f"  {name}: HTTP {e.code} (site may block scripts; see README)")
        st["error"] = f"HTTP {e.code}"
        return
    except Exception as e:
        print(f"  {name}: could not load ({e})")
        st["error"] = "could not load"
        return
    if price is None:
        print(f"  {name}: price not found on page (add a price_regex, see README)")
        st["error"] = "price not found"
        return
    st.pop("error", None)

    last, target = st.get("price"), item.get("target")
    tag = f"${price:,.2f}" + (f" (was ${last:,.2f})" if last and last != price else "")
    print(f"  {name}: {tag}" + ("" if stock is None else ("  in stock" if stock else "  OUT of stock")))

    if last is not None and price < last - 0.005:
        pct = (1 - price / last) * 100
        notify(cfg, f"Price drop: {name}", f"${last:,.2f} -> ${price:,.2f} ({pct:.0f}% off)", url)
    if target and price <= target and not st.get("hit_target"):
        notify(cfg, f"Target hit: {name}", f"Now ${price:,.2f}, your target ${target:,.2f}", url)
        st["hit_target"] = True
    if target and price > target:
        st["hit_target"] = False
    if stock is True and st.get("in_stock") is False:
        notify(cfg, f"Back in stock: {name}", f"Available at ${price:,.2f}", url)

    now_iso = datetime.now().astimezone().isoformat(timespec="seconds")
    hist = st.get("history", [])
    if not hist or hist[-1][1] != price:
        hist.append([now_iso, price])
    st.update(name=name, target=target, price=price, low=min(price, st.get("low", price)),
              high=max(price, st.get("high", price)), checked=now_iso, history=hist[-60:])
    if stock is not None:
        st["in_stock"] = stock


def main():
    cfg = load(WATCHLIST, None)
    if not cfg:
        sys.exit("watchlist.json not found next to this script.")
    if "--test" in sys.argv:
        notify(cfg, "Price watch test", "Notifications are working.", None)
        return
    state = load(STATE, {})
    items = [i for i in cfg.get("items", []) if i.get("url") and not i.get("paused")]
    every = max(MIN_INTERVAL, int(cfg.get("check_every_seconds", 300)))
    print(f"Watching {len(items)} item(s), every ~{every}s. Ctrl+C to stop.")
    due = {i["url"]: 0 for i in items}
    while True:
        now = time.time()
        ran = False
        for it in items:
            if now >= due[it["url"]]:
                check(it, cfg, state)
                due[it["url"]] = now + max(MIN_INTERVAL, int(it.get("check_every_seconds", every))) \
                    + random.uniform(0, 20)
                ran = True
                time.sleep(random.uniform(2, 5))  # spread requests out
        if ran:
            save_state(state)
        if "--once" in sys.argv:
            save_state(state)
            return
        time.sleep(5)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nStopped.")
