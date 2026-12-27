# bl-auto-check

Samudera BL의 ETD, ETA, ATA를 주 1회 자동 조회하고 변동 이력을 대시보드로 보여줍니다.

```
내 PC의 크롬으로 조회 → 이전 값과 비교 → 암호화 → docs/data.enc.json 업로드 → GitHub Pages
```

## 설치

Python 3.9 이상, Google Chrome, git(이 저장소에 push 가능한 로그인)이 필요합니다.

1. 저장소를 홈 폴더 바로 아래에 받습니다. 맥에서는 `문서`나 `데스크탑` 안에 두면 자동 실행이 권한 문제로 막힐 수 있습니다.
2. `private/` 폴더에 선적일정 엑셀 1개를 넣습니다. 엑셀은 읽기만 합니다. 엑셀 대신 아래 형식의 `private/bls.csv`도 됩니다.
   ```
   bl,vendor,item,po,site,etd,eta
   ```
3. 설치 스크립트를 실행합니다. 마지막에 대시보드 비밀번호가 나옵니다.
   - 맥: `bash scripts/setup_mac.sh`
   - 윈도우: `powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1`
4. 한 건을 시험한 뒤 전체를 조회합니다. 윈도우는 `.venv/bin/python` 대신 `.venv\Scripts\python`을 씁니다.
   ```
   .venv/bin/python -m bltrack --bl BL번호
   .venv/bin/python -m bltrack
   ```
5. GitHub 저장소의 Settings → Pages에서 `main` 브랜치의 `/docs`를 선택합니다.

예시 화면은 대시보드 주소 뒤에 `?demo=1`을 붙이면 볼 수 있습니다.

## 규칙

- `SS`로 시작하는 BL만 조회합니다. 엑셀은 2행 머리글(`업체명`, `BL 번호`, `ETD`, `ETA`)로 열을 찾습니다.
- **ATA**는 도착항에서 컨테이너가 처음 양하된 날짜입니다. 예정일을 ATA로 쓰지 않습니다.
- 환적 건의 ETA는 연결 선박의 도착일입니다. 연결 선박이 정해지지 않았으면 엑셀 값을 보여줍니다.
- 첫 조회는 엑셀 날짜와, 그다음부터는 직전 조회와 비교합니다.
- 조회에 실패하면 이전 값을 지우지 않고 다음 날 다시 시도합니다.
- 사이트가 자동 접속을 막으면 우회하지 않고 멈춥니다.
- 모든 컨테이너가 양하된 BL은 더 조회하지 않습니다.

## 보안

이 저장소는 공개입니다. 엑셀, 이력, 비밀번호는 `private/`에만 있고 git에서 제외됩니다.
올라가는 데이터는 AES-256-GCM으로 암호화되지만 누구나 파일을 받을 수 있으니, 비밀번호를 짧게 바꾸지 마세요.
공개 저장소이므로 GitHub Actions 셀프 호스티드 러너는 연결하지 마세요.

## 주의

공식 공개 API가 아니라 [Samudera 조회 페이지](https://ssl-cts.samudera.id:3000/)가 쓰는 데이터를 읽습니다. 사이트가 바뀌면 `bltrack/samudera.py`를 고쳐야 합니다.

테스트: `python -m unittest discover tests`
