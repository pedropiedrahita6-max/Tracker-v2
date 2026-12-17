# Price watch on GitHub + iPhone

GitHub checks your product pages every 5 minutes. When a price drops, hits your target, or comes back in stock, your iPhone gets a push through the free **ntfy** app. A dashboard page in the same repo sits on your home screen like an app and shows every price with its history.

```
GitHub Actions (every 5 min) ──► price_watch.py ──► ntfy push ──► iPhone notification
            │                                                     (tap opens the store)
            └──► saves state.json ──► GitHub Pages dashboard ──► home-screen app
```

## Setup (about 10 minutes, all free)

**1. Make the repo**
- Go to github.com, then **New repository**. Name it `price-watch` and make it **Public**. Public repos get unlimited free Actions minutes and free Pages.
- Click **uploading an existing file** and drag in everything from this folder, **including the `.github` folder**. If drag-and-drop skips that folder, create the file by hand instead: **Add file → Create new file**, name it `.github/workflows/price-watch.yml`, and paste the contents in.

**2. Phone alerts**
- Install **ntfy** from the App Store, tap **+** and subscribe to a long random topic name, e.g. `pw-7fk29xq3m`. Anyone who knows the name can read your alerts, so keep it random.
- In the repo: **Settings → Secrets and variables → Actions → New repository secret**. Set the name to `NTFY_TOPIC` and the value to your topic name.
- Keeping the topic in a secret means it never appears in the public repo.

**3. Let the workflow save prices**
- **Settings → Actions → General → Workflow permissions**: choose **Read and write permissions** and save.

**4. Turn on the dashboard**
- **Settings → Pages**: set Source to **Deploy from a branch**, Branch `main`, folder `/ (root)`, then save.
- After a minute it's live at `https://<your-username>.github.io/price-watch/`.

**5. Put it on your iPhone**
- Open that link in **Safari**, tap **Share → Add to Home Screen**. It opens full-screen with its own icon.

**6. Add your products**
- Tap **Edit watchlist** in the app, or edit `watchlist.json` on GitHub. Put in real product links and target prices, then commit.
- Saving starts a check right away. You can also run one any time from **Actions → Price watch → Run workflow**.
- Open the run's log to see the price it found for each item.

## Good to know
- **Timing:** 5 minutes is GitHub's fastest schedule, and runs often start 5–15 minutes late when GitHub is busy. For sales that sell out in seconds, run `python price_watch.py` on your PC as well. It checks on its own timer and sends to the same ntfy topic. Make sure `NTFY_TOPIC` is set on the PC too: on Windows, run `setx NTFY_TOPIC pw-7fk29xq3m` once, or put `"ntfy_topic"` in your local copy of the watchlist.
- **Blocked sites:** some stores block GitHub's servers (you'll see HTTP 403/503 on the item). Amazon blocks it almost always, so use Keepa or CamelCamelCamel there. If a page shows "price not found", see the `price_regex` tip below.
- **Stays running:** GitHub pauses scheduled workflows in repos with no activity for 60 days. The price-saving commits count as activity, but if it ever stops, press **Enable workflow** on the Actions tab.
- **Public repo:** anyone can see your watchlist and prices. Your ntfy topic stays hidden in the secret.

## price_regex
If a site's price isn't found, view the page source, find the price, and add a pattern whose first group captures the number:
```json
{ "name": "...", "url": "...", "target": 99, "price_regex": "\"currentPrice\":\\s*([\\d.]+)" }
```
In the pattern, `\\d` means a digit and `\\s*` means optional spaces.
