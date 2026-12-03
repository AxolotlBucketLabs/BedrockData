param(
    [Parameter(Mandatory = $true)]
    [string] $Matrix,

    [switch] $Force
)

$ErrorActionPreference = 'Stop'
$pending = $Matrix | ConvertFrom-Json
foreach ($build in $pending.include) {
    $parameters = @{
        Channel = $build.channel
        Version = $build.version
    }
    if ($Force) {
        $parameters.Force = $true
    }
    & (Join-Path $PSScriptRoot 'collect_bds.ps1') @parameters
    if ($LASTEXITCODE -ne 0) {
        throw "Collection failed for $($build.channel)/$($build.version)."
    }
}
