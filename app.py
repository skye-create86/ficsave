import io
import json
import os
import shutil
import tempfile
import time
from datetime import datetime

from flask import Flask, Response, jsonify, redirect, render_template, request, send_file, url_for

from config import (get_api_key, has_api_key, save_api_key,
                    get_ao3_credentials, save_ao3_credentials, has_ao3_credentials,
                    get_sheets_config, save_sheets_config, has_sheets_config,
                    get_faves_credentials, save_faves_credentials, has_faves_credentials)
from scraper.analyzer import analyze_frames, analyze_comments
from scraper.ao3_search import create_session as ao3_create_session, search_fic as ao3_search_fic, scrape_work as ao3_scrape_work, cleanup_session as ao3_cleanup, SEARCH_DELAY
from scraper.database import delete_all_fics, delete_fic, get_all_fics, init_db, save_fic, update_fic, url_exists
from scraper.downloader import download_comments, download_media
from scraper.extractor import extract_frames, frames_from_images

app = Flask(__name__)
app.secret_key = os.urandom(24)

init_db()

# In-memory job store (local tool, single user, no persistence needed)
_jobs: dict = {}

# Pending imports from bookmarklet (TikTok) or other external sources
_pending_imports: list = []


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route('/')
def index():
    return redirect(url_for('setup') if not has_api_key() else url_for('process'))


@app.route('/setup', methods=['GET'])
def setup():
    creds = get_ao3_credentials()
    sheets_cfg = get_sheets_config()
    return render_template('setup.html',
                           has_key=has_api_key(),
                           has_ao3=has_ao3_credentials(),
                           ao3_username=creds['username'],
                           has_sheets=has_sheets_config(),
                           sheets_url=sheets_cfg['script_url'],
                           sheets_tab=sheets_cfg['tab_name'],
                           has_faves=has_faves_credentials())


@app.route('/setup/api', methods=['POST'])
def setup_api():
    key = request.form.get('api_key', '').strip()
    if key and key != 'existing-key-hidden':
        save_api_key(key)
    return redirect(url_for('setup'))


@app.route('/setup/ao3', methods=['POST'])
def setup_ao3():
    username = request.form.get('ao3_username', '').strip()
    password = request.form.get('ao3_password', '').strip()
    if username and password and password != 'existing-password-hidden':
        save_ao3_credentials(username, password)
    return redirect(url_for('setup'))


@app.route('/setup/sheets', methods=['POST'])
def setup_sheets():
    script_url = ''.join(request.form.get('script_url', '').split())  # strip all whitespace
    tab_name = request.form.get('tab_name', 'Sheet1').strip() or 'Sheet1'
    if script_url:
        save_sheets_config(script_url, tab_name)
    return redirect(url_for('setup'))


@app.route('/setup/sheets/test', methods=['POST'])
def test_sheets():
    from scraper.sheets import test_connection
    cfg = get_sheets_config()
    if not has_sheets_config():
        return jsonify({'ok': False, 'error': 'Sheets not configured yet.'})
    result = test_connection(cfg['script_url'], cfg['tab_name'])
    return jsonify(result)


@app.route('/setup/ao3/test', methods=['POST'])
def test_ao3():
    try:
        creds = get_ao3_credentials()
        session = ao3_create_session(
            username=creds.get('username') or None,
            password=creds.get('password') or None,
        )
        logged_in = session.get('logged_in', False)
        ao3_cleanup(session)
        if has_ao3_credentials() and logged_in:
            return jsonify({'ok': True, 'message': f'Logged in as {creds["username"]} — locked fics will be found.'})
        elif has_ao3_credentials() and not logged_in:
            return jsonify({'ok': False, 'error': 'Login failed — double-check your AO3 username and password.'})
        else:
            return jsonify({'ok': True, 'message': 'AO3 reachable (no credentials saved — locked fics will be skipped).'})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)})


@app.route('/process')
def process():
    return render_template('index.html')


@app.route('/results')
def results():
    return render_template('results.html')


@app.route('/review')
def review():
    return render_template('review.html')


# ---------------------------------------------------------------------------
# Processing — two-step: POST to queue, then GET SSE stream
# ---------------------------------------------------------------------------

@app.route('/start', methods=['POST'])
def start():
    data = request.get_json()
    urls = [u.strip() for u in (data.get('urls') or []) if u.strip()]
    comment_urls = set(u.strip() for u in (data.get('comment_urls') or []) if u.strip())
    all_urls = urls + [u for u in comment_urls if u not in urls]
    if not all_urls:
        return jsonify({'error': 'No URLs provided'}), 400
    job_id = datetime.now().strftime('%Y%m%d%H%M%S%f')
    _jobs[job_id] = {'urls': all_urls, 'comment_urls': comment_urls}
    return jsonify({'job_id': job_id, 'total': len(all_urls)})


