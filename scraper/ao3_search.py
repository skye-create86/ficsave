import os
import subprocess
import tempfile
import time
import urllib.parse

from bs4 import BeautifulSoup

AO3_BASE = "https://archiveofourown.org"
SEARCH_DELAY = 3  # seconds between searches — be respectful to AO3

CURL_FLAGS = [
    'curl', '-s', '--max-time', '30', '--compressed',
    '-A', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36',
    '-H', 'Accept: text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    '-H', 'Accept-Language: en-US,en;q=0.9',
    '-L',
]


def _curl_get(url: str, cookie_file: str) -> str:
    """Fetch a URL using system curl with a persistent cookie jar."""
    cmd = CURL_FLAGS + ['-c', cookie_file, '-b', cookie_file, url]
    result = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    return result.stdout


def _curl_post_form(url: str, cookie_file: str, fields: dict, referer: str = None) -> str:
    """POST a form via curl. Each field is passed as --data-urlencode to handle special characters."""
    cmd = list(CURL_FLAGS)
    if referer:
        cmd += ['-H', f'Referer: {referer}']
    cmd += ['-c', cookie_file, '-b', cookie_file]
    for key, val in fields.items():
        cmd += ['--data-urlencode', f'{key}={val}']
    cmd.append(url)
    result = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    return result.stdout


def create_session(username: str = None, password: str = None) -> dict:
    """Create an AO3 session. Logs in with credentials if provided, otherwise uses a guest session."""
    cookie_file = tempfile.mktemp(suffix='.txt', prefix='ficsave_ao3_')
    logged_in = False

    if username and password:
        try:
            login_url = f"{AO3_BASE}/users/login"
            # Get login page to grab the CSRF token AO3 requires
            html = _curl_get(login_url, cookie_file)
            soup = BeautifulSoup(html, 'html.parser')
            token_el = soup.select_one('input[name="authenticity_token"]')
            if not token_el:
                print("[AO3] Could not find CSRF token on login page — proceeding as guest")
            else:
                token = token_el.get('value', '')
                response = _curl_post_form(login_url, cookie_file, {
                    'authenticity_token': token,
                    'user[login]':        username,
                    'user[password]':     password,
                    'user[remember_me]':  '1',
                    'commit':             'Log In',
                }, referer=login_url)
                # AO3 keeps you on the login form if login failed; redirects away if it succeeded
                result_soup = BeautifulSoup(response, 'html.parser')
                if result_soup.select_one('form#new_user'):
                    print("[AO3] Login failed — check username and password in Setup")
                else:
                    logged_in = True
                    print(f"[AO3] Logged in as {username}")
        except Exception as e:
            print(f"[AO3] Login error: {e} — proceeding as guest")

    if not logged_in:
        try:
            _curl_get(f"{AO3_BASE}/works/search", cookie_file)
        except Exception as e:
            print(f"[AO3] Guest session warning: {e} — proceeding anyway")

    return {'cookie_file': cookie_file, 'logged_in': logged_in}


def search_fic(session: dict, title: str, author: str = None) -> tuple:
    """Search AO3 for a fic by title + optional author.
    Returns (ao3_url or None, has_podfic bool)."""
    if not title:
        return None, False

    cookie_file = session.get('cookie_file', '')
    title_lower = title.lower()

    # Build search attempts: title+author, title-only, then partial title fallbacks
    words = title.split()
    partial = ' '.join(words[:4]) if len(words) > 4 else None
    attempts = []
    if author:
        attempts.append((title, author))
    attempts.append((title, None))
    if partial and author:
        attempts.append((partial, author))
    if partial:
        attempts.append((partial, None))

    for attempt_title, attempt_author in attempts:
        skip_author_check = (attempt_author == '__no_author_check__')
        params = {'work_search[title]': attempt_title, 'commit': 'Search Works'}
        if attempt_author and not skip_author_check:
            params['work_search[creators]'] = attempt_author

        url = f"{AO3_BASE}/works/search?{urllib.parse.urlencode(params)}"

        try:
            html = _curl_get(url, cookie_file)
        except Exception as e:
            print(f"[AO3 search] curl error: {e}")
            return None, False

        soup = BeautifulSoup(html, 'html.parser')
        works = soup.select('li.work.blurb')
        print(f"[AO3 search] title={title!r} author={attempt_author!r} works={len(works)}")

        has_podfic = False
        for work in works:
            link = work.select_one('h4.heading a[href^="/works/"]')
            if not link:
                continue
            result_title = link.get_text(strip=True)
            result_title_lower = result_title.lower()

            # Flag if a podfic of this fic appears in results
            if 'podfic' in result_title_lower and title_lower in result_title_lower:
                has_podfic = True

            if not (title_lower in result_title_lower or result_title_lower in title_lower):
                continue

            # Skip podfic entries when looking for the original
            if 'podfic' in result_title_lower:
                has_podfic = True
                continue

            # Verify author if we have one and aren't in no-author-check mode
            if author and not skip_author_check:
                author_link = work.select_one('a[rel="author"]')
                result_author = author_link.get_text(strip=True).lower() if author_link else ''
                if author.lower() not in result_author and result_author not in author.lower():
                    continue

            path = link['href'].split('?')[0]
            return f"{AO3_BASE}{path}", has_podfic

        print(f"[AO3 search] no match in {len(works)} results")

    return None, False


