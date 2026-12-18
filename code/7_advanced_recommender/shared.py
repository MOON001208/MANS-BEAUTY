"""Explicit configuration, atomic checkpoints and complete database reads."""
from __future__ import annotations
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / '.pipeline-cache'

DEFAULT_DB_RETRY_ATTEMPTS = 3
DEFAULT_DB_RETRY_BASE_DELAY = 1.0
DEFAULT_DB_RETRY_MAX_DELAY = 4.0

RETRYABLE_PG_CODES = frozenset({
    '57014',  # query_canceled / statement_timeout
    '57P01',  # admin_shutdown
    '57P02',  # crash_shutdown
    '57P03',  # cannot_connect_now
    '53300',  # too_many_connections
    '53400',  # configuration_limit_exceeded
    '40001',  # serialization_failure
    '40P01',  # deadlock_detected
    '08000', '08001', '08003', '08004', '08006',
    'PGRST000', 'PGRST001', 'PGRST002', 'PGRST003',
})
RETRYABLE_HTTP_STATUSES = frozenset({408, 429, 500, 502, 503, 504, 520, 521, 522, 523, 524})
PERMANENT_PG_CODES = frozenset({
    '42501',  # insufficient_privilege
    '42703',  # undefined_column
    '42P01',  # undefined_table
    '42601',  # syntax_error
    '22P02', '22P05', '23502', '23503', '23505',
    'PGRST204', 'PGRST205', 'PGRST301', 'PGRST302', 'PGRST303',
})
_TRANSIENT_MESSAGE_RE = re.compile(
    r'statement timeout|canceling statement|timed out|temporarily unavailable|'
    r'bad gateway|service unavailable|gateway timeout|too many connections|'
    r'connection reset|server closed the connection',
    re.I,
)
_HTTPCORE_TRANSIENT_NAMES = frozenset({
    'ConnectTimeout', 'ReadTimeout', 'WriteTimeout', 'PoolTimeout',
    'ConnectError', 'ReadError', 'WriteError', 'RemoteProtocolError',
})

_BYTES_REPR_RE = re.compile(r"""^b(['"])(.*)\1$""", re.S)
_HTML_TITLE_RE = re.compile(r'<title[^>]*>(.*?)</title>', re.I | re.S)
_HTML_TAG_RE = re.compile(r'<[^>]+>')
_URL_CRED_RE = re.compile(r'([a-z][a-z0-9+.-]*://)[^/\s:@]+:[^/\s@]+@', re.I)
_SUPABASE_HOST_RE = re.compile(r'\b(?:[A-Za-z0-9-]+\.)*supabase\.(?:co|in|net)\b', re.I)
_QUERY_SECRET_RE = re.compile(
    r'([?&](?:apikey|api_key|key|token|access_token|refresh_token|secret|password|passwd|sig|signature|auth)=)[^&\s\'"<>)\]]+',
    re.I,
)
_AUTH_SCHEME_RE = re.compile(r'\b(Bearer|Basic|Token)\s+[A-Za-z0-9._~+/=-]+', re.I)
_KV_SECRET_RE = re.compile(
    r'\b(apikey|api[\s_-]?key|authorization|access[_-]?token|refresh[_-]?token|token|secret|password|passwd|pwd)\s*([:=])\s*(?:"[^"]*"|\'[^\']*\'|[^\s,;)\]}]+)',
    re.I,
)
_SB_KEY_RE = re.compile(r'\bsb_(?:secret|publishable)_[A-Za-z0-9_-]+\b')
_JWT_RE = re.compile(r'\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b')
_EMAIL_RE = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}')
_PHONE_KR_RE = re.compile(r'\b01[016789]-?\d{3,4}-?\d{4}\b')
_SENSITIVE_ENV_VARS = ('SUPABASE_SECRET_KEY', 'SUPABASE_SERVICE_ROLE_KEY', 'SUPABASE_KEY', 'SUPABASE_URL')

def product_type(name, category=''):
    from pipeline.classification import infer_static_product_type
    return infer_static_product_type(name, category)

def utc_now():
    return datetime.now(timezone.utc).isoformat()