@app.route('/stream/<job_id>')
def stream(job_id):
    job = _jobs.get(job_id)
    if not job:
        return jsonify({'error': 'Job not found'}), 404

    urls = job['urls']
    comment_urls = job['comment_urls']
    api_key = get_api_key()

    def generate():
        # Create AO3 session — log in if credentials are configured
        creds = get_ao3_credentials()
        try:
            ao3_client = ao3_create_session(
                username=creds.get('username') or None,
                password=creds.get('password') or None,
            )
        except Exception as e:
            print(f"[AO3] session failed: {e} — will try searches anyway")
            ao3_client = {'cookie_file': '', 'logged_in': False}

        total = len(urls)
        for i, url in enumerate(urls):
            pull_comments = url in comment_urls

            def event(kind, msg, extra=None):
                payload = {'type': kind, 'message': msg, 'index': i, 'total': total, 'url': url}
                if extra:
                    payload.update(extra)
                return f'data: {json.dumps(payload)}\n\n'

            # Skip URLs already in the database
            if url_exists(url):
                yield event('skip', f'[{i+1}/{total}] Already in database — skipping')
                continue

            yield event('progress', f'[{i+1}/{total}] Downloading...')

            temp_dir = tempfile.mkdtemp()
            try:
                media = download_media(url, temp_dir)

                if media['type'] == 'images':
                    yield event('progress', f'[{i+1}/{total}] Photo post — using images directly...')
                    frames = frames_from_images(media['paths'])
                else:
                    yield event('progress', f'[{i+1}/{total}] Extracting frames...')
                    frames = extract_frames(media['path'], temp_dir)
                if not frames:
                    fic_id = save_fic({
                        'tiktok_url': url,
                        'needs_review': True,
                        'review_reason': 'Could not extract frames from video',
                        'confidence': 'low',
                    })
                    yield event('error', f'[{i+1}/{total}] No frames extracted — added to review',
                                {'needs_review': True, 'fic_id': fic_id})
                    continue

                transcript = media.get('transcript')

                # Pull comments if requested for this video
                comments = []
                if pull_comments:
                    yield event('progress', f'[{i+1}/{total}] Fetching comments...')
                    comments = download_comments(url)
                    yield event('progress', f'[{i+1}/{total}] Got {len(comments)} comments')

                if pull_comments and comments:
                    yield event('progress', f'[{i+1}/{total}] Analyzing comments with Claude...')
                    results = analyze_comments(comments, url, api_key, frame_paths=frames)
                    # Also analyze frames separately and merge
                    yield event('progress', f'[{i+1}/{total}] Analyzing frames with Claude...')
                    frame_results = analyze_frames(frames, url, api_key, transcript=transcript)
                    results = results + frame_results
                else:
                    yield event('progress', f'[{i+1}/{total}] Analyzing with Claude{"+ transcript" if transcript else ""}...')
                    results = analyze_frames(frames, url, api_key, transcript=transcript)
                saved, reviewed = 0, 0
                saved_fics = []  # list of (fic_id, title, author) for AO3 search
                for result in results:
                    fic_id = save_fic(result)
                    has_title = bool(result.get('fic_title', '').strip() if result.get('fic_title') else '')
                    if result.get('needs_review') or result.get('confidence') == 'low' or not has_title:
                        reviewed += 1
                        if not has_title and not result.get('needs_review'):
                            # Claude saved metadata but no identifiable title — flag for review
                            update_fic(fic_id, {'needs_review': 1, 'review_reason': 'No title identified'})
                    else:
                        saved += 1
                    if has_title and not result.get('ao3_url'):
                        # Needs AO3 search — mark as pending review until search confirms it
                        update_fic(fic_id, {'needs_review': 1, 'review_reason': 'Pending AO3 search'})
                        saved_fics.append({
                            'id': fic_id,
                            'fic_title': result.get('fic_title'),
                            'author': result.get('author'),
                        })

                # AO3 search + metadata scrape step
                ao3_found = 0
                if ao3_client and saved_fics:
                    yield event('progress', f'[{i+1}/{total}] Searching AO3 for {len(saved_fics)} fic(s)...')
                    for fic in saved_fics:
                        try:
                            ao3_url, has_podfic = ao3_search_fic(ao3_client, fic['fic_title'], fic.get('author'))
                            updates = {}
                            if ao3_url:
                                updates['ao3_url'] = ao3_url
                                updates['needs_review'] = 0     # AO3 confirmed — no manual review needed
                                updates['confidence'] = 'high'  # canonical AO3 data
                                ao3_found += 1
                                # Scrape full metadata from the work page
                                time.sleep(1)
                                work_meta = ao3_scrape_work(ao3_client, ao3_url)
                                updates.update(work_meta)
                            else:
                                # Couldn't find it on AO3 — send to review queue for manual lookup
                                updates['needs_review'] = 1
                                updates['review_reason'] = 'AO3 link not found — search manually and paste the URL'
                            if has_podfic:
                                updates['has_podfic'] = 1
                            update_fic(fic['id'], updates)
                            podfic_note = ' [podfic exists]' if has_podfic else ''
                            if ao3_url:
                                yield event('progress', f'[{i+1}/{total}] Found + scraped: {fic["fic_title"]}{podfic_note}')
                            else:
                                yield event('progress', f'[{i+1}/{total}] Not found — added to review: {fic["fic_title"]}{podfic_note}')
                        except Exception as fic_exc:
                            print(f"[AO3] error processing {fic['fic_title']!r}: {fic_exc}")
                            update_fic(fic['id'], {'needs_review': 1, 'review_reason': f'AO3 search error: {str(fic_exc)[:100]}'})
                            yield event('progress', f'[{i+1}/{total}] AO3 error for {fic["fic_title"]} — added to review')
                        time.sleep(SEARCH_DELAY)

                if saved == 0 and reviewed > 0:
                    yield event('review', f'[{i+1}/{total}] {reviewed} fic(s) added to review queue', {
                        'needs_review': True,
                    })
                else:
                    msg = f'[{i+1}/{total}] Done — {saved} fic(s) extracted'
                    if ao3_client:
                        msg += f', {ao3_found}/{len(saved_fics)} AO3 URLs found'
                    if reviewed:
                        msg += f', {reviewed} to review'
                    yield event('done', msg, {'count': saved})

            except Exception as exc:
                fic_id = save_fic({
                    'tiktok_url': url,
                    'needs_review': True,
                    'review_reason': str(exc)[:200],
                    'confidence': 'low',
                })
                yield event('error', f'[{i+1}/{total}] Error: {str(exc)[:120]}',
                            {'needs_review': True, 'fic_id': fic_id})
            finally:
                shutil.rmtree(temp_dir, ignore_errors=True)

        if ao3_client:
            ao3_cleanup(ao3_client)

        yield f'data: {json.dumps({"type": "complete", "message": "All done!"})}\n\n'
        _jobs.pop(job_id, None)

    return Response(
        generate(),
        mimetype='text/event-stream',
        headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'},
    )


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------

