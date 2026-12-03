"""Read-only remote Suunto reader, with local result and elevation caches.

Never prints credentials, stores coordinate streams, or contacts Strava.
"""
import base64
import datetime as dt
import gzip
import io
import json
import math
import os
from pathlib import Path
import sys
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
# Clé API Intervals.icu : fichier local ignoré par git (voir README).
# La variable d'environnement INTERVALS_API_KEY_FILE permet de la ranger ailleurs.
KEY = Path(os.environ.get('INTERVALS_API_KEY_FILE', HERE / '.local/intervals/api-key.txt'))
CACHE = HERE / 'original-elevation-cache.json'
LATEST = HERE / 'latest-intervals.json'
# Début du suivi et fuseau horaire des dates du journal.
START_DATE = dt.date(2026, 10, 20)
TIMEZONE = 'Australia/Sydney'
sys.path.insert(0, str(Path(__file__).parent / 'vendor'))

def save_json(path, data):
    """Atomic local result/cache write; no credentials or coordinate streams."""
    temporary = path.with_suffix(path.suffix + '.tmp')
    with open(temporary, 'w', encoding='utf-8') as stream:
        os.chmod(temporary, 0o600)
        json.dump(data, stream, ensure_ascii=False, allow_nan=False, default=str)
        stream.write('\n')
    os.replace(temporary, path)

def read_cache():
    try:
        data = json.loads(CACHE.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}

def extract_original_elevation(summary):
    """Use session totals, never sums of laps or recomputed altitude streams."""
    sessions = summary['sessions']
    if len(sessions) != 1:
        raise ValueError('ambiguous_session_count')
    session = sessions[0]
    fields = {
        'ascent_m': ('total_ascent',), 'descent_m': ('total_descent',),
        'max_altitude_m': ('enhanced_max_altitude', 'max_altitude'),
        'min_altitude_m': ('enhanced_min_altitude', 'min_altitude')}
    metrics, provenance = {}, {}
    for key, alternatives in fields.items():
        for field in alternatives:
            value = session.get(field, {}).get('value')
            if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
                if key in ('ascent_m', 'descent_m') and value < 0:
                    continue
                # Remove binary floating point noise, retaining the FIT precision.
                metrics[key] = round(value, 6)
                provenance[key] = 'FIT original Suunto via Intervals.icu ; session.' + field
                break
    return {'metrics': metrics, 'provenance': provenance}

def get_original_elevation(activity_id, authorization, cache, deadline):
    if activity_id in cache and cache[activity_id].get('version') == 1:
        return cache[activity_id], 'cached'
    if time.monotonic() >= deadline:
        return {'metrics': {}, 'provenance': {}}, 'time_budget_exceeded'
    try:
        result = extract_original_elevation(original_fields(activity_id, authorization))
        result['version'] = 1
        if not result['metrics']:
            return result, 'elevation_not_in_original'
        cache[activity_id] = result
        save_json(CACHE, cache)
        return result, 'ok'
    except urllib.error.HTTPError as e:
        status = 'original_http_' + str(e.code)
    except (urllib.error.URLError, TimeoutError, OSError):
        status = 'original_network_error'
    except Exception as e:
        # Do not print exception bodies that could contain source data.
        status = 'original_decode_error_' + type(e).__name__
    return {'metrics': {}, 'provenance': {}}, status

def original_fields(activity_id, authorization):
    """Inspect only elevation summary fields; never expose GPS or credentials."""
    import fitdecode
    if not re.fullmatch(r'i[0-9]+', activity_id):
        raise ValueError('invalid_activity_id')
    req = urllib.request.Request(
        'https://intervals.icu/api/v1/activity/' + activity_id + '/file',
        headers={'Authorization': authorization, 'User-Agent': 'SportJournal/1.0'})
    with urllib.request.urlopen(req, timeout=10) as response:
        raw = response.read(20 * 1024 * 1024 + 1)
    if len(raw) > 20 * 1024 * 1024:
        raise ValueError('original_file_too_large')
    if raw.startswith(b'\x1f\x8b'):
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as zipped:
            raw = zipped.read(20 * 1024 * 1024 + 1)
        if len(raw) > 20 * 1024 * 1024:
            raise ValueError('original_file_too_large')
    summaries = []
    message_types = {}
    developer_fields = []
    session_field_names = []
    with fitdecode.FitReader(io.BytesIO(raw), check_crc=fitdecode.CrcCheck.RAISE,
                             error_handling=fitdecode.ErrorHandling.RAISE) as fit:
        for frame in fit:
            if frame.frame_type != fitdecode.FIT_FRAME_DATA:
                continue
            message_types[frame.name] = message_types.get(frame.name, 0) + 1
            if frame.name == 'field_description':
                developer_fields.append({f.name: f.value for f in frame.fields
                    if f.name in ('field_name', 'units', 'native_field_num', 'native_mesg_num')})
            if frame.name == 'session':
                session_field_names.append([f.name for f in frame.fields])
                summaries.append({f.name: {'value': f.value, 'units': f.units}
                    for f in frame.fields if any(t in f.name.lower()
                    for t in ('ascen', 'descen', 'altitude', 'time'))})
    return {'sessions': summaries, 'session_field_names': session_field_names,
            'developer_fields': developer_fields, 'message_types': message_types}

