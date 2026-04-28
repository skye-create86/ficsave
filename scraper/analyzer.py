import anthropic
import base64
import json

BATCH_SIZE = 20  # Claude's image limit per request

SYSTEM_PROMPT = """You are analyzing a TikTok video or photo slideshow that recommends fanfiction.

You may receive video frames, an audio transcript, or both. Your job is to find EVERY fic mentioned across ALL frames and/or spoken in the transcript and return them as a list.

Most frames show screenshots of AO3 (Archive of Our Own). AO3 has a distinctive layout:
- Fic title appears prominently at the top
- Author appears directly below, preceded by "by"
- Fandoms and relationships appear in a tag block below

IMPORTANT: Return a separate object for EVERY distinct fic you can identify. If you see 5 different fics across the frames, return 5 objects. If one frame shows a list of fic titles (like a rec list), create one object per title you can read. If the transcript mentions fics not visible in the frames, include those too.

CRITICAL: Extract fandom and pairing ONLY from what is visible on that specific fic's own screenshot or slide, or clearly stated for that fic in the transcript. Do NOT carry over fandom/pairing information from the video caption, title card, or other fics in the video. If the pairing or fandom is not visible/stated for a specific fic, leave those fields null.

Return ONLY a valid JSON array. No explanation, no markdown, just the raw array:
[
  {
    "fic_title": null,
    "author": null,
    "fandom": null,
    "relationship": null,
    "platform": "AO3",
    "confidence": "low",
    "needs_review": false,
    "review_reason": null
  }
]

Field notes:
- fic_title: exact title as shown or spoken — this is the most important field
- author: username/pen name preceded by "by" on AO3 — second most important
- fandom: comma-separated if multiple fandoms shown
- relationship: "Character A/Character B" (romantic) or "Character A & Character B" (platonic)
- platform: "AO3", "Wattpad", "FFN", or "Unknown"
- confidence: "high" = clear title+author readable/spoken; "medium" = title only; "low" = very little info
- needs_review: true only if you genuinely cannot identify the title
- review_reason: brief note if needs_review is true

If a frame shows a text list of fic titles without full AO3 pages, still create one entry per title with whatever info is readable. Partial data is always better than skipping a fic."""


def analyze_frames(frame_paths: list, tiktok_url: str, api_key: str,
                   transcript: str = None) -> list:
    """Send frames (and optional transcript) to Claude. Returns a list of fic dicts."""
    client = anthropic.Anthropic(api_key=api_key)

    all_fics = []

    # Process in batches (Claude handles max 20 images per request)
    batches = [frame_paths[i:i + BATCH_SIZE] for i in range(0, len(frame_paths), BATCH_SIZE)]

    for batch in batches:
        fics = _analyze_batch(client, batch, transcript)
        all_fics.extend(fics)

    # Tag every result with the source URL
    for fic in all_fics:
        fic['tiktok_url'] = tiktok_url

    # If nothing was found at all, return a single needs-review placeholder
    if not all_fics:
        return [{
            'tiktok_url': tiktok_url,
            'needs_review': True,
            'review_reason': 'No fics identified in video',
            'confidence': 'low',
            'platform': 'Unknown',
        }]

    return all_fics


def analyze_comments(comments: list, tiktok_url: str, api_key: str,
                     frame_paths: list = None) -> list:
    """Extract fic recs from a video's comments (+ optional frames for context)."""
    client = anthropic.Anthropic(api_key=api_key)
    content = []

    # Include a few frames for context if available
    if frame_paths:
        for path in frame_paths[:5]:
            with open(path, 'rb') as f:
                data = base64.standard_b64encode(f.read()).decode('utf-8')
            content.append({
                "type": "image",
                "source": {"type": "base64", "media_type": "image/jpeg", "data": data}
            })

    comments_text = '\n'.join(f'- {c}' for c in comments)
    content.append({
        "type": "text",
        "text": (
            "These are comments from a TikTok video where the creator asked viewers to share "
            "their favorite fanfic recommendations.\n\n"
            f"Comments:\n{comments_text}\n\n"
            "Extract every distinct fanfic title mentioned in these comments. "
            "Many comments will be just a title, some may include an author name. "
            "Return a JSON array with one object per fic — ignore comments that are not fic recommendations."
        )
    })

    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4096,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": content}]
    )
    fics = _parse_array(response.content[0].text.strip())
    for fic in fics:
        fic['tiktok_url'] = tiktok_url
    return fics


def _analyze_batch(client: anthropic.Anthropic, frame_paths: list,
                   transcript: str = None) -> list:
    """Send one batch of frames (+ optional transcript) to Claude."""
    content = []
    for path in frame_paths:
        with open(path, 'rb') as f:
            data = base64.standard_b64encode(f.read()).decode('utf-8')
        content.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": "image/jpeg",
                "data": data,
            }
        })

    if transcript:
        content.append({
            "type": "text",
            "text": f"Audio transcript from this video:\n\n{transcript}\n\nExtract every fanfic visible in the frames above AND mentioned in the transcript. Return a JSON array with one object per fic."
        })
    else:
        content.append({
            "type": "text",
            "text": "Extract every fanfic visible in these frames. Return a JSON array with one object per fic."
        })

    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=4096,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": content}]
    )

    return _parse_array(response.content[0].text.strip())


def _parse_array(raw: str) -> list:
    """Extract a JSON array from Claude's response, trying multiple strategies."""
    # 1. Direct parse
    try:
        result = json.loads(raw)
        if isinstance(result, list):
            return result
        if isinstance(result, dict):
            return [result]  # Claude returned a single object instead of array
    except json.JSONDecodeError:
        pass

    # 2. Strip markdown fences
    if '```' in raw:
        inner = raw.split('```')[1]
        if inner.startswith('json'):
            inner = inner[4:]
        try:
            result = json.loads(inner.strip())
            if isinstance(result, list):
                return result
            if isinstance(result, dict):
                return [result]
        except json.JSONDecodeError:
            pass

    # 3. Find the outermost [ ... ] block
    start = raw.find('[')
    end = raw.rfind(']')
    if start != -1 and end != -1 and end > start:
        try:
            result = json.loads(raw[start:end + 1])
            if isinstance(result, list):
                return result
        except json.JSONDecodeError:
            pass

    # 4. Find any { ... } blocks and collect them
    fics = []
    pos = 0
    while True:
        start = raw.find('{', pos)
        if start == -1:
            break
        # Find matching closing brace
        depth = 0
        for i in range(start, len(raw)):
            if raw[i] == '{':
                depth += 1
            elif raw[i] == '}':
                depth -= 1
                if depth == 0:
                    try:
                        fics.append(json.loads(raw[start:i + 1]))
                    except json.JSONDecodeError:
                        pass
                    pos = i + 1
                    break
        else:
            break

    if fics:
        return fics

    # Give up
    return [{
        'needs_review': True,
        'review_reason': f'Could not parse Claude response: {raw[:200]}',
        'confidence': 'low',
    }]
