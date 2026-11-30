"""공용 데이터를 받아 site/v1/ 아래 정적 JSON으로 쓴다(ADR-0013).

키는 환경 변수로만 받고 출력하지 않는다. 출처가 실패하면 직전 게시본을 유지하고 실패 목록을 돌려준다.
"""

import datetime as dt
import json
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

KST = dt.timezone(dt.timedelta(hours=9))
SITE = pathlib.Path('site/v1')
PUBLISHED = 'https://jihoonhan394.github.io/onulpass/v1/'

# 서울을 덮는 기상청 격자(종로 60,127 기준으로 계산).
GRID_NX = range(56, 66)
GRID_NY = range(123, 131)
WEATHER_CATEGORIES = ('PTY', 'POP', 'PCP', 'SNO', 'TMP')
WEATHER_BASE_HOURS = (2, 5, 8, 11, 14, 17, 20, 23)


class SourceError(Exception):
    pass


def http_get(url, headers=None):
    """본문을 돌려준다. 오류 메시지에 URL(키 포함)을 넣지 않는다."""
    req = urllib.request.Request(url, headers=headers or {})
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode('utf-8')
        except urllib.error.HTTPError as e:
            err = f'HTTP {e.code}'
        except (urllib.error.URLError, TimeoutError, UnicodeDecodeError) as e:
            err = type(e).__name__
        if attempt == 0:
            time.sleep(3)
    raise SourceError(err)


def envelope(source, name, url, license_, fmt, body, now):
    return {
        'source': source,
        'sourceName': name,
        'sourceUrl': url,
        'license': license_,
        'generatedAt': now.isoformat(timespec='seconds'),
        'format': fmt,
        'body': body,
    }


def subway_notice(key, now):
    yesterday = (now - dt.timedelta(days=1)).strftime('%Y%m%d')
    q = urllib.parse.urlencode({
        'serviceKey': key, 'pageNo': 1, 'numOfRows': 100, 'dataType': 'JSON',
        'srchStartNoftOcrnYmd': yesterday, 'srchEndNoftOcrnYmd': now.strftime('%Y%m%d'),
    })
    body = http_get('https://apis.data.go.kr/B553766/ntce/getNtceList?' + q)
    if not re.search(r'"resultCode"\s*:\s*"00"', body):
        raise SourceError('resultCode')
    return envelope('subway-notice', '공공데이터포털 지하철알림정보',
                    'https://www.data.go.kr', '미확인', 'json', body, now)


def seoul_xml(key, service, count):
    body = http_get(f'http://openapi.seoul.go.kr:8088/{key}/xml/{service}/1/{count}/')
    if not re.search(r'<CODE>INFO-(000|200)</CODE>', body):
        raise SourceError('CODE')
    return body


def topis_acc(key, now):
    return envelope('topis-acc', '서울특별시 실시간 돌발 정보(TOPIS)',
                    'https://www.data.go.kr/data/15058877/openapi.do', '미확인', 'xml',
                    seoul_xml(key, 'AccInfo', 1000), now)


def topis_notice(key, now):
    return envelope('topis-notice', '서울 열린데이터광장 TOPIS 공지(OA-22861)',
                    'https://data.seoul.go.kr', '공공누리 제2유형(상업 이용 금지)', 'xml',
                    seoul_xml(key, 'NoticeList', 30), now)


def weather_base(now):
    """발표 10분 뒤부터 쓸 수 있는 가장 최근 단기예보 발표 시각."""
    t = now - dt.timedelta(minutes=10)
    hours = [h for h in WEATHER_BASE_HOURS if h <= t.hour]
    if not hours:
        t -= dt.timedelta(days=1)
        hours = [WEATHER_BASE_HOURS[-1]]
    return t.strftime('%Y%m%d'), f'{hours[-1]:02d}00'


def compact_weather(raw):
    """기상청 응답에서 필요한 항목만 시각별로 묶는다. 값은 고치지 않는다."""
    data = json.loads(raw)
    header = data['response']['header']
    if header['resultCode'] != '00':
        raise SourceError('resultCode')
    body = data['response']['body']
    items = body['items']['item']
    if body['totalCount'] > len(items):
        raise SourceError('truncated')
    hours = {}
    for it in items:
        if it['category'] in WEATHER_CATEGORIES:
            hours.setdefault(it['fcstDate'] + it['fcstTime'], {})[it['category']] = it['fcstValue']
    return [{'t': t, **v} for t, v in sorted(hours.items())]


def weather_cell(key, nx, ny, now):
    base_date, base_time = weather_base(now)
    q = urllib.parse.urlencode({
        'serviceKey': key, 'pageNo': 1, 'numOfRows': 1500, 'dataType': 'JSON',
        'base_date': base_date, 'base_time': base_time, 'nx': nx, 'ny': ny,
    })
    raw = http_get('https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getVilageFcst?' + q)
    try:
        hours = compact_weather(raw)
    except (ValueError, KeyError, TypeError) as e:
        raise SourceError(type(e).__name__) from None
    doc = envelope('weather', '기상청 단기예보', 'https://www.data.go.kr/data/15084084/openapi.do',
                   '미확인', 'weather-v1', None, now)
    del doc['body']
    doc.update({'nx': nx, 'ny': ny, 'baseDate': base_date, 'baseTime': base_time, 'hours': hours})
    return doc


def write(rel, doc):
    path = SITE / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')


def carry_over(rel):
    """직전 게시본을 그대로 둔다. 없으면 False."""
    try:
        doc = json.loads(http_get(PUBLISHED + rel))
    except (SourceError, ValueError):
        return False
    write(rel, doc)
    return True


def main():
    keys = {k: os.environ.get(k, '') for k in ('DATA_GO_KR_KEY', 'SEOUL_OPENDATA_KEY')}
    missing = [k for k, v in keys.items() if not v]
    if missing:
        print('키 없음:', ', '.join(missing))
        return 1
    now = dt.datetime.now(KST)
    jobs = [
        ('subway-notice.json', lambda: subway_notice(keys['DATA_GO_KR_KEY'], now)),
        ('topis-acc.json', lambda: topis_acc(keys['SEOUL_OPENDATA_KEY'], now)),
        ('topis-notice.json', lambda: topis_notice(keys['SEOUL_OPENDATA_KEY'], now)),
    ] + [
        (f'weather/{nx}_{ny}.json', lambda nx=nx, ny=ny: weather_cell(keys['DATA_GO_KR_KEY'], nx, ny, now))
        for nx in GRID_NX for ny in GRID_NY
    ]
    failed = []
    for rel, job in jobs:
        try:
            write(rel, job())
        except SourceError as e:
            kept = carry_over(rel)
            failed.append(rel)
            print(f'실패 {rel}: {e} ({"직전 게시본 유지" if kept else "직전 게시본 없음"})')
    print(f'완료 {len(jobs) - len(failed)}/{len(jobs)}')
    out = os.environ.get('GITHUB_OUTPUT')
    if out:
        with open(out, 'a', encoding='utf-8') as f:
            f.write(f'failed={" ".join(failed)}\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