@app.route('/api/fics')
def api_fics():
    nr = request.args.get('needs_review')
    if nr is not None:
        fics = get_all_fics(needs_review=(nr == '1'))
    else:
        fics = get_all_fics()
    return jsonify(fics)


@app.route('/api/fics/<int:fic_id>', methods=['PUT'])
def api_update(fic_id):
    update_fic(fic_id, request.get_json() or {})
    return jsonify({'ok': True})


@app.route('/api/fics/<int:fic_id>', methods=['DELETE'])
def api_delete(fic_id):
    delete_fic(fic_id)
    return jsonify({'ok': True})


@app.route('/api/fics/<int:fic_id>/fetch', methods=['POST'])
def api_fetch_ao3(fic_id):
    """Scrape AO3 metadata for a review-queue fic and mark it resolved."""
    data = request.get_json() or {}
    ao3_url = data.get('ao3_url', '').strip()
    if not ao3_url:
        return jsonify({'ok': False, 'error': 'No AO3 URL provided'})
    if not ao3_url.startswith('https://archiveofourown.org/works/'):
        return jsonify({'ok': False, 'error': 'That doesn\'t look like an AO3 work URL. It should start with https://archiveofourown.org/works/'})
    try:
        import tempfile as _tmp
        # Skip create_session — a direct work page scrape doesn't need pre-established cookies,
        # and the extra search-page request triggers Cloudflare rate-limiting on consecutive fetches.
        session = {'cookie_file': _tmp.mktemp(suffix='.txt', prefix='ficsave_ao3_')}
        try:
            work_meta = ao3_scrape_work(session, ao3_url)
        finally:
            ao3_cleanup(session)
        if not work_meta:
            return jsonify({'ok': False, 'error': 'Could not read that AO3 page. Double-check the URL is a valid /works/ link and try again.'})
        updates = {**work_meta, 'ao3_url': ao3_url, 'needs_review': 0, 'confidence': 'high'}
        update_fic(fic_id, updates)
        return jsonify({'ok': True})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)[:200]})


