param(
    [Parameter(Mandatory=$true)][string]$Destination,
    [string]$Gcc = "C:\msys64\ucrt64\bin\gcc.exe"
)
$ErrorActionPreference = "Stop"
$gccPath = (Resolve-Path -LiteralPath $Gcc).Path
$dest = [IO.Path]::GetFullPath($Destination)
if (Test-Path -LiteralPath $dest) { throw "Destination DLL must be new" }
& $gccPath -std=c11 -O3 -fno-fast-math -Wall -Wextra -Werror -shared (Join-Path $PSScriptRoot "pmd_audio_core.c") -o $dest
if ($LASTEXITCODE -ne 0) { throw "gcc failed" }
& $gccPath --version
Get-FileHash -Algorithm SHA256 -LiteralPath $dest
