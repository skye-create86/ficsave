import json
import urllib.request


def _post_chunk(script_url: str, payload_dict: dict, timeout: int = 120) -> dict:
    payload = json.dumps(payload_dict).encode('utf-8')
    req = urllib.request.Request(
        script_url,
        data=payload,
        headers={'Content-Type': 'application/json'},
        method='POST',
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode('utf-8'))


def post_to_script(script_url: str, tab_name: str, headers: list, rows: list, chunk_size: int = 25) -> int:
    """POST rows to a Google Apps Script web app in chunks. Returns number of rows sent."""
    if not rows:
        return 0

    total_sent = 0
    for i in range(0, len(rows), chunk_size):
        chunk = rows[i:i + chunk_size]
        # Only send headers with the first chunk so the sheet doesn't get duplicate header rows
        result = _post_chunk(script_url, {
            'tab':     tab_name,
            'headers': headers if i == 0 else [],
            'rows':    chunk,
        })
        if not result.get('ok'):
            raise RuntimeError(result.get('error', 'Unknown error from Apps Script'))
        total_sent += len(chunk)

    return total_sent


def test_connection(script_url: str, tab_name: str) -> dict:
    """Verify the Apps Script URL is reachable."""
    try:
        result = _post_chunk(script_url, {'tab': tab_name, 'headers': [], 'rows': []}, timeout=30)
        if result.get('ok'):
            return {'ok': True, 'message': f'Connected! Ready to push to tab "{tab_name}".'}
        else:
            return {'ok': False, 'error': result.get('error', 'Script returned an error')}
    except Exception as e:
        return {'ok': False, 'error': str(e)}
