<#
.SYNOPSIS
  Chay TAY phuong an B (REPLY ESC-G2-3): container DIEU PHOI khoi chay container SANDBOX qua Docker Engine API.
  Chay o thu muc goc repo (cha cua pipeline/). Moi muc CHUA KIEM CHUNG cho den khi co log that.

.DESCRIPTION
  - Container dieu phoi duoc gan docker.sock va co ANTHROPIC_API_KEY GIA (giong tinh huong that: dieu phoi giu khoa).
  - Container sandbox do dieu phoi tao ra KHONG duoc co socket, khoa, mang (script kiem bang probe).
  Cac buoc:  1 ping socket   2 probe cach ly   3 memhog (RAM, OOMKilled)   4 demo render 3 canh   5 khong con container mo coi.
  Duong dan thu muc tam: dieu phoi thay /jobs, Docker daemon can duong dan tren may chu (Windows). Script truyen ca hai.

  QUAN TRONG: sandbox dung ma DA DUNG SAN trong image. Sau khi sua code phai build lai:
      docker build -t toan-pipeline pipeline

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\pipeline\scripts\run_engine_demo.ps1 *>&1 | Out-File -Encoding utf8 test_engine.log
#>
param(
    [string]$Image = "toan-pipeline",
    [string]$Out = "out\sandbox_engine"
)

$ErrorActionPreference = "Continue"
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$OutputEncoding = [Console]::OutputEncoding

$results = New-Object System.Collections.ArrayList
function Add-Result([string]$Name, [bool]$Ok, [string]$Detail) {
    [void]$results.Add([pscustomobject]@{ Name = $Name; Ok = $Ok; Detail = $Detail })
    $tag = if ($Ok) { "DAT" } else { "KHONG DAT" }
    Write-Host ("[{0}] {1} {2}" -f $tag, $Name, $Detail)
}
function Invoke-Docker([string[]]$DockerArgs, [switch]$Quiet) {
    $lines = & docker @DockerArgs 2>&1 | ForEach-Object { "$_" }
    $code = $LASTEXITCODE
    if (-not $Quiet) { $lines | ForEach-Object { Write-Host "    $_" } }
    return [pscustomobject]@{ Code = $code; Lines = @($lines) }
}

Write-Host "=== CHAY TAY ENGINE API (phuong an B) $(Get-Date -Format s) ==="
$ver = Invoke-Docker @("version", "--format", "client={{.Client.Version}} server={{.Server.Version}}") -Quiet
Write-Host ("docker: " + ($ver.Lines -join " "))
if ($ver.Code -ne 0) { Write-Host "Docker khong chay. Hay mo Docker Desktop roi chay lai."; exit 2 }
$img = Invoke-Docker @("run", "--rm", $Image, "python", "-c", "import pipeline.sandbox_engine; print('image co ma engine')") -Quiet
if ($img.Code -ne 0) {
    Write-Host "Image '$Image' chua co ma moi. Hay build lai: docker build -t toan-pipeline pipeline"
    $img.Lines | ForEach-Object { Write-Host "    $_" }
    exit 2
}

$base = [System.IO.Path]::GetFullPath((Join-Path (Get-Location).Path $Out))
if (Test-Path $base) { Remove-Item -Recurse -Force $base }
$jobs = Join-Path $base "jobs"
New-Item -ItemType Directory -Force -Path $jobs | Out-Null
$canary = "sk-ant-ISOLATION-CANARY-" + [guid]::NewGuid().ToString("N")

# Container DIEU PHOI: co socket + khoa gia. Socket CHI gan o day, khong bao gio gan cho sandbox.
$orch = @("run", "--rm", "-v", "/var/run/docker.sock:/var/run/docker.sock", "-v", "${jobs}:/jobs",
          "-e", "ANTHROPIC_API_KEY=$canary", $Image, "python", "-m", "pipeline.sandbox_engine")

& docker ps -aq --filter "label=toan-sandbox=1" 2>&1 | ForEach-Object { & docker rm -f $_ 2>&1 | Out-Null }

Write-Host "`n=== 1. ping Docker socket ==="
$r = Invoke-Docker ($orch + @("ping"))
Add-Result "ping Docker Engine API qua socket" ($r.Code -eq 0) ""

Write-Host "`n=== 2. probe cach ly (container sandbox tao qua API, dieu phoi giu khoa gia) ==="
$r = Invoke-Docker ($orch + @("probe", "--root", "/jobs", "--host-root", $jobs, "--image", $Image))
Add-Result "cach ly cua container tao qua API" ($r.Code -eq 0) ""

Write-Host "`n=== 3. memhog: gioi han RAM 256 MB, phai bi giet va Docker bao OOMKilled ==="
$r = Invoke-Docker ($orch + @("memhog", "--root", "/jobs", "--host-root", $jobs, "--image", $Image))
Add-Result "gioi han RAM + co OOMKilled" ($r.Code -eq 0) ""

Write-Host "`n=== 4. demo: render 3 canh (code LLM mau, mau canh, smoke) qua API ==="
$r = Invoke-Docker ($orch + @("demo", "--root", "/jobs", "--host-root", $jobs, "--image", $Image))
Add-Result "render 3 canh qua Engine API" ($r.Code -eq 0) ""
foreach ($k in @("code", "template", "smoke")) {
    $f = Join-Path $jobs "engine_$k.mp4"
    Add-Result "co video engine_$k.mp4" ((Test-Path $f) -and ((Get-Item $f).Length -gt 1000)) ""
}

Write-Host "`n=== 5. khong con container sandbox mo coi, khoa gia khong ro ri ==="
$left = @(& docker ps -aq --filter "label=toan-sandbox=1" 2>$null)
Add-Result "khong con container sandbox mo coi" ($left.Count -eq 0) "(con $($left.Count))"
$leak = Get-ChildItem -Recurse -File $jobs -ErrorAction SilentlyContinue | Where-Object { $_.Extension -ne ".mp4" } | Select-String -SimpleMatch $canary -ErrorAction SilentlyContinue
Add-Result "khoa gia khong ro ri vao thu muc tam" (-not $leak) ""
& docker ps -aq --filter "label=toan-sandbox=1" 2>&1 | ForEach-Object { & docker rm -f $_ 2>&1 | Out-Null }

Write-Host "`n=== TONG KET ==="
$bad = @($results | Where-Object { -not $_.Ok })
foreach ($x in $results) { Write-Host (("{0,-9} {1}" -f $(if ($x.Ok) { "DAT" } else { "KHONG DAT" }), $x.Name)) }
if ($bad.Count -eq 0) { Write-Host "KET QUA: DAT ($($results.Count) muc)"; exit 0 }
Write-Host "KET QUA: KHONG DAT ($($bad.Count)/$($results.Count) muc)"
exit 1
