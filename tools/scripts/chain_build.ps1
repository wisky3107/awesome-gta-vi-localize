# Build a chained delta update with Sony's img_create against the previous build's .remastered.pkg.
#   powershell -File chain_build.ps1 -Dir D:\build\chain\01.005.000_X `
#       -Name UPDATE_EP1004-PPSA38500_00-GRANDTHEFTAUTO00-A0105-V0105 `
#       -Ref  D:\build\chain\01.004.000_B\EP1004-PPSA38500_00-GRANDTHEFTAUTO00-A0104-V0104.remastered.pkg
# Needs ~207 GB free for the new .remastered.pkg (keep it: it is the reference of the NEXT update).
# For the very first update after a fresh base install, build with fpkg-cli instead:
#   fpkg-cli build --source <staging> --output <dir> --sdk-reference <ORIGINAL base .pkg>
#     --sdk-base-folder D:\dump\PPSA38500_01.002.001 --version 01.003.000
#     --sdk-patch-output both --sdk-keep-intermediate --temp D:\build\tmp
param(
    [Parameter(Mandatory)] [string]$Dir,
    [Parameter(Mandatory)] [string]$Name,
    [Parameter(Mandatory)] [string]$Ref
)
$ErrorActionPreference = 'Stop'
Set-Location $Dir
$pub = 'C:\Program Files\PSVIETHOA FPKG Builder\sony-sdk\toolchain\prospero-pub-cmd.exe'
$partial = Join-Path $Dir "$Name.partial.pkg"
$t = Get-Date
& $pub img_create --oformat nwonly --compression_level 7 --ref_pkg_path $Ref (Join-Path $Dir "$Name.gp5") $partial *> (Join-Path $Dir 'img_create.log')
$code = $LASTEXITCODE
"exit=$code elapsed=$((Get-Date) - $t)" | Tee-Object -Append (Join-Path $Dir 'img_create.log')
if ($code -ne 0) { throw "img_create failed ($code), see img_create.log" }
Move-Item $partial (Join-Path $Dir "$Name.pkg")
$stem = $Name -replace '^UPDATE_', ''
Move-Item "$partial.remastered.pkg" (Join-Path $Dir "$stem.remastered.pkg")
Get-ChildItem $Dir -File | Select-Object Name, Length