def database():
    from dotenv import load_dotenv
    from supabase import create_client
    for path in [ROOT / '.env', ROOT / 'scraper/.env', ROOT / 'pipeline/.env']:
        load_dotenv(path, override=False)
    url = os.getenv('SUPABASE_URL')
    key = os.getenv('SUPABASE_SECRET_KEY') or os.getenv('SUPABASE_SERVICE_ROLE_KEY') or os.getenv('SUPABASE_KEY')
    if not url or not key:
        raise RuntimeError('SUPABASE_URL 및 서버 전용 SUPABASE_SECRET_KEY가 필요합니다.')
    return create_client(url, key)


def _as_http_status(value):
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int) and 100 <= value <= 599:
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.isdigit() and 100 <= int(stripped) <= 599:
            return int(stripped)
    return None


def _raw_error_dict(error):
    raw = getattr(error, '_raw_error', None)
    if isinstance(raw, dict):
        return raw
    to_json = getattr(error, 'json', None)
    if callable(to_json):
        try:
            data = to_json()
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def sanitize_error_text(value, max_len=240):
    """Strip credentials, tokens, Supabase hosts, PII, and HTML noise from error text."""
    if value is None:
        return ''
    text = str(value).strip()
    if not text:
        return ''
    bytes_match = _BYTES_REPR_RE.match(text)
    if bytes_match:
        text = bytes_match.group(2).replace('\\r', ' ').replace('\\n', ' ').replace('\\t', ' ').strip()
    if text.startswith('{') and text.endswith('}'):
        try:
            parsed = json.loads(text)
        except ValueError:
            parsed = None
        if isinstance(parsed, dict):
            msg = parsed.get('message') or parsed.get('msg') or parsed.get('error_description') or parsed.get('error')
            if isinstance(msg, str) and msg.strip():
                text = msg.strip()
    lowered = text.lower()
    if '<' in text and '>' in text and any(tag in lowered for tag in ('<html', '<!doctype', '<title', '<body')):
        title = _HTML_TITLE_RE.search(text)
        text = title.group(1) if title and title.group(1).strip() else _HTML_TAG_RE.sub(' ', text)
    for env_key in _SENSITIVE_ENV_VARS:
        secret = os.environ.get(env_key)
        if secret and len(secret) >= 8 and secret in text:
            text = text.replace(secret, '[REDACTED]')
    text = _URL_CRED_RE.sub(r'\1[REDACTED]@', text)
    text = _QUERY_SECRET_RE.sub(r'\1[REDACTED]', text)
    text = _SUPABASE_HOST_RE.sub('[REDACTED_HOST]', text)
    text = _SB_KEY_RE.sub('[REDACTED]', text)
    text = _JWT_RE.sub('[REDACTED]', text)
    text = _AUTH_SCHEME_RE.sub(r'\1 [REDACTED]', text)
    text = _KV_SECRET_RE.sub(r'\1\2[REDACTED]', text)
    text = _EMAIL_RE.sub('[REDACTED_EMAIL]', text)
    text = _PHONE_KR_RE.sub('[REDACTED_PHONE]', text)
    text = re.sub(r'\s+', ' ', text).strip()
    if len(text) > max_len:
        return text[:max_len - 3].rstrip() + '...'
    return text


def _extract_status_and_code(error):
    raw = _raw_error_dict(error)
    status_code = (
        _as_http_status(getattr(error, 'status_code', None))
        or _as_http_status(getattr(getattr(error, 'response', None), 'status_code', None))
        or _as_http_status(raw.get('status_code'))
        or _as_http_status(raw.get('statusCode'))
    )
    raw_code = getattr(error, 'code', None)
    if raw_code is None:
        raw_code = raw.get('code')
    code = None
    if raw_code is not None and not isinstance(raw_code, bool):
        if status_code is None:
            status_code = _as_http_status(raw_code)
        cleaned = sanitize_error_text(raw_code, max_len=64)
        if cleaned:
            code = cleaned
    return status_code, code


def _extract_error_detail(error, max_len=240):
    raw = _raw_error_dict(error)
    has_structured = any(
        hasattr(error, attr) for attr in ('message', 'details', 'hint')
    ) or bool(raw)
    if has_structured:
        parts = []
        for candidate in (
            getattr(error, 'message', None) or raw.get('message'),
            getattr(error, 'details', None) or raw.get('details'),
            getattr(error, 'hint', None) or raw.get('hint'),
        ):
            cleaned = sanitize_error_text(candidate, max_len=max_len)
            if not cleaned or cleaned == 'Refer to full message for details':
                continue
            if any(cleaned in existing for existing in parts):
                continue
            parts.append(cleaned)
        if parts:
            return sanitize_error_text(': '.join(parts), max_len=max_len)
    return sanitize_error_text(str(error), max_len=max_len)


