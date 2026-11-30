# onulpass

오늘패스 앱이 읽는 공용 데이터를 GitHub Actions로 모아 GitHub Pages에 정적 JSON으로 게시한다.

- 수집: `collect.py` (Python 표준 라이브러리만 사용). 테스트: `python -m unittest test_collect`
- 게시: `.github/workflows/publish.yml`이 30분마다(KST 05~01시) 실행, `main`에서만 배포
- 경로: `v1/subway-notice.json`, `v1/topis-acc.json`, `v1/topis-notice.json`, `v1/weather/{nx}_{ny}.json`
- 키는 Actions secret(`DATA_GO_KR_KEY`, `SEOUL_OPENDATA_KEY`)에만 둔다
