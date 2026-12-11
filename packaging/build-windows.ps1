param(
    [string]$Python
)

$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$buildDir = Join-Path $project 'build'
$distDir = Join-Path $project 'dist'
$venvDir = Join-Path $project '.venv-build'
$venvPython = Join-Path $venvDir 'Scripts\python.exe'

function Invoke-Checked {
    param([string]$Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "El comando $Program termino con codigo $LASTEXITCODE."
    }
}

function Assert-BuildPython {
    param([string]$Program, [string[]]$Prefix = @())
    $version = Invoke-Checked $Program ($Prefix + @('--version'))
    $platform = Invoke-Checked $Program ($Prefix + @('-c', 'import sys;print(sys.platform)'))
    $architecture = Invoke-Checked $Program ($Prefix + @('-c', 'import platform;print(platform.machine())'))
    if ($version -notmatch '^Python 3\.12\.' -or $platform -ne 'win32' -or $architecture -notin @('AMD64', 'x86_64')) {
        throw 'Se requiere Python 3.12 x64 para Windows.'
    }
}

if (-not (Test-Path -LiteralPath $venvPython -PathType Leaf)) {
    $prefix = @()
    if (-not $Python) {
        if (Get-Command py.exe -ErrorAction SilentlyContinue) {
            $Python = 'py.exe'
            $prefix = @('-3.12')
        } else {
            $Python = 'python.exe'
        }
    }
    Assert-BuildPython $Python $prefix
    Invoke-Checked $Python ($prefix + @('-m', 'venv', $venvDir))
} else {
    Assert-BuildPython $venvPython
}

Invoke-Checked $venvPython @('-m', 'pip', 'install', '-r', (Join-Path $PSScriptRoot 'requirements-build-windows.txt'))
New-Item -ItemType Directory -Path $buildDir -Force | Out-Null
$icon = Join-Path $buildDir 'soundpanel.ico'
Invoke-Checked $venvPython @((Join-Path $PSScriptRoot 'icon.py'), $icon)
Invoke-Checked $venvPython @(
    '-m', 'PyInstaller', '--noconfirm', '--clean', '--onefile', '--windowed', '--noupx',
    '--name', 'Soundpanel Overpass', '--additional-hooks-dir', $PSScriptRoot,
    '--version-file', (Join-Path $PSScriptRoot 'version.txt'), '--icon', $icon,
    '--workpath', $buildDir, '--specpath', $buildDir, '--distpath', $distDir,
    (Join-Path $project 'main.py')
)
Write-Output (Join-Path $distDir 'Soundpanel Overpass.exe')
