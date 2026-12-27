#!/bin/bash
# 맥 설치: bash scripts/setup_mac.sh   (10분마다 새 BL 확인)
set -e
cd "$(dirname "$0")/.."; ROOT="$PWD"
[ -d "/Applications/Google Chrome.app" ] || { echo "Google Chrome을 먼저 설치해 주세요."; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3,9))' || { echo "Python 3.9 이상이 필요합니다."; exit 1; }
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
if [ ! -s private/password.txt ]; then
  (umask 077; .venv/bin/python -c "import secrets;a='abcdefghjkmnpqrstuvwxyz23456789';print('-'.join(''.join(secrets.choice(a) for _ in range(5)) for _ in range(4)))" > private/password.txt)
fi
PLIST="$HOME/Library/LaunchAgents/com.bl-auto-check.plist"
mkdir -p "$HOME/Library/LaunchAgents"
cat > "$PLIST" <<P
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>com.bl-auto-check</string>
<key>ProgramArguments</key><array><string>$ROOT/.venv/bin/python</string><string>-m</string><string>bltrack</string><string>--due</string></array>
<key>WorkingDirectory</key><string>$ROOT</string>
<key>EnvironmentVariables</key><dict><key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string><key>PYTHONUNBUFFERED</key><string>1</string></dict>
<key>StartInterval</key><integer>600</integer><key>RunAtLoad</key><true/>
<key>StandardOutPath</key><string>$ROOT/private/run.log</string>
<key>StandardErrorPath</key><string>$ROOT/private/run.log</string>
</dict></plist>
P
launchctl bootout "gui/$UID/com.bl-auto-check" 2>/dev/null || true
launchctl bootstrap "gui/$UID" "$PLIST"
echo "설치 완료. 10분마다 새 BL을 확인합니다. 등록된 BL은 주 1회, 실패한 건은 하루 뒤 다시 조회합니다."
echo "대시보드 비밀번호: $(cat private/password.txt)"
