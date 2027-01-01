# bl-auto-check

Samudera BL의 ETD, ETA, ATA를 매일 자동 조회해 변동 이력과 일일 예측재고를 대시보드로 보여줍니다.

```
내 PC의 크롬으로 조회 → 이전 값과 비교 → 암호화 → docs/data.enc.json 업로드 → GitHub Pages
```

## 설치

Python 3.9 이상, Google Chrome, git(이 저장소에 push 가능한 로그인)이 필요합니다.

1. 저장소를 홈 폴더 바로 아래에 받습니다. 맥에서는 `문서`나 `데스크탑` 안에 두면 자동 실행이 권한 문제로 막힐 수 있습니다.
2. 설치 스크립트를 실행합니다. 마지막에 대시보드 비밀번호가 나옵니다.
   - 맥: `bash scripts/setup_mac.sh`
   - 윈도우: `powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1`
3. GitHub 저장소의 Settings → Pages에서 `main` 브랜치의 `/docs`를 선택합니다.

업데이트할 때는 `git pull` 후 설치 스크립트를 다시 실행합니다. 비밀번호는 그대로 유지됩니다.

## BL 추가

대시보드에서 **BL 추가**를 누릅니다. 처음 한 번은 이 저장소에만 쓰기 권한(Contents: Read and write)이 있는 GitHub fine-grained 토큰을 넣습니다.
PC가 10분마다 새 BL을 확인해 조회하고 결과를 올립니다.

`private/`에 선적일정 엑셀 1개나 `bls.csv`(`bl,vendor,item,po,site,etd,eta`)를 넣으면 그 BL도 함께 조회합니다. 이렇게 넣은 BL은 대시보드에서 삭제할 수 없습니다.

직접 실행: `.venv/bin/python -m bltrack` (윈도우는 `.venv\Scripts\python`), 한 건 시험은 `--bl BL번호`.
예시 화면은 대시보드 주소 뒤에 `?demo=1`을 붙입니다.

## 재고 예측

1. `.venv/bin/python -m bltrack.inventory`를 실행하면 `private/재고.xlsx` 양식이 생깁니다.
2. 현재고, 일평균 사용량, 안전재고를 적고 예시 행을 지웁니다. PC가 10분마다 확인해 바뀐 내용을 올립니다.
3. 대시보드의 **재고 예측**에서 봅니다.

`예측재고 = 전일 재고 + 입고 − 사용량`

- 입고일은 ATA, 조회한 ETA, 엑셀 ETA 순으로 쓰고 입고 소요일(기본 3일)을 더합니다. 주말과 휴일이면 다음 근무일로 미룹니다.
- BL별 수량은 선적 엑셀의 입고량을 쓰고, 비어 있으면 발주량을 씁니다. `입고예정` 시트에 적은 BL은 그 값이 우선합니다.
- 사용 가능일이 현재고 기준일 이전인 BL은 이미 현재고에 포함된 것으로 봅니다. 더 일찍 입고됐으면 `입고완료`에 Y를 적습니다.
- ETA가 지났는데 도착 기록이 없는 Samudera BL은 오늘 도착하는 것으로 계산하고 표시합니다.
- 다른 선사의 BL은 조회하지 않으므로 엑셀 ETA로 계산합니다.
- 이름이 맞지 않아 빠진 입고는 화면 아래 **확인이 필요한 자료**에 나옵니다.

## 규칙

- `SS`로 시작하는 BL만 조회합니다. 엑셀은 2행 머리글(`업체명`, `BL 번호`, `ETD`, `ETA`)로 열을 찾습니다.
- **ATA**는 도착항에서 컨테이너가 처음 양하된 날짜입니다. 예정일을 ATA로 쓰지 않습니다.
- 환적 건의 ETA는 연결 선박의 도착일입니다. 연결 선박이 정해지지 않았으면 엑셀 값을 보여줍니다.
- 첫 조회는 엑셀 날짜와, 그다음부터는 직전 조회와 비교합니다.
- 등록된 BL은 매일 오전 7시 이후 한 번 조회합니다. 실패하면 이전 값을 지우지 않고 다음 날 다시 시도합니다.
- 사이트가 자동 접속을 막으면 우회하지 않고 멈춥니다.
- 모든 컨테이너가 양하된 BL은 더 조회하지 않습니다.

## 보안

이 저장소는 공개입니다. 엑셀, 이력, 비밀번호는 `private/`에만 있고 git에서 제외됩니다.
올라가는 데이터(BL, 재고, 사용량)는 AES-256-GCM으로 암호화되지만 누구나 파일을 받을 수 있으니, 비밀번호를 짧게 바꾸지 마세요.
공개 저장소이므로 GitHub Actions 셀프 호스티드 러너는 연결하지 마세요.

대시보드의 GitHub 토큰은 그 휴대폰 브라우저에만 저장됩니다. 휴대폰을 잃어버리면 GitHub에서 토큰을 폐기하세요.

## 주의

공식 공개 API가 아니라 [Samudera 조회 페이지](https://ssl-cts.samudera.id:3000/)가 쓰는 데이터를 읽습니다. 사이트가 바뀌면 `bltrack/samudera.py`를 고쳐야 합니다.

테스트: `python -m unittest discover tests`, `node --test tests/forecast.test.js`
