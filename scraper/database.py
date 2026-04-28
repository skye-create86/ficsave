import sqlite3
import os
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'ficsave.db')


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.execute('''CREATE TABLE IF NOT EXISTS fics (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        tiktok_url      TEXT NOT NULL,
        ao3_url         TEXT,
        fic_title       TEXT,
        author          TEXT,
        fandom          TEXT,
        relationship    TEXT,
        additional_tags TEXT,
        rating          TEXT,
        word_count      TEXT,
        fic_status      TEXT,
        summary         TEXT,
        platform        TEXT,
        confidence      TEXT,
        needs_review    INTEGER DEFAULT 0,
        review_reason   TEXT,
        date_processed  TEXT,
        has_podfic      INTEGER DEFAULT 0,
        warnings        TEXT,
        categories      TEXT,
        characters      TEXT,
        language        TEXT,
        series_name     TEXT,
        series_position TEXT,
        series_url      TEXT,
        published_date  TEXT,
        updated_date    TEXT,
        chapter_count   TEXT
    )''')
    # Migrations for existing databases
    new_cols = [
        ('has_podfic', 'INTEGER DEFAULT 0'),
        ('warnings', 'TEXT'),
        ('categories', 'TEXT'),
        ('characters', 'TEXT'),
        ('language', 'TEXT'),
        ('series_name', 'TEXT'),
        ('series_position', 'TEXT'),
        ('series_url', 'TEXT'),
        ('published_date', 'TEXT'),
        ('updated_date', 'TEXT'),
        ('chapter_count', 'TEXT'),
    ]
    for col, col_type in new_cols:
        try:
            conn.execute(f'ALTER TABLE fics ADD COLUMN {col} {col_type}')
        except Exception:
            pass  # Column already exists
    conn.commit()
    conn.close()


def save_fic(data: dict) -> int:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.execute('''INSERT INTO fics
        (tiktok_url, ao3_url, fic_title, author, fandom, relationship,
         additional_tags, rating, word_count, fic_status, summary,
         platform, confidence, needs_review, review_reason, date_processed)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
        (
            data.get('tiktok_url'),
            data.get('ao3_url'),
            data.get('fic_title'),
            data.get('author'),
            data.get('fandom'),
            data.get('relationship'),
            data.get('additional_tags'),
            data.get('rating'),
            data.get('word_count'),
            data.get('fic_status'),
            data.get('summary'),
            data.get('platform', 'Unknown'),
            data.get('confidence', 'low'),
            1 if data.get('needs_review') else 0,
            data.get('review_reason'),
            datetime.now().strftime('%Y-%m-%d %H:%M'),
        )
    )
    fic_id = cur.lastrowid
    conn.commit()
    conn.close()
    return fic_id


def get_all_fics(needs_review=None) -> list:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    if needs_review is None:
        rows = conn.execute('SELECT * FROM fics ORDER BY id DESC').fetchall()
    else:
        rows = conn.execute(
            'SELECT * FROM fics WHERE needs_review = ? ORDER BY id DESC',
            (1 if needs_review else 0,)
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_fic(fic_id: int, data: dict):
    allowed = {
        'ao3_url', 'fic_title', 'author', 'fandom', 'relationship',
        'additional_tags', 'rating', 'word_count', 'fic_status',
        'summary', 'platform', 'confidence', 'needs_review', 'review_reason', 'has_podfic',
        'warnings', 'categories', 'characters', 'language',
        'series_name', 'series_position', 'series_url',
        'published_date', 'updated_date', 'chapter_count',
    }
    updates = {k: v for k, v in data.items() if k in allowed}
    if not updates:
        return
    set_clause = ', '.join(f'{k} = ?' for k in updates)
    conn = sqlite3.connect(DB_PATH)
    conn.execute(f'UPDATE fics SET {set_clause} WHERE id = ?', [*updates.values(), fic_id])
    conn.commit()
    conn.close()


def delete_fic(fic_id: int):
    conn = sqlite3.connect(DB_PATH)
    conn.execute('DELETE FROM fics WHERE id = ?', (fic_id,))
    conn.commit()
    conn.close()


def delete_all_fics():
    conn = sqlite3.connect(DB_PATH)
    conn.execute('DELETE FROM fics')
    conn.commit()
    conn.close()


def url_exists(tiktok_url: str) -> bool:
    conn = sqlite3.connect(DB_PATH)
    row = conn.execute('SELECT 1 FROM fics WHERE tiktok_url = ? LIMIT 1', (tiktok_url,)).fetchone()
    conn.close()
    return row is not None
