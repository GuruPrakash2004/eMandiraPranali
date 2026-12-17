<#
.SYNOPSIS
    Builds ONE zip file to copy to a server: the backend, the built website and the installer - without the things that must not travel
    (the Python environment, node_modules, .git, logs, your .env with its passwords).

.DESCRIPTION
    Run on the development PC (double-click Make-Package.cmd). On the server: extract the zip anywhere (for example D:\eMandira),
    double-click deployment\Install-eMandira.cmd, choose 1.

.PARAMETER OutputDir   Where the zip is written (default: <app>\deployment\_package).
.PARAMETER Build       Rebuild the website with "npm run build" first (default: only when frontend\dist is missing or older than the source).
.PARAMETER NoBuild     Never build; use frontend\dist as it is.
.PARAMETER Full       Build the FULL package for a first install (everything). Without it the zip is an UPDATE package: only the folders that are replaced on an installed PC.
.PARAMETER IncludeRpts Update package only: also put backend\Rpts (the .rpt report files) in. Normally left out - the client already has them.
.PARAMETER NoExeBuild Do not rebuild RptBridge.exe and the Print Agent from their Program.cs (the exes already in backend\tools\*\bin are used, if they are not older than the source).
.PARAMETER IncludeEnv  Also put backend\.env and runtime_db_settings.json into the zip (they hold passwords - keep the zip private).
#>
[CmdletBinding()]
param(
    [string]$OutputDir = '',
    [switch]$Build,
    [switch]$NoBuild,
    [switch]$IncludeEnv,
    [switch]$NoExeBuild,
    [switch]$Full,
    [switch]$IncludeRpts,
    [switch]$NoPause
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

function Say([string]$text, [string]$color = 'Gray') { Write-Host $text -ForegroundColor $color }

try {
    $root = Split-Path -Parent $PSScriptRoot
    foreach ($need in @('backend\app\main.py', 'backend\requirements.txt', 'frontend\package.json', 'deployment\Install-eMandira.ps1')) {
        if (-not (Test-Path -LiteralPath (Join-Path $root $need))) { throw "This does not look like the application folder: $need is missing." }
    }
    if (-not $OutputDir) { $OutputDir = Join-Path $root 'deployment\_package' }
    $dist = Join-Path $root 'frontend\dist'
    $distIndex = Join-Path $dist 'index.html'

    # ---- 1. the website ---------------------------------------------------------------------------------------------
    Say ''
    Say '>> The website (frontend\dist)' Cyan
    $needBuild = $Build.IsPresent
    if (-not $NoBuild -and -not $needBuild) {
        if (-not (Test-Path -LiteralPath $distIndex)) { $needBuild = $true }
        else {
            $distTime = (Get-Item -LiteralPath $distIndex).LastWriteTime
            $newest = Get-ChildItem -LiteralPath (Join-Path $root 'frontend\src') -Recurse -File -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
            if ($newest -and $newest.LastWriteTime -gt $distTime) { $needBuild = $true; Say "   the source changed after the last build ($($newest.Name))" }
        }
    }
    if ($needBuild -and -not $NoBuild) {
        $npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
        if (-not $npm) { throw 'The website must be (re)built but Node.js / npm is not installed on this PC. Install Node.js LTS, or build it elsewhere and run this with -NoBuild.' }
        Say '   running: npm run build (a minute or two)...'
        $front = Join-Path $root 'frontend'
        if (-not (Test-Path -LiteralPath (Join-Path $front 'node_modules'))) {
            Say '   node_modules is missing: running npm install first...'
            $p = Start-Process -FilePath $npm.Source -ArgumentList 'install' -WorkingDirectory $front -Wait -PassThru -NoNewWindow
            if ($p.ExitCode -ne 0) { throw 'npm install failed.' }
        }
        $p = Start-Process -FilePath $npm.Source -ArgumentList @('run', 'build') -WorkingDirectory $front -Wait -PassThru -NoNewWindow
        if ($p.ExitCode -ne 0) { throw 'npm run build failed. Fix the errors above and run this again.' }
    }
    if (-not (Test-Path -LiteralPath $distIndex)) { throw 'frontend\dist\index.html does not exist. Build the website first (cd frontend; npm run build).' }
    # a build made with the development settings would call http://localhost:8010 from every counter PC
    $bad = Get-ChildItem -LiteralPath $dist -Recurse -File -Include *.js | Select-String -Pattern 'localhost:8010' -List | Select-Object -First 1
    if ($bad) { throw "frontend\dist was built with the development API address (found localhost:8010 in $($bad.Filename)). Rebuild it with 'npm run build' (production mode) and run this again." }
    Say '   OK  (built for the production address /api/v1)' Green

    # ---- 1b. the print programs ---------------------------------------------------------------------------------------
    # RptBridge.exe (Crystal print service) and the Print Agent are compiled from Program.cs. A package must never carry an exe that is
    # older than its source: the client would keep running the old print code after an update.
    Say ''
    Say '>> The print programs (RptBridge.exe, Print Agent)' Cyan
    $exeInfo = @()
    foreach ($t in @(@{ Dir = 'backend\tools\rptbridge'; Exe = 'RptBridge.exe' }, @{ Dir = 'backend\tools\printagent'; Exe = 'VTemplePrintAgent.exe' })) {
        $dir = Join-Path $root $t.Dir
        $src = Join-Path $dir 'Program.cs'
        $exe = Join-Path $dir ('bin\' + $t.Exe)
        if (-not (Test-Path -LiteralPath $src)) { continue }
        $stale = (-not (Test-Path -LiteralPath $exe)) -or ((Get-Item -LiteralPath $exe).LastWriteTime -lt (Get-Item -LiteralPath $src).LastWriteTime)
        if ($stale -and -not $NoExeBuild) {
            Say "   building $($t.Exe) from Program.cs ..."
            $b = Start-Process -FilePath "$env:WINDIR\System32\cmd.exe" -ArgumentList @('/c', ('"' + (Join-Path $dir 'build.cmd') + '"')) -WorkingDirectory $dir -Wait -PassThru -NoNewWindow
            if ($b.ExitCode -ne 0) { throw "Building $($t.Exe) failed (code $($b.ExitCode)). RptBridge needs the Crystal runtime DLLs on this PC; fix that, or copy a freshly built exe into $($t.Dir)\bin and run this with -NoExeBuild." }
            $stale = (-not (Test-Path -LiteralPath $exe)) -or ((Get-Item -LiteralPath $exe).LastWriteTime -lt (Get-Item -LiteralPath $src).LastWriteTime)
        }
        if (-not (Test-Path -LiteralPath $exe)) { throw "$($t.Dir)\bin\$($t.Exe) does not exist. Build it (build.cmd in that folder) and run this again." }
        if ($stale) { throw "$($t.Dir)\bin\$($t.Exe) is OLDER than its Program.cs, so the client would keep the old print code. Build it (build.cmd in that folder), or run again without -NoExeBuild." }
        $stamp2 = (Get-Item -LiteralPath $exe).LastWriteTime.ToString('yyyy-MM-dd HH:mm')
        Say "   OK  $($t.Exe) (built $stamp2)" Green
        $exeInfo += "$($t.Exe) built : $stamp2"
    }

    # ---- 2. stage the files -----------------------------------------------------------------------------------------
    Say ''
    Say '>> Collecting the files' Cyan
    $stamp = Get-Date -Format 'yyyyMMdd-HHmm'
    $stage = Join-Path $env:TEMP "eMandira-stage-$stamp"
    if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
    $top = Join-Path $stage 'eMandira'
    New-Item -ItemType Directory -Force -Path $top | Out-Null

    function Copy-Tree([string]$from, [string]$to, [string[]]$skipDirs = @(), [string[]]$skipFiles = @()) {
        $args2 = @($from, $to, '/E', '/NFL', '/NDL', '/NJH', '/NJS', '/NP')
        if ($skipDirs.Count)  { $args2 += '/XD'; $args2 += $skipDirs }
        if ($skipFiles.Count) { $args2 += '/XF'; $args2 += $skipFiles }
        & robocopy.exe @args2 | Out-Null
        if ($LASTEXITCODE -ge 8) { throw "robocopy failed copying $from (code $LASTEXITCODE)" }
    }

    $backendSkipFiles = @('*.pyc', '*.log')
    if (-not $IncludeEnv) { $backendSkipFiles += @('.env', 'runtime_db_settings.json', 'print_service_settings.json', 'alertify_settings.json') }
    $keepOut = @('.venv', 'logs', '__pycache__', '.pytest_cache', 'tests', 'welcome_media', 'data', 'secrets', 'vanna_store')
    if ($Full) {
        Copy-Tree (Join-Path $root 'backend') (Join-Path $top 'backend') $keepOut $backendSkipFiles
        Copy-Tree $dist (Join-Path $top 'frontend\dist')
        Copy-Tree (Join-Path $root 'deployment') (Join-Path $top 'deployment') @('_package', 'installers', 'wheels') @('install-settings.json')
        $installers = Join-Path $root 'deployment\installers'
        if (Test-Path -LiteralPath $installers) { Copy-Tree $installers (Join-Path $top 'deployment\installers') }     # offline installers travel along
        $wheels = Join-Path $root 'deployment\wheels'
        if (Test-Path -LiteralPath $wheels) { Copy-Tree $wheels (Join-Path $top 'deployment\wheels') }
        if (Test-Path -LiteralPath (Join-Path $root 'README.md')) { Copy-Item -LiteralPath (Join-Path $root 'README.md') -Destination $top }
    } else {
        # UPDATE package: only the folders that change between versions, in the same places as on the installed PC, so the support team
        # can copy each one over its twin. Not in here (so they can never be overwritten): .env, settings, logs, .venv, Rpts.
        foreach ($sub in @('app', 'tools', 'sql', 'analytics_service', 'user_manuals')) {
            $from = Join-Path $root "backend\$sub"
            if (Test-Path -LiteralPath $from) { Copy-Tree $from (Join-Path $top "backend\$sub") $keepOut $backendSkipFiles }
        }
        Copy-Item -LiteralPath (Join-Path $root 'backend\requirements.txt') -Destination (New-Item -ItemType Directory -Force -Path (Join-Path $top 'backend')).FullName -Force
        if ($IncludeRpts) { Copy-Tree (Join-Path $root 'backend\Rpts') (Join-Path $top 'backend\Rpts') }
        Copy-Tree $dist (Join-Path $top 'frontend\dist')
        Copy-Tree (Join-Path $root 'deployment') (Join-Path $top 'deployment') @('_package', 'installers', 'wheels') @('install-settings.json')
    }

    $commit = ''
    try { $commit = (& git -C $root rev-parse --short HEAD 2>$null) } catch { }
    $info = @(
        "e-Mandira Pranali package built $(Get-Date -Format 'yyyy-MM-dd HH:mm') on $($env:COMPUTERNAME)",
        "source commit : $commit",
        "contains .env : $($IncludeEnv.IsPresent)",
        $exeInfo,
        '',
        $(if ($Full) { 'FULL package (first install).' } else { 'UPDATE package: only the folders that are replaced on an installed PC. See 1-READ-ME-FIRST.txt.' }),
        'FIRST install on a server: extract this zip (for example to D:\eMandira), open the deployment folder, double-click Install-eMandira.cmd and choose 1.',
        'NEW VERSION on an installed server: see 1-READ-ME-FIRST.txt (Install-eMandira.cmd, choose 3, paste the folders over the installed ones).'
    )
    Set-Content -LiteralPath (Join-Path $top 'PACKAGE-INFO.txt') -Value $info -Encoding UTF8
    if (-not $Full) {
        $guide = @(
            'READ ME FIRST - how to put this UPDATE on a PC that is already installed',
            '=========================================================================',
            '',
            '1. Open deployment\Install-eMandira.cmd in the INSTALLED folder, type 3 (Update).',
            '2. When it says "copy the new files now", copy the folders below from this zip into the installed folder.',
            '   Each folder here has the same name and place as its twin in the installed folder: paste over it and click Yes to replace all.',
            '3. Press Enter in the installer. It starts everything again.',
            '',
            'FOLDERS IN THIS ZIP                      WHAT IT IS',
            '---------------------------------------  ------------------------------------------------------------',
            'backend\app                              the program (screens, printing logic, reports)',
            'backend\tools                            print bridge (RptBridge.exe) and Print Agent',
            'backend\requirements.txt                 list of Python packages (the installer applies it)',
            'backend\sql, analytics_service, user_manuals   supporting files',
            'frontend\dist                            the website screens',
            'deployment                               the installer itself',
            '',
            'NOT IN THIS ZIP, so nothing of yours is overwritten: backend\.env, database / printer / alert settings, logs, the Python',
            'environment and the temple report files (backend\Rpts).' + $(if ($IncludeRpts) { ' (This zip DOES include backend\Rpts: replace it only if you were told to.)' } else { '' })
        )
        Set-Content -LiteralPath (Join-Path $top '1-READ-ME-FIRST.txt') -Value $guide -Encoding UTF8
    }

    # ---- 3. the zip -------------------------------------------------------------------------------------------------
    Say ''
    Say '>> Creating the zip' Cyan
    New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
    $kind = if ($Full) { 'FULL-first-install' } else { 'UPDATE' }
    $zip = Join-Path $OutputDir "eMandira-$kind-$stamp.zip"
    if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::CreateFromDirectory($stage, $zip, [IO.Compression.CompressionLevel]::Optimal, $false)
    Remove-Item -LiteralPath $stage -Recurse -Force

    $mb = [math]::Round((Get-Item -LiteralPath $zip).Length / 1MB, 1)
    Say ''
    Say "Package ready ($mb MB):" Green
    Say "    $zip" White
    Say ''
    Say 'First install: extract it (for example to D:\eMandira), run deployment\Install-eMandira.cmd and choose 1.' Gray
    Say 'New version: run deployment\Install-eMandira.cmd in the installed folder, choose 3, copy this zip over the folder when asked.' Gray
    if (-not $IncludeEnv) { Say 'The database password is NOT in the package - the installer asks for it on the server.' Gray }
    else { Say 'WARNING: this zip contains backend\.env (passwords). Keep it private.' Yellow }
} catch {
    Write-Host ''
    Write-Host "FAILED: $($_.Exception.Message)" -ForegroundColor Red
    $global:LASTEXITCODE = 1
}
if (-not $NoPause) { Write-Host ''; [void](Read-Host 'Press Enter to close') }