@app.route('/api/fics/all', methods=['DELETE'])
def api_delete_all():
    delete_all_fics()
    return jsonify({'ok': True})


@app.route('/export/sheets', methods=['POST'])
def export_sheets():
    from scraper.sheets import post_to_script
    if not has_sheets_config():
        return jsonify({'ok': False, 'error': 'Google Sheets not configured. Go to Setup first.'})
    cfg = get_sheets_config()
    offset = int(request.args.get('offset', 0))
    limit  = int(request.args.get('limit', 9999))
    fics = [f for f in get_all_fics(needs_review=False) if f.get('ao3_url')]
    chunk = fics[offset:offset + limit]
    if not chunk:
        return jsonify({'ok': True, 'count': 0})
    # Only send headers with the first chunk (offset == 0)
    headers = EXPORT_HEADERS if offset == 0 else []
    rows = [_export_row(f) for f in chunk]
    try:
        count = post_to_script(cfg['script_url'], cfg['tab_name'], headers, rows, chunk_size=len(rows))
        return jsonify({'ok': True, 'count': count})
    except Exception as e:
        return jsonify({'ok': False, 'error': str(e)})


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------

EXPORT_HEADERS = [
    'Status & Link',                                    # 1  — ao3_url
    'Title',                                            # 2  — fic_title
    'Author',                                           # 3  — author
    'TBR/Reading/Done/DNF',                             # 4  — blank (user fills)
    'Finished (MM/DD/YYYY)',                            # 5  — blank
    'Re-read?',                                         # 6  — blank
    'Stars',                                            # 7  — blank
    'Love',                                             # 8  — blank
    'Spicy',                                            # 9  — blank
    'Is it part of the series? What is its name?',      # 10 — series_name
    'Part of the series',                               # 11 — series_position
    'Link to series',                                   # 12 — series_url
    'Rating',                                           # 13 — rating
    'Warnings',                                         # 14 — warnings
    'Categories',                                       # 15 — categories
    'Fandom',                                           # 16 — fandom
    'Main pairing',                                     # 17 — first relationship
    'Relationships',                                    # 18 — all relationships
    'Characters',                                       # 19 — characters
    'Additional tags',                                  # 20 — additional_tags
    'Language',                                         # 21 — language
    'Published',                                        # 22 — published_date
    'Completed / Last updated',                         # 23 — updated_date
    'Words',                                            # 24 — word_count
    'Chapters',                                         # 25 — chapter_count
    'Last read chapter',                                # 26 — blank
    'Progress Bar',                                     # 27 — blank
    'Summary',                                          # 28 — summary
    'Comment, notes, what do you think of the story?', # 29 — blank
    '1', '2', '3', '4', '5', '6', '7', '8', '9', '10',# 30-39 — blank
    'Stars num', 'Love num', 'Spicy num',               # 40-42 — blank
    'Progress',                                         # 43 — blank
]


def _export_row(fic):
    rels = fic.get('relationship', '') or ''
    main_pairing = rels.split(', ')[0] if rels else ''
    return [
        fic.get('ao3_url', '') or '',           # 1  Status & Link
        fic.get('fic_title', '') or '',          # 2  Title
        fic.get('author', '') or '',             # 3  Author
        '',                                      # 4  TBR/Reading/Done/DNF
        '',                                      # 5  Finished date
        '',                                      # 6  Re-read?
        '',                                      # 7  Stars
        '',                                      # 8  Love
        '',                                      # 9  Spicy
        fic.get('series_name', '') or '',        # 10 Series name
        fic.get('series_position', '') or '',    # 11 Series part number
        fic.get('series_url', '') or '',         # 12 Series link
        fic.get('rating', '') or '',             # 13 Rating
        fic.get('warnings', '') or '',           # 14 Warnings
        fic.get('categories', '') or '',         # 15 Categories
        fic.get('fandom', '') or '',             # 16 Fandom
        main_pairing,                            # 17 Main pairing
        rels,                                    # 18 Relationships
        fic.get('characters', '') or '',         # 19 Characters
        fic.get('additional_tags', '') or '',    # 20 Additional tags
        fic.get('language', '') or '',           # 21 Language
        fic.get('published_date', '') or '',     # 22 Published
        fic.get('updated_date', '') or '',       # 23 Completed / Last updated
        fic.get('word_count', '') or '',         # 24 Words
        fic.get('chapter_count', '') or '',      # 25 Chapters
        '',                                      # 26 Last read chapter
        '',                                      # 27 Progress Bar
        fic.get('summary', '') or '',            # 28 Summary
        '',                                      # 29 Comments/notes
        '', '', '', '', '', '', '', '', '', '',   # 30-39 (1-10)
        '', '', '',                              # 40-42 Stars num, Love num, Spicy num
        '',                                      # 43 Progress
    ]


