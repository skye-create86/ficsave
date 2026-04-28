import os
import re
import subprocess
import sys
from urllib.parse import urlparse, urlunparse

import httpx
import yt_dlp

VIDEO_EXTS = {'.mp4', '.webm', '.mkv', '.mov'}
IMAGE_EXTS = {'.jpg', '.jpeg', '.png', '.webp'}


def _clean_url(url: str) -> str:
    """Strip tracking query parameters."""
    parsed = urlparse(url)
    return urlunparse(parsed._replace(query='', fragment=''))


def _resolve_url(url: str) -> str:
    """Follow redirects to get the final URL (handles tiktok.com/t/... short links)."""
    try:
        with httpx.Client(follow_redirects=True, timeout=10,
                          headers={'User-Agent': 'Mozilla/5.0'}) as client:
            resp = client.head(url)
            return str(resp.url)
    except Exception:
        return url


def _is_photo_post(url: str) -> bool:
    return '/photo/' in url


def _download_photo(url: str, output_dir: str) -> dict:
    """Use gallery-dl to download TikTok slideshow images."""
    result = subprocess.run(
        [sys.executable, '-m', 'gallery_dl', '-D', output_dir, url],
        capture_output=True, text=True
    )
    # Walk recursively — gallery-dl may create subdirectories
    images = []
    for root, _, files in os.walk(output_dir):
        for f in sorted(files):
            if os.path.splitext(f)[1].lower() in IMAGE_EXTS:
                images.append(os.path.join(root, f))
    images.sort()
    if not images:
        raise FileNotFoundError(
            f"gallery-dl found no images (exit {result.returncode}).\n"
            f"stdout: {result.stdout[:300]}\nstderr: {result.stderr[:300]}"
        )
    return {'type': 'images', 'paths': images}


def _parse_vtt(vtt_path: str) -> str:
    """Extract plain text from a WebVTT subtitle file, deduplicating repeated lines."""
    with open(vtt_path, encoding='utf-8', errors='replace') as f:
        content = f.read()
    lines = []
    for line in content.splitlines():
        line = line.strip()
        if not line or line == 'WEBVTT':
            continue
        if re.match(r'[\d:.]+ --> ', line):   # timestamp
            continue
        if re.match(r'^\d+$', line):           # cue number
            continue
        line = re.sub(r'<[^>]+>', '', line)    # strip HTML tags
        if line:
            lines.append(line)
    # Remove consecutive duplicate lines (common in rolling auto-captions)
    deduped = []
    for line in lines:
        if not deduped or line != deduped[-1]:
            deduped.append(line)
    return ' '.join(deduped)


def download_comments(url: str, max_comments: int = 200) -> list:
    """Fetch comments from a TikTok video. Returns list of comment strings."""
    resolved = _resolve_url(url)
    clean = _clean_url(resolved)
    ydl_opts = {
        'quiet': False,
        'no_warnings': False,
        'skip_download': True,
        'getcomments': True,
        'extractor_args': {'tiktok': {'webpage_download': True}},
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(clean, download=False)
        comments = info.get('comments') or []
        texts = [c.get('text', '').strip() for c in comments if c.get('text', '').strip()]
        print(f"[downloader] {len(texts)} comments fetched")
        if not texts:
            print(f"[downloader] info keys: {list(info.keys())}")
        return texts[:max_comments]
    except Exception as e:
        print(f"[downloader] comments failed ({type(e).__name__}): {e}")
        return []


def download_media(url: str, output_dir: str) -> dict:
    """Download a TikTok video or photo post.

    Returns:
        {'type': 'video', 'path': str}
        {'type': 'images', 'paths': list[str]}
    """
    original_is_photo = _is_photo_post(url)
    resolved = _resolve_url(url)
    clean = _clean_url(resolved)

    if original_is_photo or _is_photo_post(clean):
        return _download_photo(clean, output_dir)

    ydl_opts = {
        'outtmpl': os.path.join(output_dir, 'media.%(ext)s'),
        'format': 'best[ext=mp4]/best',
        'quiet': True,
        'no_warnings': True,
        'writeautomaticsub': True,
        'subtitleslangs': ['en', 'en-US', 'en-GB'],
        'subtitlesformat': 'vtt',
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        ydl.download([clean])

    files = os.listdir(output_dir)
    videos = sorted(f for f in files if os.path.splitext(f)[1].lower() in VIDEO_EXTS)
    images = sorted(f for f in files if os.path.splitext(f)[1].lower() in IMAGE_EXTS)
    vtt_files = sorted(f for f in files if f.endswith('.vtt'))

    transcript = None
    if vtt_files:
        transcript = _parse_vtt(os.path.join(output_dir, vtt_files[0]))
        print(f"[downloader] transcript: {len(transcript)} chars")
    else:
        print(f"[downloader] no subtitles found")

    if videos:
        return {'type': 'video', 'path': os.path.join(output_dir, videos[0]), 'transcript': transcript}
    if images:
        return {'type': 'images', 'paths': [os.path.join(output_dir, f) for f in images], 'transcript': transcript}

    raise FileNotFoundError("No media files found after download.")
