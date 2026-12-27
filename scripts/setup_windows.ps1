# 윈도우 설치: powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
if (-not (Test-Path .venv)) { py -3 -m venv .venv }
$py = "$root\.venv\Scripts\python.exe"
& $py -m pip install -q -r requirements.txt
if ($LASTEXITCODE) { throw "패키지 설치에 실패했습니다." }
if (-not (Test-Path private\password.txt)) {
  & $py -c "import secrets,pathlib;a='abcdefghjkmnpqrstuvwxyz23456789';pathlib.Path('private/password.txt').write_text('-'.join(''.join(secrets.choice(a) for _ in range(5)) for _ in range(4)))"
}
$act = New-ScheduledTaskAction -Execute $py -Argument "-m bltrack --due" -WorkingDirectory $root
$trg = New-ScheduledTaskTrigger -Daily -At 8:30am
$set = New-ScheduledTaskSettingsSet -StartWhenAvailable
Register-ScheduledTask -TaskName "BL Auto Check" -Action $act -Trigger $trg -Settings $set -Force | Out-Null
Write-Host "설치 완료. 매일 08:30에 확인하며, BL마다 주 1회 조회하고 실패한 건은 다음 날 다시 시도합니다."
Write-Host "대시보드 비밀번호: $(Get-Content private\password.txt)"
