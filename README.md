# FicSave: TikTok Fanfic Rec Extractor

I made this for us. It's free. No promises, but it mostly works.

---

## What it does

You've got a folder full of saved TikTok videos that recommend fanfics — mostly AO3 recs. You don't want to rewatch all of them to remember what was in them. FicSave watches them for you and dumps the fic details into a spreadsheet.

It works by:
1. Downloading the TikTok video
2. Pulling out frames
3. Sending those frames to Claude's vision AI (using **your** API key)
4. Extracting the fic title, author, ship, fandom, rating, word count, summary, and AO3 URL
5. Putting it all in a neat table you can export to CSV, Excel, or Google Sheets

Works best on videos that show AO3 pages directly (~75-80% of fic rec videos). If someone's just talking about a fic or the video is blurry, it'll flag it for manual review.

---

## Requirements

- Python 3.10 or newer
- An Anthropic API key — get one free at [console.anthropic.com](https://console.anthropic.com)
- ffmpeg installed on your system (yt-dlp needs it)
  - Windows: `winget install ffmpeg` or grab it from [ffmpeg.org](https://ffmpeg.org)
  - Mac: `brew install ffmpeg`

> **Security note:** FicSave runs entirely on your own computer and only talks to Anthropic's API and AO3. Run it on your local machine only — do not expose port 5000 to the internet.

---

## Install & run

```bash
# 1. Clone or download this repo and open the folder
cd tiktok-fic-scraper

# 2. Create a virtual environment
python -m venv venv

# 3. Activate it
#    Windows:
venv\Scripts\activate
#    Mac/Linux:
source venv/bin/activate

# 4. Install dependencies
pip install -r requirements.txt

# 5. Run it
python run.py
```

It'll open your browser automatically at `http://localhost:5000`.

**Windows shortcut:** Double-click `start.bat` — it handles everything automatically on first run.

---

## First time setup

The Setup page has a few sections. Only the API key is required — everything else is optional.

**Anthropic API key (required)**
Paste your key from [console.anthropic.com](https://console.anthropic.com). It's saved to `config.json` on your computer and goes nowhere except directly to Anthropic's API when you process a video.

**AO3 account (optional but recommended)**
If you add your AO3 username and password, FicSave will log in to AO3 on your behalf. This lets it find fics that are locked to registered users only — without it, those fics just silently come back with no results and end up in your review queue. Credentials are stored in `config.json` and are only ever sent directly to archiveofourown.org.

**Google Sheets (optional)**
See the [Google Sheets setup](#google-sheets-setup) section below.

**Faves app (optional)**
See the [Faves import](#faves-import) section below.

---

## How to use it

1. Go to **Process** and paste TikTok URLs, one per line
2. Click **Process Videos** and watch it go
3. Go to **Results** to see what was extracted — you can click any cell to edit it
4. Export to CSV or Excel from the Results page
5. Anything it couldn't extract shows up in **Review** — open those TikToks manually and fill in what it missed

---

## Google Sheets setup

FicSave can push your results directly to a Google Sheet. To set it up:

1. Create a new Google Sheet (or open an existing one)
2. Click **Extensions → Apps Script**
3. Delete everything in the editor and paste the entire contents of `google_apps_script.js` from this repo
4. Click **Save**, then **Deploy → New deployment**
   - Type: **Web app**
   - Execute as: **Me**
   - Who has access: **Anyone**
5. Click **Deploy** and copy the web app URL it gives you
6. Paste that URL into FicSave Setup → Google Sheets, along with the tab name you want to write to
7. Click **Test Connection** to confirm it's working

The script also adds a **FicSave** menu to your spreadsheet with tools for removing duplicates and moving rows between tabs.

> The web app URL acts like a password — anyone who has it can write to your sheet, so don't post it publicly.

---

## Faves import

If you use the [Faves](https://joinfaves.com) app to save TikTok videos, FicSave can pull your saved folders directly.

To connect it:
1. Open Faves in your browser and log in
2. Press **F12** to open developer tools → click the **Console** tab
3. Type `allow pasting` and press Enter
4. Paste `JSON.stringify(localStorage)` and press Enter
5. Find the `jwt` value and copy it into FicSave Setup → Faves JWT
6. Find the `installUUID` value and copy it into the Install UUID field

The JWT token expires after a few months — if importing stops working, come back and refresh it the same way.

---

## TikTok bookmarklet

On the Process page there's a bookmarklet you can drag to your browser's bookmarks bar. Go to any TikTok collection page, click it, and it'll scroll through the whole collection and send every URL straight to FicSave — no copying and pasting.

---

## Cost

Each video costs roughly **$0.01–$0.05** in Anthropic API credits depending on video length and how many frames it analyzes. You pay Anthropic directly. FicSave costs nothing and has no servers.

---

## Limitations

- Only works on public TikTok videos
- Works best when the video clearly shows an AO3 page
- If someone's just talking or the text is small/blurry, it'll end up in manual review
- Fics locked to AO3 registered users won't be found unless you add your AO3 credentials in Setup

---

## License

MIT — see `LICENSE`. Do whatever you want with it.

---

## Send me a message if it breaks

Open an issue on GitHub or find me on Tumblr. No guarantees but I'll try to help.

---

*Made with love for the fandom community. Share it around.*
