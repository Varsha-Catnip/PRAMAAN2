# Commits and pushes this folder to GitHub.
#   Schedule daily at 6 PM (run once):  powershell -ExecutionPolicy Bypass -File .\git_push.ps1 -Install
#   Push right now:                     powershell -ExecutionPolicy Bypass -File .\git_push.ps1
param([switch]$Install)
Set-Location $PSScriptRoot

if ($Install) {
  $action   = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`"" -WorkingDirectory $PSScriptRoot
  $trigger  = New-ScheduledTaskTrigger -Daily -At "6:00PM"
  $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
  Register-ScheduledTask -TaskName "PRAMAAN GitHub Push" -Action $action -Trigger $trigger -Settings $settings -Force
  exit
}

New-Item -ItemType Directory -Force -Path logs | Out-Null
$env:GIT_TERMINAL_PROMPT = "0"   # fail instead of waiting for a password
function Log($text) { $line = "$(Get-Date -Format 'yyyy-MM-dd HH:mm') $text"; Write-Host $line; Add-Content "logs\git_push.log" $line }
function Fail($text) { Log "FAILED: $text"; exit 1 }

if (-not (Test-Path ".git")) { Fail "This folder is not a Git repository yet." }
$branch = (git branch --show-current | Out-String).Trim()
git add -A
if ($LASTEXITCODE -ne 0) { Fail "git add did not work." }

# never upload passwords, keys, databases or the environment
$bad = @(git diff --cached --name-only --diff-filter=AMR | Where-Object { $_ -match '(^|/)\.env($|\.(?!example))|^data/|^downloads/|(^|/)\.venv|\.db($|\.)|\.key$' })
if ($bad.Count -gt 0) { git reset -q; Fail "Stopped, private files would be uploaded: $($bad -join ', ')" }

git diff --cached --quiet
if ($LASTEXITCODE -ne 0) {
  git commit -q -m "Daily update $(Get-Date -Format 'yyyy-MM-dd HH:mm')"
  if ($LASTEXITCODE -ne 0) { Fail "Commit did not work. Check git config user.name and user.email." }
} else { Log "No new changes to commit." }

$out = (git pull --rebase origin $branch 2>&1 | Out-String)
if ($LASTEXITCODE -ne 0) { git rebase --abort 2>&1 | Out-Null; Fail "Pull did not work: $out" }
$out = (git push -u origin $branch 2>&1 | Out-String)
if ($LASTEXITCODE -ne 0) { Fail "Push did not work: $out" }
Log "OK: GitHub is up to date on branch $branch."