def detail_metrics(a, original=None):
    def num(k):
        v = a.get(k)
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None
    def mul(k, factor):
        v = num(k)
        return None if v is None else v * factor
    def pace(k):
        v = num(k)
        return 1000 / v if v is not None and v > 0 else None
    metrics = dict.fromkeys([
        'duration_seconds', 'ascent_duration_seconds', 'descent_duration_seconds',
        'min_heartrate_bpm', 'recovery_heartrate_bpm', 'recovery_assessment',
        'ascent_speed_m_per_min', 'descent_speed_m_per_min'])
    metrics.update({
        'distance_km': mul('distance', .001),
        'average_pace_seconds_per_km': pace('average_speed'),
        'max_pace_seconds_per_km': pace('max_speed'),
        'ascent_m': None, 'descent_m': None,
        'max_altitude_m': None, 'min_altitude_m': None,
        'average_speed_kmh': mul('average_speed', 3.6), 'max_speed_kmh': mul('max_speed', 3.6),
        'average_heartrate_bpm': num('average_heartrate'), 'max_heartrate_bpm': num('max_heartrate')})
    provenance = {k: 'Intervals.icu — source Suunto ; valeurs éventuellement recalculées' for k,v in metrics.items() if v is not None}
    if original:
        metrics.update(original['metrics'])
        provenance.update(original['provenance'])
    try:
        overrides = json.loads((Path(__file__).parent / 'suunto-overrides.json').read_text())
    except FileNotFoundError:
        overrides = {}
    override = overrides.get(a.get('id'), {})
    for k,v in override.get('metrics', {}).items():
        metrics[k] = v
        provenance[k] = override.get('source', 'Saisie manuelle Suunto')
    return metrics, provenance

def main():
    try:
        key = KEY.read_text().strip()
    except OSError:
        return {'status': 'missing_key'}
    if not key:
        return {'status': 'missing_key'}
    authorization = 'Basic ' + base64.b64encode(('API_KEY:' + key).encode()).decode()
    if len(sys.argv) == 3 and sys.argv[1] == '--inspect-original':
        try:
            fields = original_fields(sys.argv[2], authorization)
            return {'status': 'ok', 'original_session_fields': fields}
        except urllib.error.HTTPError as e:
            return {'status': 'http_error', 'http_status': e.code}
        except (urllib.error.URLError, TimeoutError, OSError):
            return {'status': 'network_error'}
    if sys.argv[1:] not in ([], ['--summary']):
        return {'status': 'invalid_arguments'}
    today = dt.datetime.now(ZoneInfo(TIMEZONE)).date()
    oldest = max(START_DATE, today - dt.timedelta(days=7))
    query = urllib.parse.urlencode({'oldest': oldest.isoformat(), 'newest': (today + dt.timedelta(days=1)).isoformat()})
    url = 'https://intervals.icu/api/v1/athlete/0/activities?' + query
    req = urllib.request.Request(url, headers={
        'Authorization': authorization,
        'Accept': 'application/json', 'User-Agent': 'SportJournal/1.0'})
    try:
        with urllib.request.urlopen(req, timeout=20) as response:
            activities = json.load(response)
    except urllib.error.HTTPError as e:
        return {'status': 'http_error', 'http_status': e.code}
    except (urllib.error.URLError, TimeoutError, OSError):
        return {'status': 'network_error'}
    except (ValueError, UnicodeError):
        return {'status': 'invalid_response'}
    if not isinstance(activities, list):
        return {'status': 'invalid_response'}
    records = []
    cache = read_cache()
    deadline = time.monotonic() + 25
    for a in activities:
        if not isinstance(a, dict) or a.get('source') != 'SUUNTO' or a.get('type') not in ('Run', 'TrailRun', 'VirtualRun'):
            continue
        if not a.get('id') or not a.get('start_date_local'):
            continue
        distance, moving, elapsed = a.get('distance'), a.get('moving_time'), a.get('elapsed_time')
        if isinstance(distance, bool) or not isinstance(distance, (float, int)) or distance <= 0:
            continue
        seconds = moving if isinstance(moving, (float, int)) and not isinstance(moving, bool) and moving > 0 else elapsed
        if isinstance(seconds, bool) or not isinstance(seconds, (float, int)) or seconds <= 0:
            continue
        original, original_status = get_original_elevation(a['id'], authorization, cache, deadline)
        details, provenance = detail_metrics(a, original)
        records.append({
            'id': a['id'], 'source': 'SUUNTO', 'name': a.get('name') or 'Course à pied',
            'type': a['type'], 'start_date_local': a['start_date_local'],
            'distance_km': distance / 1000, 'duration_minutes': seconds / 60,
            'duration_basis': 'moving_time' if seconds == moving else 'elapsed_time',
            'moving_time_seconds': moving, 'elapsed_time_seconds': elapsed,
            'available_metrics': {k: v for k, v in a.items() if v is not None and isinstance(v, (int, float, str)) and any(term in k.lower() for term in ('time', 'duration', 'speed', 'pace', 'heart', 'elev', 'altitude', 'ascen', 'descen', 'climb', 'recovery'))},
            'detail_metrics': details,
            'detail_provenance': provenance,
            'original_file_status': original_status,
        })
    return {'status': 'ok', 'oldest': oldest.isoformat(), 'newest': today.isoformat(), 'activities': sorted(records, key=lambda a: (a['start_date_local'], a['id']))}

if __name__ == '__main__':
    result = main()
    if sys.argv[1:] == ['--summary']:
        save_json(LATEST, result)
        print(json.dumps({'status': result['status'], 'data_file': str(LATEST),
              'count': len(result.get('activities', [])),
              'activity_ids': [a['id'] for a in result.get('activities', [])],
              'original_file_status': {a['id']: a['original_file_status']
                  for a in result.get('activities', [])}}, ensure_ascii=False))
    else:
        print(json.dumps(result, ensure_ascii=False, default=str))
    sys.exit(0 if result['status'] == 'ok' else 1)
