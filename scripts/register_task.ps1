<#
.SYNOPSIS
    Registers a daily Windows scheduled task that runs scripts/run_daily.ps1.

.DESCRIPTION
    Creates (or replaces) a task for the current user. Run it once from a PowerShell
    prompt in the repository. Remove it later with:
        Unregister-ScheduledTask -TaskName OlistPipelineDaily -Confirm:$false

.PARAMETER At
    Time of day to run, e.g. "07:00".

.PARAMETER TaskName
    Name of the scheduled task.
#>
[CmdletBinding(SupportsShouldProcess)]
param(
    [string]$At = '07:00',
    [string]$TaskName = 'OlistPipelineDaily'
)

$ErrorActionPreference = 'Stop'
$script = Join-Path $PSScriptRoot 'run_daily.ps1'

$action = New-ScheduledTaskAction -Execute 'powershell.exe' `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$script`" -Export"
$trigger = New-ScheduledTaskTrigger -Daily -At $At
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Hours 1)

if ($PSCmdlet.ShouldProcess($TaskName, 'Register daily scheduled task')) {
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
        -Settings $settings -Description 'Olist ETL pipeline: next incremental batch' -Force |
        Out-Null
    Write-Host "Task '$TaskName' registered: daily at $At."
}