def format_error(error, **context):
    """Build a JSON-safe, sanitized error record preserving existing report keys."""
    entry = {**context, 'error': type(error).__name__}
    status_code, code = _extract_status_and_code(error)
    if code:
        entry['code'] = code
    if status_code is not None:
        entry['status_code'] = status_code
    detail = _extract_error_detail(error)
    if detail:
        entry['detail'] = detail
    return entry


def format_error_line(entry):
    """Render a sanitized error record as one concise log line."""
    parts = []
    for key in ('stage', 'id', 'error', 'code', 'status_code', 'detail'):
        value = entry.get(key)
        if value is not None and value != '':
            parts.append(f'{key}={value}')
    return ' '.join(parts)


def is_transient_db_error(error):
    """Return True only for temporary timeout, 5xx/429/408, or network errors."""
    if isinstance(error, (TimeoutError, ConnectionError)):
        return True
    try:
        import httpx
    except ImportError:
        httpx = None
    if httpx is not None:
        if isinstance(error, (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError)):
            return True
        if isinstance(error, httpx.HTTPStatusError):
            status = _as_http_status(getattr(error.response, 'status_code', None))
            return status in RETRYABLE_HTTP_STATUSES
    if type(error).__module__.startswith('httpcore') and type(error).__name__ in _HTTPCORE_TRANSIENT_NAMES:
        return True

    status_code, code = _extract_status_and_code(error)
    if code in PERMANENT_PG_CODES:
        return False
    if code in RETRYABLE_PG_CODES:
        return True
    if status_code is not None:
        return status_code in RETRYABLE_HTTP_STATUSES
    if code is not None:
        return False

    is_api_like = type(error).__name__ == 'APIError' or any(
        hasattr(error, attr) for attr in ('message', 'details', 'hint', '_raw_error')
    )
    if is_api_like:
        raw_text = ' '.join(
            str(x) for x in (
                getattr(error, 'message', None),
                getattr(error, 'details', None),
                str(error),
            ) if x
        )
        return bool(_TRANSIENT_MESSAGE_RE.search(raw_text))
    return False


def run_with_retry(
    operation,
    *,
    attempts=DEFAULT_DB_RETRY_ATTEMPTS,
    base_delay=DEFAULT_DB_RETRY_BASE_DELAY,
    max_delay=DEFAULT_DB_RETRY_MAX_DELAY,
    sleep=None,
):
    """Execute a DB operation with bounded exponential backoff on transient failures."""
    if attempts < 1:
        raise ValueError('attempts must be at least 1')
    sleep_fn = time.sleep if sleep is None else sleep
    for attempt in range(1, attempts + 1):
        try:
            return operation()
        except Exception as error:
            if attempt >= attempts or not is_transient_db_error(error):
                raise
            delay = min(max_delay, base_delay * (2 ** (attempt - 1)))
            info = format_error_line(format_error(error))
            print(f'[db-retry {attempt}/{attempts - 1}] {info} (backoff {delay:.1f}s)', file=sys.stderr, flush=True)
            sleep_fn(delay)


def read_all(db, table, columns='*', filters=None, page_size=500, attempts=DEFAULT_DB_RETRY_ATTEMPTS):
    """Keyset pagination: works even if the API row cap is below 1000."""
    if page_size <= 0:
        raise ValueError('page_size must be positive')
    last_id = None
    while True:
        def fetch_page():
            query = db.table(table).select(columns).order('id').limit(page_size)
            for key, value in (filters or {}).items():
                query = query.eq(key, value)
            if last_id is not None:
                query = query.gt('id', last_id)
            return query.execute().data or []
        rows = run_with_retry(fetch_page, attempts=attempts)
        if not rows:
            return
        yield from rows
        if rows[-1]['id'] == last_id:
            raise RuntimeError('DB 페이지 커서가 진행하지 않습니다.')
        last_id = rows[-1]['id']

def write_json(path, value, attempts=5):
    """Atomic write that survives a concurrent reader.

    On Windows the replace fails with PermissionError while another process has
    the destination open, which is exactly what happens when someone tails a
    progress report. Losing a long crawl to that is not acceptable, so the
    replace is retried briefly before giving up.
    """
    import time
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    for attempt in range(attempts):
        try:
            temporary.replace(path)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.2 * (attempt + 1))

def read_json(path, default):
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default
