import datetime as dt
import json
import unittest

import collect


def at(h, m, day=30):
    return dt.datetime(2026, 11, day, h, m, tzinfo=collect.KST)


def response(items, total=None, code='00'):
    return json.dumps({'response': {
        'header': {'resultCode': code},
        'body': {'items': {'item': items}, 'totalCount': len(items) if total is None else total},
    }})


class WeatherBaseTest(unittest.TestCase):
    def test_uses_latest_base_after_ten_minutes(self):
        self.assertEqual(collect.weather_base(at(5, 10)), ('20261130', '0500'))
        self.assertEqual(collect.weather_base(at(5, 9)), ('20261130', '0200'))

    def test_before_first_base_uses_previous_day(self):
        self.assertEqual(collect.weather_base(at(2, 5)), ('20261129', '2300'))


class CompactWeatherTest(unittest.TestCase):
    def test_groups_needed_categories_by_hour_without_changing_values(self):
        raw = response([
            {'category': 'TMP', 'fcstDate': '20261130', 'fcstTime': '0700', 'fcstValue': '5'},
            {'category': 'PCP', 'fcstDate': '20261130', 'fcstTime': '0600', 'fcstValue': '1.0mm'},
            {'category': 'UUU', 'fcstDate': '20261130', 'fcstTime': '0600', 'fcstValue': '1.2'},
            {'category': 'PTY', 'fcstDate': '20261130', 'fcstTime': '0600', 'fcstValue': '1'},
        ])
        self.assertEqual(collect.compact_weather(raw), [
            {'t': '202611300600', 'PCP': '1.0mm', 'PTY': '1'},
            {'t': '202611300700', 'TMP': '5'},
        ])

    def test_rejects_error_and_truncated_responses(self):
        with self.assertRaises(collect.SourceError):
            collect.compact_weather(response([], code='03'))
        with self.assertRaises(collect.SourceError):
            collect.compact_weather(response([], total=5))


if __name__ == '__main__':
    unittest.main()