@app.route('/export/csv')
def export_csv():
    import csv
    fics = get_all_fics()
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(EXPORT_HEADERS)
    for fic in fics:
        writer.writerow(_export_row(fic))
    # UTF-8 BOM so Excel opens curly quotes / special chars correctly
    content = ('\ufeff' + out.getvalue()).encode('utf-8')
    return Response(
        content,
        mimetype='text/csv; charset=utf-8',
        headers={'Content-Disposition': 'attachment; filename=ficsave_export.csv'},
    )


@app.route('/export/excel')
def export_excel():
    import pandas as pd
    fics = get_all_fics()
    rows = [_export_row(f) for f in fics]
    df = pd.DataFrame(rows, columns=EXPORT_HEADERS) if rows else pd.DataFrame(columns=EXPORT_HEADERS)
    out = io.BytesIO()
    df.to_excel(out, index=False, engine='openpyxl')
    out.seek(0)
    return send_file(
        out,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True,
        download_name='ficsave_export.xlsx',
    )


# ---------------------------------------------------------------------------
# TikTok bookmarklet import
# ---------------------------------------------------------------------------

def _cors(resp):
    resp.headers['Access-Control-Allow-Origin'] = '*'
    resp.headers['Access-Control-Allow-Methods'] = 'POST, OPTIONS'
    resp.headers['Access-Control-Allow-Headers'] = 'Content-Type'
    return resp


@app.route('/api/import/urls', methods=['POST', 'OPTIONS'])
def api_import_urls():
    if request.method == 'OPTIONS':
        return _cors(Response('', 204))
    data = request.get_json(silent=True) or {}
    new_urls = [u.strip() for u in (data.get('urls') or []) if u.strip()]
    source = data.get('source', 'unknown')
    existing = {p['url'] for p in _pending_imports}
    added = 0
    for url in new_urls:
        if url not in existing:
            _pending_imports.append({'url': url, 'source': source})
            existing.add(url)
            added += 1
    return _cors(jsonify({'ok': True, 'count': added, 'total': len(_pending_imports)}))


@app.route('/api/import/pending')
def api_import_pending():
    return jsonify({'imports': _pending_imports, 'count': len(_pending_imports)})


@app.route('/api/import/clear', methods=['POST'])
def api_import_clear():
    _pending_imports.clear()
    return jsonify({'ok': True})


# ---------------------------------------------------------------------------
# Faves integration
# ---------------------------------------------------------------------------

@app.route('/setup/faves', methods=['POST'])
def setup_faves():
    jwt          = request.form.get('faves_jwt', '').strip()
    install_uuid = request.form.get('faves_install_uuid', '').strip()
    if jwt and install_uuid:
        save_faves_credentials(jwt, install_uuid)
    return redirect(url_for('setup'))


@app.route('/faves/folders', methods=['GET'])
def faves_folders():
    if not has_faves_credentials():
        return jsonify({'error': 'Faves not configured — go to Setup first.'}), 400
    from scraper.faves import get_folders
    creds = get_faves_credentials()
    try:
        folders = get_folders(creds['jwt'], creds['install_uuid'])
        return jsonify({'folders': folders})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@app.route('/faves/urls', methods=['POST'])
def faves_urls():
    if not has_faves_credentials():
        return jsonify({'error': 'Faves not configured — go to Setup first.'}), 400
    data = request.get_json() or {}
    uuids = data.get('folder_uuids') or []
    if not uuids:
        return jsonify({'error': 'No folders selected.'}), 400
    from scraper.faves import get_urls_for_folders
    creds = get_faves_credentials()
    try:
        urls = get_urls_for_folders(creds['jwt'], creds['install_uuid'], uuids)
        return jsonify({'urls': urls, 'count': len(urls)})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


if __name__ == '__main__':
    app.run(debug=True, port=5000, threaded=True)
