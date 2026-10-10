# Launch PCSX-Redux (portable, OpenBIOS) on a disc image: run_redux.ps1 <path\to\image.cue> [-NoRun] [-Lua script.lua [-LuaPrelude "X=1"]]
param(
    [Parameter(Mandatory = $true)][string]$Cue,
    [switch]$NoRun,
    [string]$Lua,          # optional Lua file to load at start (e.g. work\tools\redux_give_item.lua)
    [string]$LuaPrelude    # optional Lua run before it, e.g. "DW12_INVENTORY=0x8013E0D4"
)
$root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$redux = Join-Path $root "work\vendor\pcsx-redux"
$data = Join-Path $root "work\vendor\pcsx-redux-data"   # settings, memory cards, logs stay here (gitignored)
New-Item -ItemType Directory -Force $data | Out-Null
$cuePath = (Resolve-Path $Cue).Path
$redArgs = @("-portable", $data, "-bios", (Join-Path $redux "openbios.bin"), "-iso", "`"$cuePath`"",
             "-logfile", (Join-Path $data "redux.log"))
if ($Lua) {
    $luaPath = (Resolve-Path $Lua).Path -replace '\\', '/'
    $redArgs += @("-exec", "`"$LuaPrelude; dofile('$luaPath')`"")
}
if (-not $NoRun) { $redArgs += "-run" }
$p = Start-Process -FilePath (Join-Path $redux "pcsx-redux.exe") -ArgumentList $redArgs -WorkingDirectory $data -PassThru
"started PCSX-Redux (pid $($p.Id)) on $cuePath" + $(if ($Lua) { " with $Lua" } else { "" })