def scrape_work(session: dict, url: str) -> dict:
    """Scrape full metadata from an AO3 work page. Returns a dict of fields."""
    import re as _re
    cookie_file = session.get('cookie_file', '')
    try:
        html = _curl_get(url, cookie_file)
    except Exception as e:
        print(f"[AO3 scrape] error fetching {url}: {e}")
        return {}

    soup = BeautifulSoup(html, 'html.parser')
    meta = {}

    # Bail early if we didn't get a real work page
    if not soup.select_one('h2.title.heading') and not soup.select_one('div#workskin'):
        print(f"[AO3 scrape] page does not look like a work — skipping")
        return {}

    # Title (canonical AO3 spelling)
    title_el = soup.select_one('h2.title.heading')
    if title_el:
        meta['fic_title'] = title_el.get_text(strip=True)

    # Author(s) — deduplicate in case multiple pseuds map to same author
    authors = list(dict.fromkeys(
        a.get_text(strip=True) for a in soup.select('a[rel="author"]')
    ))
    if authors:
        meta['author'] = ', '.join(authors)

    # Summary
    summary_el = soup.select_one('div.summary blockquote.userstuff')
    if summary_el:
        meta['summary'] = summary_el.get_text(separator=' ', strip=True)

    # Tag fields — try dd.CLASS.tags first, then dd.CLASS alone
    def get_tags(cls):
        for sel in (f'dd.{cls}.tags', f'dd.{cls}'):
            dd = soup.select_one(sel)
            if dd:
                items = [a.get_text(strip=True) for a in dd.select('li a')]
                if items:
                    return ', '.join(items)
        return None

    meta['rating'] = get_tags('rating')
    meta['warnings'] = get_tags('warning')
    meta['categories'] = get_tags('category')
    meta['fandom'] = get_tags('fandom')
    meta['relationship'] = get_tags('relationship')
    meta['characters'] = get_tags('character')
    meta['additional_tags'] = get_tags('freeform')

    # Language — plain text, not in li/a
    lang_dd = soup.select_one('dd.language')
    if lang_dd:
        meta['language'] = lang_dd.get_text(strip=True)

    # Series
    series_dd = soup.select_one('dd.series')
    if series_dd:
        series_link = series_dd.select_one('a[href^="/series/"]')
        if series_link:
            meta['series_name'] = series_link.get_text(strip=True)
            meta['series_url'] = AO3_BASE + series_link['href']
        # Position: <strong>3</strong> inside series block
        strong = series_dd.find('strong')
        if strong:
            meta['series_position'] = strong.get_text(strip=True)
        else:
            m = _re.search(r'Part\s+(\d+)', series_dd.get_text())
            if m:
                meta['series_position'] = m.group(1)

    # Stats — query document-wide so nesting doesn't matter
    def stat(cls):
        el = soup.select_one(f'dd.{cls}')
        return el.get_text(strip=True) if el else None

    meta['published_date'] = stat('published')
    meta['updated_date'] = stat('status')        # "Completed:" or "Updated:" label → dd.status
    words = stat('words')
    meta['word_count'] = words.replace(',', '') if words else None
    meta['chapter_count'] = stat('chapters')

    found = [k for k, v in meta.items() if v]
    missing = [k for k, v in meta.items() if not v]
    print(f"[AO3 scrape] found={found}")
    if missing:
        print(f"[AO3 scrape] missing={missing}")
    return {k: v for k, v in meta.items() if v}


def cleanup_session(session: dict):
    """Remove the temp cookie file."""
    cookie_file = session.get('cookie_file', '')
    if cookie_file and os.path.exists(cookie_file):
        try:
            os.remove(cookie_file)
        except Exception:
            pass


def search_all(session: dict, fics: list, progress_callback=None) -> dict:
    """Search AO3 for each fic. Returns dict mapping fic id -> ao3_url."""
    results = {}
    searchable = [f for f in fics if f.get('fic_title') and not f.get('ao3_url')]

    for fic in searchable:
        fic_id = fic['id']
        title = fic.get('fic_title', '')
        author = fic.get('author')

        ao3_url = search_fic(session, title, author)
        results[fic_id] = ao3_url

        if progress_callback:
            progress_callback(title, ao3_url)

        time.sleep(SEARCH_DELAY)

    return results
