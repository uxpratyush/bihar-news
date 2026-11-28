# बिहार समाचार – Deployment Guide

## Repository layout

```
bihar-news/
├── app.py
├── update_news.py
├── requirements.txt
├── news.json                      # created automatically by the first run
└── .github/workflows/daily_pull.yml
```

---

## Step 1 – Validate the RSS feeds locally (important)

Publishers change RSS URLs often, and the URLs in `update_news.py` could not be
tested while this code was written. Check them before going live:

```bash
python -m venv venv && source venv/bin/activate     # Windows: venv\Scripts\activate
pip install -r requirements.txt
python update_news.py --check
```

Each feed prints `[OK]`, `[WARN]` or `[FAIL]`. Fix or replace any broken URL in the
`FEEDS` list (find a site's feed by searching "<site name> Bihar RSS" or looking for the
RSS icon / `/rss` page). Aim for 10 working feeds. Then generate the real file:

```bash
python update_news.py        # writes news.json
streamlit run app.py         # preview at http://localhost:8501
```

## Step 2 – Create the Google Sheet CMS

1. Create a new Google Sheet. Row 1 must be these headers:

   | date | title | content | author | link | status |
   |------|-------|---------|--------|------|--------|

   - `date` – `29/11/2026` or `2026-11-29` (day-first is assumed for `dd/mm/yyyy`)
   - `title`, `content` – required. Line breaks and Markdown (**bold**, lists) work in `content`.
   - `author`, `link` – optional
   - `status` – optional. Write `draft` to hide a row; leave blank or anything else to publish.
   - Hindi headers (`दिनांक`, `शीर्षक`, `विवरण`, `लेखक`, `लिंक`, `स्थिति`) also work.

2. **File → Share → Publish to web**
3. In the dialog choose the correct **sheet tab** (not "Entire document") and format
   **Comma-separated values (.csv)** → **Publish**.
4. Copy the link (`https://docs.google.com/spreadsheets/d/e/....../pub?output=csv`).

> Google caches published CSVs for a few minutes, and the app caches for 60 seconds, so
> a new row appears within roughly 1–6 minutes. The "रिफ्रेश" button clears the app-side cache.
> Anyone with the link can read the published data, so never put private information in the sheet.

## Step 3 – Push to GitHub

1. Create a **new repository** on GitHub (public is simplest for Streamlit Community Cloud;
   private repos also work once you authorize Streamlit).
2. From the project folder:

```bash
git init
git add .
git commit -m "Initial commit"
git branch -M main
git remote add origin https://github.com/<your-username>/bihar-news.git
git push -u origin main
```

## Step 4 – Allow GitHub Actions to commit

1. Repo → **Settings → Actions → General**
2. Under **Workflow permissions** choose **Read and write permissions** → **Save**.
3. Open the **Actions** tab. If asked, click **"I understand my workflows, enable them"**.
4. Select **Update Bihar News → Run workflow** to test it once manually. A green run adds a
   commit that updates `news.json`.

Schedule (already configured): **07:00 IST** and **14:00 IST** daily. GitHub cron can run
5–30 minutes late at busy times; this is normal. Edit the two `cron:` lines to change timings
(cron is UTC; IST = UTC + 5:30).

## Step 5 – Deploy on Streamlit Community Cloud

1. Go to <https://share.streamlit.io> and sign in with GitHub.
2. Click **Create app → Deploy a public app from GitHub**.
3. Fill in:
   - **Repository:** `<your-username>/bihar-news`
   - **Branch:** `main`
   - **Main file path:** `app.py`
4. Open **Advanced settings** and:
   - choose **Python 3.11**
   - paste into **Secrets**:

   ```toml
   SHEET_CSV_URL = "https://docs.google.com/spreadsheets/d/e/XXXXXXXX/pub?output=csv"
   ```
5. Click **Deploy**. The first build takes a couple of minutes.
6. Optionally set a custom sub-domain under **Settings → General** (e.g. `bihar-samachar.streamlit.app`).

## How the pieces stay in sync

- GitHub Action runs twice daily → overwrites `news.json` → commits to `main`.
- Streamlit Cloud watches the branch and redeploys automatically after each commit,
  so the four news tabs update by themselves.
- The Editor tab reads the Google Sheet directly, so it needs no commit or redeploy.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Action fails with `permission denied` / 403 on push | Step 4: enable *Read and write permissions* |
| Action fails with "No items fetched" | All feeds failed; run `--check` and fix URLs. Old `news.json` is kept untouched. |
| A section is always empty | Fewer than expected items matched that category; add keywords to `CATEGORY_KEYWORDS` |
| Non-Bihar stories appear | Set `bihar_only: False` for that feed so the Bihar keyword filter applies |
| Editor tab: "missing_columns" | Header names in row 1 don't match Step 2 |
| Editor tab shows nothing | Make sure the *sheet tab* (not entire document) was published as CSV, and dates are valid |
| App shows old news | Check the repo's latest commit time; the Streamlit app reboots on new commits |
| App is "asleep" | Free apps sleep after ~12 hours of no traffic; a visitor can wake it with one click |

## Notes

- **Copyright:** the app shows only headline, a short snippet and a link back to the publisher,
  which is the standard aggregator pattern. Don't copy full articles.
- **Scheduled workflows** on GitHub are paused after 60 days of no repo activity; the
  bot's own commits normally keep it alive, but check the Actions tab occasionally.
- **Tuning categories:** the classifier scores keywords (title match = 3 points, snippet = 1),
  breaks ties in the order crime → market → entertainment → politics, and defaults to
  Socio-Political when nothing matches. Edit `CATEGORY_KEYWORDS` in `update_news.py` to adjust.
