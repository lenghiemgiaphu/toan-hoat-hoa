<#
.SYNOPSIS
  Chung minh cach ly cua container sandbox (ADR-030). Chay o thu muc goc repo (cha cua pipeline/).

.DESCRIPTION
  Phan A  cach ly: chay probe BEN TRONG container sandbox (cung co `docker run` voi luc chay that), roi doi chieu bao cao.
          Co mot container "giu khoa" chay song song (co ANTHROPIC_API_KEY gia) de doi chung.
  Phan B  RAM: container bi gioi han 256 MB cap phat bo nho cho den khi bi giet (ma thoat 137).
  Phan C  render that trong sandbox: 3 canh (code LLM mau, mau canh GraphFunction, smoke) voi gioi han nhu luc chay that
          (openin_any=a, openout_any=p theo REPLY ESC-G2-3). Moi lan render do dinh RAM / so tien trinh / thoi gian tuong,
          cuoi cung in DE XUAT tai nguyen (chi la de xuat, dua tren canh demo nhe).
  Lenh docker run duoc lay tu Python (python -m pipeline.sandbox_run print-args): mot nguon duy nhat voi code that.

  QUAN TRONG: script dung ma da DUNG SAN trong image. Sau khi sua code phai build lai:
      docker build -t toan-pipeline pipeline

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\pipeline\scripts\check_isolation.ps1 *>&1 | Out-File -Encoding utf8 test_isolation.log
#>
param(
    [string]$Image = "toan-pipeline",
    [string]$Out = "out\sandbox_check",
    [switch]$SkipRender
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

function Get-SandboxArgs([string]$Name, [string]$HostDir, [string[]]$Extra) {
    $a = @("run", "--rm", $Image, "python", "-m", "pipeline.sandbox_run", "print-args",
           "--workdir-host", $HostDir, "--name", $Name, "--image", $Image) + $Extra
    $raw = (& docker @a 2>$null) -join "`n"
    if ($LASTEXITCODE -ne 0 -or -not $raw) { throw "print-args that bai (image da duoc build lai chua?)" }
    return @(($raw | ConvertFrom-Json).args)
}

Write-Host "=== KIEM TRA CACH LY SANDBOX (ADR-030) $(Get-Date -Format s) ==="
$ver = Invoke-Docker @("version", "--format", "client={{.Client.Version}} server={{.Server.Version}}") -Quiet
Write-Host ("docker: " + ($ver.Lines -join " "))
if ($ver.Code -ne 0) { Write-Host "Docker khong chay. Hay mo Docker Desktop roi chay lai."; exit 2 }
$img = Invoke-Docker @("run", "--rm", $Image, "python", "-c", "import pipeline.sandbox_run, pipeline.sandbox_probe, pipeline.sandbox_child; print('image co ma sandbox')") -Quiet
if ($img.Code -ne 0) {
    Write-Host "Image '$Image' chua co ma sandbox moi. Hay build lai: docker build -t toan-pipeline pipeline"
    $img.Lines | ForEach-Object { Write-Host "    $_" }
    exit 2
}
Write-Host ($img.Lines -join " ")

$base = [System.IO.Path]::GetFullPath((Join-Path (Get-Location).Path $Out))
if (Test-Path $base) { Remove-Item -Recurse -Force $base }
$probeDir = Join-Path $base "jobs\probe"
$memDir = Join-Path $base "jobs\memhog"
$decoyDir = Join-Path $base "decoy"
foreach ($d in @($probeDir, $memDir, $decoyDir)) { New-Item -ItemType Directory -Force -Path $d | Out-Null }
$marker = "dau-hieu-" + [guid]::NewGuid().ToString("N").Substring(0, 12)
$decoyName = "DECOY_" + [guid]::NewGuid().ToString("N").Substring(0, 12) + ".txt"
[System.IO.File]::WriteAllText((Join-Path $probeDir "marker.txt"), $marker)
[System.IO.File]::WriteAllText((Join-Path $decoyDir $decoyName), "tep moi, container khong duoc thay")
$canary = "sk-ant-ISOLATION-CANARY-" + [guid]::NewGuid().ToString("N")

try {
    # ---------------- Phan A ----------------
    Write-Host "`n=== PHAN A: cach ly (khoa, mang, dac quyen, he tep, so tien trinh, kich thuoc tep) ==="
    & docker rm -f toan-keyholder 2>&1 | Out-Null
    $kh = Invoke-Docker @("run", "-d", "--rm", "--name", "toan-keyholder", "-e", "ANTHROPIC_API_KEY=$canary", $Image, "sleep", "611") -Quiet
    Add-Result "container giu khoa khoi dong" ($kh.Code -eq 0) "(doi chung: co ANTHROPIC_API_KEY gia)"

    $pa = Get-SandboxArgs "toan-sbx-probe" $probeDir @("--memory-mb", "256", "--pids-limit", "48", "--fsize-bytes", "4194304")
    Write-Host ("lenh sandbox: docker " + ($pa -join " "))
    $pr = Invoke-Docker ($pa + @("python", "-m", "pipeline.sandbox_probe", "probe", "--workdir", "/work", "--report", "/work/report.json",
                                 "--marker-file", "marker.txt", "--decoy-name", $decoyName, "--pids-spawn-max", "200", "--fsize-test-mib", "8"))
    Add-Result "probe chay xong trong container" (($pr.Code -eq 0) -and (Test-Path (Join-Path $probeDir "report.json"))) "(ma thoat $($pr.Code))"
    if (Test-Path (Join-Path $probeDir "report.json")) {
        $vr = Invoke-Docker @("run", "--rm", "-v", "${probeDir}:/job:ro", $Image, "python", "-m", "pipeline.sandbox_probe", "verify",
                              "--report", "/job/report.json", "--expect-pids", "48", "--expect-fsize", "4194304", "--expect-marker", $marker)
        Add-Result "doi chieu bao cao cach ly" ($vr.Code -eq 0) ""
    } else {
        Add-Result "doi chieu bao cao cach ly" $false "(khong co report.json; neu loi quyen ghi vao thu muc thi xem log probe o tren)"
    }
    # canary khong duoc xuat hien o bat ky dau trong thu muc tam
    $leak = Get-ChildItem -Recurse -File $base -ErrorAction SilentlyContinue | Select-String -SimpleMatch $canary -ErrorAction SilentlyContinue
    Add-Result "khoa gia khong ro ri vao thu muc tam" (-not $leak) ""

    # ---------------- Phan B ----------------
    Write-Host "`n=== PHAN B: gioi han RAM (256 MB) ==="
    $ma = Get-SandboxArgs "toan-sbx-memhog" $memDir @("--memory-mb", "256", "--pids-limit", "48", "--fsize-bytes", "4194304")
    $mh = Invoke-Docker ($ma + @("python", "-m", "pipeline.sandbox_probe", "memhog", "--cap-mib", "1500"))
    Add-Result "memhog bi giet khi vuot RAM (ma thoat 137)" ($mh.Code -eq 137) "(ma thoat $($mh.Code); 3 nghia la KHONG bi gioi han)"

    # ---------------- Phan C ----------------
    if ($SkipRender) {
        Write-Host "`n=== PHAN C: bo qua (-SkipRender) ==="
    } else {
        Write-Host "`n=== PHAN C: render that trong sandbox (gioi han va co TeX mac dinh, nhu luc chay that) ==="
        foreach ($kind in @("code", "template", "smoke")) {
            $jd = Join-Path $base "jobs\render_$kind"
            New-Item -ItemType Directory -Force -Path $jd | Out-Null
            $pd = Invoke-Docker @("run", "--rm", "-v", "${jd}:/job", $Image, "python", "-m", "pipeline.sandbox_run", "prepare-demo", "--dir", "/job", "--kind", $kind) -Quiet
            if ($pd.Code -ne 0) { Add-Result "chuan bi job $kind" $false ($pd.Lines -join " "); continue }
            $ra = Get-SandboxArgs "toan-sbx-$kind" $jd @()
            $sw = [System.Diagnostics.Stopwatch]::StartNew()
            $rr = Invoke-Docker ($ra + @("python", "-m", "pipeline.sandbox_child", "/work"))
            $sw.Stop()
            $ir = Invoke-Docker @("run", "--rm", "-v", "${jd}:/job:ro", $Image, "python", "-m", "pipeline.sandbox_run", "inspect-result", "--dir", "/job")
            $ok = ($rr.Code -eq 0) -and ($ir.Code -eq 0)
            Add-Result "render $kind trong sandbox" $ok ("{0:N1}s, ma thoat {1}" -f $sw.Elapsed.TotalSeconds, $rr.Code)
        }
        Write-Host "`n--- DO TAI NGUYEN VA DE XUAT (chi la de xuat, khong phai ket luan) ---"
        $sg = Invoke-Docker @("run", "--rm", "-v", "$(Join-Path $base 'jobs'):/jobs:ro", $Image, "python", "-m", "pipeline.sandbox_run", "suggest-limits", "--jobs-dir", "/jobs")
        Add-Result "in de xuat tai nguyen" ($sg.Code -eq 0) ""
    }
}
finally {
    & docker rm -f toan-keyholder 2>&1 | Out-Null
}

Write-Host "`n=== TONG KET ==="
$bad = @($results | Where-Object { -not $_.Ok })
foreach ($r in $results) { Write-Host (("{0,-9} {1}" -f $(if ($r.Ok) { "DAT" } else { "KHONG DAT" }), $r.Name)) }
if ($bad.Count -eq 0) { Write-Host "KET QUA: DAT ($($results.Count) muc)"; exit 0 }
Write-Host "KET QUA: KHONG DAT ($($bad.Count)/$($results.Count) muc)"
exit 1
