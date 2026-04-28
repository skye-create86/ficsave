import json
import os

CONFIG_PATH = os.path.join(os.path.dirname(__file__), 'config.json')


def _load() -> dict:
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH) as f:
            return json.load(f)
    return {}


def _save(data: dict):
    with open(CONFIG_PATH, 'w') as f:
        json.dump(data, f, indent=2)


# ---------------------------------------------------------------------------
# Anthropic API key
# ---------------------------------------------------------------------------

def get_api_key() -> str:
    return _load().get('anthropic_api_key', '') or os.environ.get('ANTHROPIC_API_KEY', '')


def save_api_key(key: str):
    data = _load()
    data['anthropic_api_key'] = key
    _save(data)


def has_api_key() -> bool:
    return bool(get_api_key())


# ---------------------------------------------------------------------------
# AO3 credentials
# ---------------------------------------------------------------------------

def get_ao3_credentials() -> dict:
    data = _load()
    return {
        'username': data.get('ao3_username', ''),
        'password': data.get('ao3_password', ''),
    }


def save_ao3_credentials(username: str, password: str):
    data = _load()
    data['ao3_username'] = username
    data['ao3_password'] = password
    _save(data)


def has_ao3_credentials() -> bool:
    creds = get_ao3_credentials()
    return bool(creds['username'] and creds['password'])


# ---------------------------------------------------------------------------
# Google Sheets
# ---------------------------------------------------------------------------

def get_sheets_config() -> dict:
    data = _load()
    return {
        'script_url': ''.join(data.get('sheets_script_url', '').split()),  # strip any whitespace
        'tab_name': data.get('sheets_tab_name', 'Sheet1'),
    }


def save_sheets_config(script_url: str, tab_name: str):
    data = _load()
    data['sheets_script_url'] = script_url
    data['sheets_tab_name'] = tab_name
    _save(data)


def has_sheets_config() -> bool:
    return bool(get_sheets_config()['script_url'])


# ---------------------------------------------------------------------------
# Faves credentials
# ---------------------------------------------------------------------------

def get_faves_credentials() -> dict:
    data = _load()
    return {
        'jwt':          data.get('faves_jwt', ''),
        'install_uuid': data.get('faves_install_uuid', ''),
    }


def save_faves_credentials(jwt: str, install_uuid: str):
    data = _load()
    data['faves_jwt']          = jwt
    data['faves_install_uuid'] = install_uuid
    _save(data)


def has_faves_credentials() -> bool:
    creds = get_faves_credentials()
    return bool(creds['jwt'] and creds['install_uuid'])
