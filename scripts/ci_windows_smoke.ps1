# The clean-PC test of the Windows package (run by .github/workflows/build.yml on a fresh windows-latest machine).
#
#   ./scripts/ci_windows_smoke.ps1 -Zip pkg/Passato-windows.zip -Demo demo -Work $env:RUNNER_TEMP/clean -PsdSample psd_sample
#
# Checks the SHA-256 file against the zip, unzips it, takes Python off the PATH (a studio PC has none), then runs Passato.exe run on the committed demo cuts (cut_flagged and cut_pass),
# on an empty folder (it must refuse with a message, not crash) and on a PSD delivery. Fails (non-zero exit) when anything crashes or the Japanese report and the retake list are not produced.
param(
  [Parameter(Mandatory = $true)][string]$Zip,
  [Parameter(Mandatory = $true)][string]$Demo,
  [Parameter(Mandatory = $true)][string]$Work,
  [string]$PsdSample = ""
)
$ErrorActionPreference = 'Stop'

function Fail([string]$msg) { throw "FAIL: $msg" }
function Q([string]$s) { '"' + $s + '"' }

# ---- 1. the hash file matches the zip (what the studio's IT would check)
$want = ((Get-Content -Raw "$Zip.sha256").Trim() -split '\s+')[0].ToLower()
$got = (Get-FileHash $Zip -Algorithm SHA256).Hash.ToLower()
if ($want -ne $got) { Fail "SHA-256 file ($want) does not match the zip ($got)" }
Write-Host "SHA-256 ok: $got"

# ---- 2. unzip into a folder with Japanese and a space in its name, and take Python away
New-Item -ItemType Directory -Force -Path $Work | Out-Null
$root = Join-Path $Work "Passato 検査"
Expand-Archive -Path $Zip -DestinationPath $root -Force
$exe = Join-Path $root "Passato\Passato.exe"
if (-not (Test-Path $exe)) { Fail "Passato.exe is not in the zip (looked for $exe)" }
$env:PATH = (($env:PATH -split ';') | Where-Object { $_ -and ($_ -notmatch 'Python|hostedtoolcache') }) -join ';'
foreach ($v in 'PYTHONPATH', 'PYTHONHOME', 'PYTHONUTF8', 'PYTHONIOENCODING') { Remove-Item "Env:$v" -ErrorAction SilentlyContinue }
if (Get-Command python -ErrorAction SilentlyContinue) { Write-Host "note: a python is still on the PATH ($((Get-Command python).Source)); the exe does not use it" }

# ---- helpers
function Run-Passato([string]$name, [string[]]$argv) {
  $log = Join-Path $Work "$name.out.txt"; $err = Join-Path $Work "$name.err.txt"
  $p = Start-Process -FilePath $exe -ArgumentList $argv -NoNewWindow -Wait -PassThru -RedirectStandardOutput $log -RedirectStandardError $err
  Write-Host "--- $name : exit $($p.ExitCode)"
  Get-Content $log -ErrorAction SilentlyContinue | Select-Object -First 12 | ForEach-Object { Write-Host "  $_" }
  Get-Content $err -ErrorAction SilentlyContinue | Select-Object -First 12 | ForEach-Object { Write-Host "  [err] $_" }
  if ((Get-Content -Raw $err -ErrorAction SilentlyContinue) -match 'Traceback') { Fail "$name printed a Traceback" }
  return $p.ExitCode
}
$ja = '[\p{IsHiragana}\p{IsKatakana}\p{IsCJKUnifiedIdeographs}]'
function Assert-Outputs([string]$out, [int]$expectedShown) {
  foreach ($f in 'report.html', 'report.json', 'retake_list_ja.html', 'retake_list_ja.xlsx') {
    $path = Join-Path $out $f
    if (-not (Test-Path $path) -or (Get-Item $path).Length -eq 0) { Fail "$f was not produced in $out" }
  }
  foreach ($f in 'report.html', 'retake_list_ja.html') {
    if ((Get-Content -Raw -Encoding UTF8 (Join-Path $out $f)) -notmatch $ja) { Fail "$f has no Japanese text" }
  }
  $head = [System.IO.File]::ReadAllBytes((Join-Path $out 'retake_list_ja.xlsx'))[0..1]
  if ($head[0] -ne 0x50 -or $head[1] -ne 0x4B) { Fail "retake_list_ja.xlsx is not an xlsx (zip) file" }
  $rep = Get-Content -Raw -Encoding UTF8 (Join-Path $out 'report.json') | ConvertFrom-Json
  $shown = @($rep.flags | Where-Object { $_.confidence -ge 0.6 }).Count
  if ($shown -ne $expectedShown) { Fail "$out : $shown problems at or above 0.6, expected $expectedShown" }
  Write-Host "  outputs ok in $out ($shown problems shown)"
}

# ---- 3. the two committed demo cuts, output into a Japanese + spaced folder name
foreach ($case in @(@('cut_flagged', 9), @('cut_pass', 0))) {
  $name, $expect = $case
  $out = Join-Path $Work "出力 $name"
  $code = Run-Passato $name @('run', (Q (Join-Path $Demo $name)), '--out', (Q $out))
  if ($code -ne 0) { Fail "Passato.exe run $name exited with $code" }
  Assert-Outputs $out $expect
}

# ---- 4. an empty folder is refused with a message, not a crash
$empty = Join-Path $Work "空のフォルダ"
New-Item -ItemType Directory -Force -Path $empty | Out-Null
$code = Run-Passato 'empty' @('run', (Q $empty), '--out', (Q (Join-Path $Work 'out_empty')))
if ($code -ne 1) { Fail "an empty delivery should be refused with exit 1, got $code" }
if (Test-Path (Join-Path $Work 'out_empty')) { Fail "a refused run left an output folder behind" }

# ---- 5. a PSD delivery (the format a studio is most likely to send)
if ($PsdSample -ne "") {
  $out = Join-Path $Work "出力 psd"
  $code = Run-Passato 'psd' @('run', (Q (Resolve-Path $PsdSample).Path), '--out', (Q $out))
  if ($code -ne 0) { Fail "Passato.exe run on a PSD delivery exited with $code" }
  Assert-Outputs $out 0
}
Write-Host "ALL CLEAN-PC CHECKS PASSED"
