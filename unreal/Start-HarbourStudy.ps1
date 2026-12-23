[CmdletBinding()]
param(
    [ValidateSet('HarbourDay','HarbourDusk','CrossingDay','LaneDusk','WheelDay','ArcadeDay','StreetDusk','FallsDay','IslandDay','TourDusk','GardenDay')]
    [string]$Map = 'HarbourDay',
    [switch]$Light,
    [switch]$Uncapped,
    [switch]$Preview,
    [switch]$Check
)
$ErrorActionPreference = 'Stop'
$root = Join-Path $PSScriptRoot 'HarbourStudy'
$program = Join-Path $root 'Builds\Town\Windows\HarbourStudy.exe'
if ((-not (Test-Path -LiteralPath $program)) -and $Map -in @('HarbourDay','HarbourDusk','CrossingDay','LaneDusk','WheelDay','ArcadeDay','StreetDusk')) {
    $program = Join-Path $root 'Builds\Trial\Windows\HarbourStudy.exe'
}
$arguments = @()
if ($Preview -or -not (Test-Path -LiteralPath $program)) {
    $ue = $env:UE_57_ROOT
    $list = Join-Path $env:ProgramData 'Epic\UnrealEngineLauncher\LauncherInstalled.dat'
    if (-not $ue -and (Test-Path -LiteralPath $list)) {
        $installed = (Get-Content -LiteralPath $list -Raw -Encoding UTF8 | ConvertFrom-Json).InstallationList
        $ue = $installed | Where-Object AppName -EQ 'UE_5.7' |
            Select-Object -First 1 -ExpandProperty InstallLocation
    }
    if (-not $ue) { $ue = 'D:\UE_5.7' }
    $program = Join-Path $ue 'Engine\Binaries\Win64\UnrealEditor.exe'
    $project = Join-Path $root 'HarbourStudy.uproject'
    $level = Join-Path $root "Content\Harbour\Maps\$Map.umap"
    if (-not (Test-Path -LiteralPath $program) -or -not (Test-Path -LiteralPath $level)) {
        throw 'Rebuild the local study first. See unreal\README.md.'
    }
    $arguments += @('"' + $project + '"')
    $arguments += @("/Game/Harbour/Maps/$Map",'-game','-NoLiveCoding')
} else {
    $arguments += "/Game/Harbour/Maps/$Map"
}
$arguments += @('-D3D12','-Windowed','-NoSplash','-NoSendAnalytics','-NoSound')
# The diagnostic script measures uncapped speed. Keep interactive viewing
# comfortable on a laptop even when the window is left open.
$limit = if ($Uncapped) { 't.MaxFPS 0' } else { 't.MaxFPS 60' }
if ($Light) {
    $arguments += @('-ResX=1280','-ResY=800',('"-ExecCmds=r.DynamicGlobalIlluminationMethod 0,r.ReflectionMethod 2,r.ScreenPercentage 80,' + $limit + '"'))
} else {
    $arguments += @('-ResX=1600','-ResY=1000',('"-ExecCmds=r.ScreenPercentage 100,' + $limit + '"'))
}
if ($Check) {
    Write-Output "$program $($arguments -join ' ')"
    return
}
# Invoked by the interactive launcher. The user controls the game window.
Start-Process -FilePath $program -ArgumentList $arguments -WorkingDirectory (Split-Path $program -Parent)
