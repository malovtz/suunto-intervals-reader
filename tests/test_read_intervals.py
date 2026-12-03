"""Tests hors-ligne : aucun appel réseau, aucune donnée personnelle."""
import importlib.util
import json
import math
import os
import stat
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / 'read-intervals.py'
spec = importlib.util.spec_from_file_location('read_intervals', SCRIPT)
ri = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ri)


def session(**fields):
    return {name: {'value': value, 'units': 'm'} for name, value in fields.items()}


# --- extract_original_elevation -------------------------------------------

def test_elevation_reads_session_totals():
    summary = {'sessions': [session(total_ascent=44, total_descent=31,
                                    enhanced_max_altitude=20.0000001, min_altitude=7)]}
    result = ri.extract_original_elevation(summary)
    assert result['metrics'] == {'ascent_m': 44, 'descent_m': 31,
                                 'max_altitude_m': 20.0, 'min_altitude_m': 7}
    assert result['provenance']['max_altitude_m'].endswith('session.enhanced_max_altitude')
    assert result['provenance']['min_altitude_m'].endswith('session.min_altitude')


def test_elevation_prefers_enhanced_altitude():
    summary = {'sessions': [session(enhanced_max_altitude=21, max_altitude=99)]}
    assert ri.extract_original_elevation(summary)['metrics']['max_altitude_m'] == 21


def test_elevation_ignores_invalid_values():
    summary = {'sessions': [session(total_ascent=-5, total_descent=math.nan,
                                    max_altitude=True, min_altitude='7')]}
    assert ri.extract_original_elevation(summary)['metrics'] == {}


def test_elevation_refuses_several_sessions():
    with pytest.raises(ValueError, match='ambiguous_session_count'):
        ri.extract_original_elevation({'sessions': [session(), session()]})


# --- detail_metrics -------------------------------------------------------

def test_detail_metrics_converts_units():
    activity = {'id': 'i-test-absent', 'distance': 5010, 'average_speed': 3.5,
                'max_speed': 0, 'average_heartrate': 175, 'max_heartrate': True}
    metrics, provenance = ri.detail_metrics(activity)
    assert metrics['distance_km'] == pytest.approx(5.01)
    assert metrics['average_pace_seconds_per_km'] == pytest.approx(1000 / 3.5)
    assert metrics['average_speed_kmh'] == pytest.approx(12.6)
    assert metrics['max_pace_seconds_per_km'] is None   # vitesse nulle : pas d'allure
    assert metrics['max_heartrate_bpm'] is None         # booléen refusé
    assert 'distance_km' in provenance and 'max_pace_seconds_per_km' not in provenance


def test_detail_metrics_uses_original_file_values():
    original = {'metrics': {'ascent_m': 44}, 'provenance': {'ascent_m': 'FIT'}}
    metrics, provenance = ri.detail_metrics({'id': 'i-test-absent'}, original)
    assert metrics['ascent_m'] == 44 and provenance['ascent_m'] == 'FIT'


# --- cache et écriture ----------------------------------------------------

def test_cached_elevation_skips_network():
    cached = {'metrics': {'ascent_m': 1}, 'provenance': {}, 'version': 1}
    result, status = ri.get_original_elevation('i1', 'unused', {'i1': cached}, 0)
    assert status == 'cached' and result is cached


def test_time_budget_stops_downloads():
    _, status = ri.get_original_elevation('i1', 'unused', {}, time.monotonic() - 1)
    assert status == 'time_budget_exceeded'


def test_save_json_is_private_and_valid(tmp_path):
    target = tmp_path / 'out.json'
    ri.save_json(target, {'allure': '5:22'})
    assert json.loads(target.read_text(encoding='utf-8')) == {'allure': '5:22'}
    assert stat.S_IMODE(os.stat(target).st_mode) == 0o600
    assert not (tmp_path / 'out.json.tmp').exists()


# --- main -----------------------------------------------------------------

def test_main_without_key(monkeypatch, tmp_path):
    monkeypatch.setattr(ri, 'KEY', tmp_path / 'absente.txt')
    assert ri.main() == {'status': 'missing_key'}


def test_invalid_activity_id_is_refused():
    pytest.importorskip('fitdecode')
    with pytest.raises(ValueError, match='invalid_activity_id'):
        ri.original_fields('../../etc', 'unused')
