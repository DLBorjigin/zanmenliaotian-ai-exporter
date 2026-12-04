param(
    [string]$Python,
    [string]$Harness,
    [switch]$LocalExport
)

$ErrorActionPreference = "Stop"
if ($Python) {
    $pythonCandidates = @(Get-Command $Python -CommandType Application | Select-Object -ExpandProperty Source)
}
else {
    $storeAlias = Join-Path $env:LOCALAPPDATA "Microsoft\WindowsApps\python.exe"
    $cachedPython = Join-Path $env:USERPROFILE ".cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
    $pythonCandidates = @(
        Get-Command python -All -CommandType Application -ErrorAction SilentlyContinue |
            Where-Object Source -NE $storeAlias | Select-Object -ExpandProperty Source
        if (Test-Path -LiteralPath $cachedPython -PathType Leaf) { $cachedPython }
    )
}
$pythonExecutable = $null
foreach ($candidate in $pythonCandidates) {
    try {
        & $candidate -I -B -c "import sys, cryptography; sys.exit(0 if sys.version_info >= (3, 11) else 1)" 2>$null
        if ($LASTEXITCODE -eq 0) {
            $pythonExecutable = $candidate
            break
        }
    }
    catch {
        continue
    }
}
if (-not $pythonExecutable) {
    throw "Python 3.11+ with cryptography was not found. Supply its executable path with -Python."
}

if ($LocalExport) {
    & $pythonExecutable -I -B (Join-Path $PSScriptRoot "local_export.py") chat
    exit $LASTEXITCODE
}

if (-not $Harness) {
    foreach ($menu in @($env:APPDATA, $env:ProgramData)) {
        $shortcut = Join-Path $menu "Microsoft\Windows\Start Menu\Programs\DeepSeek Harness.lnk"
        if (Test-Path -LiteralPath $shortcut -PathType Leaf) {
            $shell = New-Object -ComObject WScript.Shell
            $target = $shell.CreateShortcut($shortcut).TargetPath
            if ($target -and (Test-Path -LiteralPath $target -PathType Leaf)) {
                $Harness = $target
                break
            }
        }
    }
    if (-not $Harness) {
        $Harness = @(
            (Join-Path $env:LOCALAPPDATA "Programs\DeepSeek Harness\DeepSeek Harness.exe")
            (Join-Path $env:ProgramFiles "DeepSeek Harness\DeepSeek Harness.exe")
        ) | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
    }
}
if ($Harness -and (Test-Path -LiteralPath $Harness -PathType Container)) {
    $Harness = Join-Path $Harness "DeepSeek Harness.exe"
}
if (-not $Harness -or -not (Test-Path -LiteralPath $Harness -PathType Leaf) -or
    (Split-Path -Leaf $Harness) -ne "DeepSeek Harness.exe") {
    throw "DeepSeek Harness Desktop was not found. Pass its installation folder or DeepSeek Harness.exe with -Harness."
}
$harnessExecutable = (Resolve-Path -LiteralPath $Harness).ProviderPath
$archive = Join-Path (Split-Path -Parent $harnessExecutable) "resources\app.asar"
if (-not (Test-Path -LiteralPath $archive -PathType Leaf)) {
    throw "This Desktop installation does not contain resources\app.asar."
}

$previousNodeMode = $env:ELECTRON_RUN_AS_NODE
$env:ELECTRON_RUN_AS_NODE = "1"
try {
    & $harnessExecutable (Join-Path $PSScriptRoot "register-desktop.cjs") $pythonExecutable
    if ($LASTEXITCODE -ne 0) {
        throw "Desktop preset registration failed with code $LASTEXITCODE."
    }
}
finally {
    $env:ELECTRON_RUN_AS_NODE = $previousNodeMode
}
