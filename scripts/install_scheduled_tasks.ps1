<#
.SYNOPSIS
  Registers (or removes) Windows scheduled tasks that keep the market database growing
  even when the dashboard is not open.

.DESCRIPTION
  Creates two tasks for the current user (no admin rights needed):
    - "GameTrendAnalyzer - Daily Crawl": runs scripts\crawl_once.py at the crawl hour and again
      12 hours later as a safety net, retrying incomplete sources hourly between them.
      A delayed logon trigger also repairs missed collections after signing in.
      The script retries only incomplete sources for today,
      preserving charts already collected successfully.
      "Start when available" makes Windows run a missed crawl as soon as the PC is on again.
    - "GameTrendAnalyzer - Weekly DB Backup": copies data\game_trends.db to data\backups\
      every Sunday and keeps the newest 8 copies.

  Tasks run only while you are logged on (no password is stored), hidden (pythonw.exe).

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\install_scheduled_tasks.ps1
  powershell -ExecutionPolicy Bypass -File scripts\install_scheduled_tasks.ps1 -CrawlTime 07:30
  powershell -ExecutionPolicy Bypass -File scripts\install_scheduled_tasks.ps1 -Uninstall
#>
param(
    [string]$CrawlTime = "06:00",
    [ValidateRange(1, 12)]
    [int]$RetryHours = 1,
    [ValidateSet("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")]
    [string]$BackupDay = "Sunday",
    [string]$BackupTime = "12:00",
    [switch]$Preview,
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Pythonw = Join-Path $Root ".venv\Scripts\pythonw.exe"
$CrawlTaskName = "GameTrendAnalyzer - Daily Crawl"
$BackupTaskName = "GameTrendAnalyzer - Weekly DB Backup"
$TaskFolder = "\GameTrendAnalyzer\"

if ($Uninstall) {
    if ($Preview) {
        throw "Use -Preview to inspect installation; it cannot be combined with -Uninstall."
    }
    foreach ($name in @($CrawlTaskName, $BackupTaskName)) {
        if (Get-ScheduledTask -TaskName $name -TaskPath $TaskFolder -ErrorAction SilentlyContinue) {
            Unregister-ScheduledTask -TaskName $name -TaskPath $TaskFolder -Confirm:$false
            Write-Host "Removed: $name"
        }
    }
    return
}

if (-not (Test-Path $Pythonw)) {
    throw "Không tìm thấy $Pythonw. Hãy chạy start.bat một lần để tạo môi trường ảo (.venv) trước."
}

$crawlAt = [datetime]::ParseExact($CrawlTime, "HH:mm", $null)
$backupAt = [datetime]::ParseExact($BackupTime, "HH:mm", $null)
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited

$crawlSettings = New-ScheduledTaskSettingsSet `
    -Disable `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -RunOnlyIfNetworkAvailable `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1) `
    -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 15)

# Local SQLite backups must still run when Windows has no network connection.
$backupSettings = New-ScheduledTaskSettingsSet `
    -Disable -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 1) `
    -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 15)

# --- Daily crawl ---
$crawlAction = New-ScheduledTaskAction -Execute $Pythonw `
    -Argument "`"$(Join-Path $Root 'scripts\crawl_once.py')`"" -WorkingDirectory $Root
$crawlTriggers = foreach ($startAt in @($crawlAt, $crawlAt.AddHours(12))) {
    $trigger = New-ScheduledTaskTrigger -Daily -At $startAt
    $repetition = (New-ScheduledTaskTrigger -Once -At $startAt `
        -RepetitionInterval (New-TimeSpan -Hours $RetryHours)).Repetition
    # Stop repeating just before the next daily anchor; never terminate a running crawl.
    $repetition.Duration = "PT11H59M59S"
    $repetition.StopAtDurationEnd = $false
    $trigger.Repetition = $repetition
    $trigger
}
$logonTrigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$logonTrigger.Delay = "PT1M"
$crawlTriggers = @($crawlTriggers) + @($logonTrigger)

# --- Weekly backup ---
$backupAction = New-ScheduledTaskAction -Execute $Pythonw `
    -Argument "`"$(Join-Path $Root 'scripts\backup_db.py')`" --keep 8" -WorkingDirectory $Root
$backupTrigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek $BackupDay -At $backupAt

if ($Preview) {
    [pscustomobject]@{
        task_folder = $TaskFolder
        user_logon = [string]$principal.LogonType
        run_level = [string]$principal.RunLevel
        crawl = [pscustomobject]@{
            name = $CrawlTaskName; executable = $crawlAction.Execute; arguments = $crawlAction.Arguments
            working_directory = $crawlAction.WorkingDirectory
            daily_times = @($crawlAt.ToString('HH:mm'), $crawlAt.AddHours(12).ToString('HH:mm'))
            retry_interval = $crawlTriggers[0].Repetition.Interval
            retry_duration = $crawlTriggers[0].Repetition.Duration
            logon_delay = $logonTrigger.Delay
            start_when_available = $crawlSettings.StartWhenAvailable
            network_required = $crawlSettings.RunOnlyIfNetworkAvailable
            restart_count = $crawlSettings.RestartCount; restart_interval = $crawlSettings.RestartInterval
        }
        backup = [pscustomobject]@{
            name = $BackupTaskName; executable = $backupAction.Execute; arguments = $backupAction.Arguments
            day = $BackupDay; time = $backupAt.ToString('HH:mm')
            network_required = $backupSettings.RunOnlyIfNetworkAvailable
        }
    } | ConvertTo-Json -Depth 5
    return
}

# Register disabled, then enable only after both definitions have been installed.
Register-ScheduledTask -TaskName $CrawlTaskName -TaskPath $TaskFolder -Action $crawlAction `
    -Trigger $crawlTriggers -Settings $crawlSettings -Principal $principal -Force `
    -Description "Crawl đủ nguồn trong ngày; thử lại mỗi $RetryHours giờ và sau đăng nhập. Log: data\logs\" | Out-Null
Register-ScheduledTask -TaskName $BackupTaskName -TaskPath $TaskFolder -Action $backupAction `
    -Trigger $backupTrigger -Settings $backupSettings -Principal $principal -Force `
    -Description "Sao lưu data\game_trends.db vào data\backups\ (giữ 8 bản mới nhất)" | Out-Null
Enable-ScheduledTask -TaskName $CrawlTaskName -TaskPath $TaskFolder | Out-Null
Enable-ScheduledTask -TaskName $BackupTaskName -TaskPath $TaskFolder | Out-Null
Write-Host "Installed: $CrawlTaskName (daily at $CrawlTime and $($crawlAt.AddHours(12).ToString('HH:mm')); retry every $RetryHours hour(s), plus logon)"
Write-Host "Installed: $BackupTaskName ($BackupDay at $BackupTime)"

Write-Host ""
Write-Host "Chạy thử ngay:  Start-ScheduledTask -TaskPath '$TaskFolder' -TaskName '$CrawlTaskName'"
Write-Host "Xem log:        $(Join-Path $Root 'data\logs')"
