[CmdletBinding()]
param(
    [ValidateSet('All','Stage','Import','Maps','Package','Check')]
    [string]$Mode = 'All',
    [string]$EngineRoot = $env:UE_57_ROOT,
    [string]$Source,
    [string]$Effects = 'D:\wuwa_extract\out\honami_effects',
    [string]$Python = 'python',
    [switch]$Whole = $true
)
$ErrorActionPreference = 'Stop'
$root = Join-Path $PSScriptRoot 'HarbourStudy'
$project = Join-Path $root 'HarbourStudy.uproject'
if (-not $Source) { $Source = Join-Path $PSScriptRoot '..\front\src\world\local' }
$scripts = Join-Path $root 'Scripts'
$logs = Join-Path $root 'Saved\Logs'
$maps = @('HarbourDay','HarbourDusk','CrossingDay','LaneDusk','WheelDay','ArcadeDay','StreetDusk','FallsDay','IslandDay','TourDusk','GardenDay')
New-Item -ItemType Directory -Force -Path $logs | Out-Null

if (-not $EngineRoot) {
    $list = Join-Path $env:ProgramData 'Epic\UnrealEngineLauncher\LauncherInstalled.dat'
    if (Test-Path -LiteralPath $list) {
        $items = (Get-Content -Raw -Encoding UTF8 -LiteralPath $list | ConvertFrom-Json).InstallationList
        $EngineRoot = $items | Where-Object AppName -EQ 'UE_5.7' |
            Select-Object -First 1 -ExpandProperty InstallLocation
    }
    if (-not $EngineRoot) { $EngineRoot = 'D:\UE_5.7' }
}
$editor = Join-Path $EngineRoot 'Engine\Binaries\Win64\UnrealEditor-Cmd.exe'
$uat = Join-Path $EngineRoot 'Engine\Build\BatchFiles\RunUAT.bat'

function Invoke-HarbourImport {
    param([string]$Step, [string]$Marker)
    $script = Join-Path $scripts "import_$Step.py"
    $log = Join-Path $logs "build-$Step.log"
    if (-not (Test-Path -LiteralPath $editor)) { throw "Missing UE 5.7 at $editor" }
    $arguments = @($project,'-run=pythonscript',"-script=$script",'-unattended','-nop4','-nosplash',
        '-NoSound','-NullRHI','-NoLiveCoding','-NoAssetRegistryCache','-NoAsyncTextureCompilation',
        '-NoAsyncStaticMeshCompilation','-NoCrashDialog','-NoSendAnalytics','-NoShaderCompile',
        '-NoLogWindow',"-abslog=$log",'-stdout','-FullStdOutLogOutput')
    Write-Host "Running $Step"
    & $editor @arguments *> (Join-Path $logs "build-$Step-console.txt")
    if ($LASTEXITCODE -ne 0 -or -not (Select-String -LiteralPath $log -SimpleMatch -Pattern $Marker -Quiet)) {
        throw "UE failed at $Step. See $log"
    }
    Write-Host $Marker
}

if ($Mode -in @('All','Stage')) {
    $stageArgs = @('-X','utf8',(Join-Path $scripts 'stage.py'),'--source',$Source,'--effects',$Effects)
    if ($Whole) { $stageArgs += '--whole' }
    & $Python @stageArgs
    if ($LASTEXITCODE -ne 0) { throw 'District conversion failed' }
}

if ($Mode -in @('All','Import')) {
    Invoke-HarbourImport 'geometry' 'STUDY OK geometry'
    Invoke-HarbourImport 'textures' 'STUDY OK textures'
    Invoke-HarbourImport 'materials' 'STUDY OK materials'
    Invoke-HarbourImport 'atmosphere' 'STUDY OK sky and petal assets'
}
if ($Mode -in @('All','Import','Maps')) {
    $previousMaps = $env:HARBOUR_MAPS
    try {
        $env:HARBOUR_MAPS = $maps -join ','
        Invoke-HarbourImport 'maps' 'STUDY OK maps'
    } finally { $env:HARBOUR_MAPS = $previousMaps }
}

if ($Mode -eq 'Check') {
    & $Python -X utf8 (Join-Path $scripts 'check.py')
    if ($LASTEXITCODE -ne 0) { throw 'Study checks failed' }
}

if ($Mode -in @('All','Package')) {
    if (-not (Test-Path -LiteralPath $uat)) { throw "Missing UE packaging tool at $uat" }
    foreach ($map in $maps) {
        if (-not (Test-Path -LiteralPath (Join-Path $root "Content\Harbour\Maps\$map.umap"))) {
            throw "Build or import $map before packaging"
        }
    }
    $dest = Join-Path $root 'Builds\Town'
    $log = Join-Path $logs 'build-windows.log'
    $list = ($maps | ForEach-Object { "/Game/Harbour/Maps/$_" }) -join '+'
    $arguments = @("-ScriptsForProject=$project",'BuildCookRun',"-project=$project",'-noP4',
        '-unattended','-installed','-nocompile','-nocompileeditor','-skipbuildeditor','-skipbuild',
        '-targetplatform=Win64','-clientconfig=Development','-cook',"-map=$list",'-stage','-pak',
        '-iostore','-compressed','-archive',"-archivedirectory=$dest",'-nodebuginfo','-utf8output',
        '-NoSign','-AdditionalCookerOptions=-NoSendAnalytics -NoSound -NoLiveCoding -NoCrashDialog')
    & $uat @arguments *> $log
    $exe = Join-Path $dest 'Windows\HarbourStudy.exe'
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $exe)) {
        throw "Packaging failed. See $log"
    }
    $size = (Get-ChildItem (Join-Path $dest 'Windows') -Recurse -File |
        Where-Object { $_.FullName -notmatch '\\Saved\\' } |
        Measure-Object -Property Length -Sum).Sum
    if ($size -gt 2000000000) { throw "Desktop build exceeds 2 GB ($size bytes)" }
    Write-Host "Windows build ready ($size bytes) $exe"
}
