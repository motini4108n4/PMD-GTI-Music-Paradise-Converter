param(
    [Parameter(Mandatory=$true)][string]$AudioBin,
    [Parameter(Mandatory=$true)][string]$NativeDll,
    [Parameter(Mandatory=$true)][string]$Destination,
    [string]$Python = "python",
    [switch]$ReviewRebuild
)
$ErrorActionPreference = "Stop"
$audio = (Resolve-Path -LiteralPath $AudioBin).Path
$native = (Resolve-Path -LiteralPath $NativeDll).Path
$nativeLock = Get-Content (Join-Path $PSScriptRoot "native-runtime.lock.json") -Raw | ConvertFrom-Json
if ((Get-FileHash -LiteralPath $native -Algorithm SHA256).Hash -ne $nativeLock."pmd_audio_core.dll") { throw "Native DLL hash mismatch" }
$dest = [IO.Path]::GetFullPath($Destination)
if (Test-Path -LiteralPath $dest) { throw "Destination must be new." }
$version = & $Python -c "import platform,PyInstaller;print(platform.python_version(),PyInstaller.__version__)"
if ($version.Trim() -ne "3.15.0 6.22.3") { throw "Expected Python 3.15.0 and PyInstaller 6.22.3. Found $version" }
$lockPath = if ($ReviewRebuild) { Join-Path $audio "review-hashes.json" } else { Join-Path $PSScriptRoot "audio-runtime.lock.json" }
$lock = Get-Content $lockPath -Raw | ConvertFrom-Json
foreach ($prop in $lock.PSObject.Properties) {
    $file = Join-Path $audio $prop.Name
    if (!(Test-Path -LiteralPath $file -PathType Leaf)) { throw "Missing $($prop.Name)" }
    if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne $prop.Value) {
        throw "Hash mismatch: $($prop.Name)"
    }
}
New-Item -ItemType Directory -Path $dest | Out-Null
$previous = @{}
foreach ($key in @("PMD_GTI_AUDIO_BIN","PMD_GTI_NATIVE_DLL","PYINSTALLER_CONFIG_DIR","PYTHONDONTWRITEBYTECODE","PYTHONHASHSEED","SOURCE_DATE_EPOCH")) {
    $previous[$key] = [Environment]::GetEnvironmentVariable($key, "Process")
}
try {
    $env:PMD_GTI_AUDIO_BIN = $audio
    $env:PMD_GTI_NATIVE_DLL = $native
    $env:PYINSTALLER_CONFIG_DIR = Join-Path $dest "cache"
    $env:PYTHONDONTWRITEBYTECODE = "1"
    $env:PYTHONHASHSEED = "0"
    $env:SOURCE_DATE_EPOCH = "1798329600"
    & $Python -B -m PyInstaller --noconfirm --distpath (Join-Path $dest "dist") --workpath (Join-Path $dest "work") (Join-Path $PSScriptRoot "build.spec")
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed." }
} finally {
    foreach ($key in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($key, $previous[$key], "Process")
    }
}
