<#
.SYNOPSIS
  Preview, install or manage the prepared Game Trend Analyzer background service.
.DESCRIPTION
  Preview and Status are read-only. Mutation requires an elevated PowerShell.
  Prepare the private Python/WinSW bundle first. Existing crawl and backup tasks
  are disabled only after the service has a verified, fresh worker heartbeat.
  Uninstall restores task states recorded before migration without overwriting
  definitions edited by somebody else after migration.
#>
[CmdletBinding(DefaultParameterSetName = 'Preview')]
param(
    [Parameter(ParameterSetName = 'Preview')][switch]$Preview,
    [Parameter(Mandatory, ParameterSetName = 'Install')][switch]$Install,
    [Parameter(Mandatory, ParameterSetName = 'Uninstall')][switch]$Uninstall,
    [Parameter(Mandatory, ParameterSetName = 'Start')][switch]$Start,
    [Parameter(Mandatory, ParameterSetName = 'Stop')][switch]$Stop,
    [Parameter(Mandatory, ParameterSetName = 'Status')][switch]$Status,
    [ValidateRange(5, 120)][int]$WaitSeconds = 60
)

$ErrorActionPreference = 'Stop'
$ServiceName = 'GameTrendAnalyzerWorker'
$Root = [IO.Path]::GetFullPath((Split-Path -Parent $PSScriptRoot)).TrimEnd('\', '/')
$ServiceDirectory = Join-Path $Root 'data/windows-service'
$WrapperPath = Join-Path $ServiceDirectory ($ServiceName + '.exe')
$WrapperSha256 = '224bc2a25e9a7897cd465fa77e1e042d8fe317e48ab45c6f8ae1f15452f8f99a'
$PlanPath = Join-Path $ServiceDirectory 'plan.json'
$MigrationPath = Join-Path $ServiceDirectory 'task-backup.json'
$TaskFolder = '\GameTrendAnalyzer\'
$TaskNames = @('GameTrendAnalyzer - Daily Crawl', 'GameTrendAnalyzer - Weekly DB Backup')

function Test-Administrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    return ([Security.Principal.WindowsPrincipal]$identity).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function ConvertTo-FullPath([string]$Path) {
    if ([string]::IsNullOrWhiteSpace($Path)) { throw 'An expected path is missing.' }
    return [IO.Path]::GetFullPath($Path).TrimEnd('\', '/')
}

function Test-SamePath([string]$Left, [string]$Right) {
    return [string]::Equals((ConvertTo-FullPath $Left), (ConvertTo-FullPath $Right), [StringComparison]::OrdinalIgnoreCase)
}

function Read-JsonFile([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $null }
    return Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
}

function Write-JsonFile([string]$Path, $Value) {
    $temporary = $Path + '.' + [guid]::NewGuid().ToString('N') + '.tmp'
    try {
        [IO.File]::WriteAllText($temporary, ($Value | ConvertTo-Json -Depth 12), [Text.UTF8Encoding]::new($false))
        Move-Item -LiteralPath $temporary -Destination $Path -Force
    } finally {
        if (Test-Path -LiteralPath $temporary) { Remove-Item -LiteralPath $temporary -Force }
    }
}

function Read-SafeXml([string]$Content) {
    $settings = [Xml.XmlReaderSettings]::new()
    $settings.DtdProcessing = [Xml.DtdProcessing]::Prohibit
    $settings.XmlResolver = $null
    $reader = [Xml.XmlReader]::Create([IO.StringReader]::new($Content), $settings)
    try {
        $document = [Xml.XmlDocument]::new()
        $document.XmlResolver = $null
        $document.Load($reader)
        return $document
    } finally { $reader.Dispose() }
}

function Get-PlanProblems($Plan) {
    $problems = [Collections.Generic.List[string]]::new()
    if ($null -eq $Plan) {
        $problems.Add('Prepared plan is missing. Run scripts/prepare_windows_service.py first.')
        return $problems.ToArray()
    }
    try {
        if (-not (Test-SamePath $Plan.root $Root)) { $problems.Add('Plan root does not match this checkout.') }
        if ($Plan.service_name -ne $ServiceName) { $problems.Add('Unexpected service name in plan.') }
        if ($Plan.ready -ne $true) { $problems.Add('Portable service runtime is not marked ready.') }
        $requirements = Join-Path $Root 'requirements.txt'
        if (-not (Test-Path -LiteralPath $requirements -PathType Leaf) -or
            $Plan.requirements_sha256 -ne (Get-FileHash -LiteralPath $requirements -Algorithm SHA256).Hash) {
            $problems.Add('Prepared package list differs from requirements.txt. Run preparation again.')
        }
        foreach ($entry in @(
            @('wrapper', $WrapperPath),
            @('python', (Join-Path $ServiceDirectory 'runtime/tools/python.exe')),
            @('configuration', (Join-Path $ServiceDirectory ($ServiceName + '.xml'))),
            @('worker_script', (Join-Path $Root 'scripts/background_worker.py')),
            @('state_path', (Join-Path $Root 'data/background-worker-state.json'))
        )) {
            if (-not (Test-SamePath $Plan.($entry[0]) $entry[1])) { $problems.Add('Unexpected ' + $entry[0] + ' path in plan.') }
        }
        $python = ConvertTo-FullPath $Plan.python
        if (-not $python.StartsWith($ServiceDirectory + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
            $problems.Add('Service Python must be inside the prepared private bundle.')
        }
        if ($python -match 'WindowsApps|\.venv\\') {
            $problems.Add('A virtual environment or Store-based Python is not supported by this service bundle.')
        }
        foreach ($name in @('wrapper', 'configuration', 'python', 'worker_script')) {
            if (-not (Test-Path -LiteralPath $Plan.$name -PathType Leaf)) { $problems.Add('Missing prepared file: ' + $name) }
        }
        if (Test-Path -LiteralPath $Plan.configuration -PathType Leaf) {
            $configuration = Read-SafeXml (Get-Content -LiteralPath $Plan.configuration -Raw -Encoding UTF8)
            if ($configuration.service.id -ne $ServiceName) { $problems.Add('WinSW configuration has an unexpected service id.') }
            # WinSW 2.x reads domain + user, not the newer username element.
            $account = $configuration.service.serviceaccount
            if ($configuration.SelectNodes('//serviceaccount').Count -ne 1 -or
                [string]$account.domain -ne 'NT AUTHORITY' -or [string]$account.user -ne 'LocalService') {
                $problems.Add('WinSW must run under the LocalService account.')
            }
            if (-not (Test-SamePath $configuration.service.executable $Plan.python) -or
                -not (Test-SamePath $configuration.service.stopexecutable $Plan.python) -or
                -not (Test-SamePath $configuration.service.workingdirectory $Root)) {
                $problems.Add('WinSW executable or working directory differs from the prepared plan.')
            }
            $quotedWorker = [char]34 + [string]$Plan.worker_script + [char]34
            if ($configuration.SelectNodes('//startargument | //stopargument | //argument | //arguments').Count -or
                [string]$configuration.service.startarguments -cne ('-I -B -u -X utf8 ' + $quotedWorker + ' run') -or
                [string]$configuration.service.stoparguments -cne ('-I -B -X utf8 ' + $quotedWorker + ' stop')) {
                $problems.Add('WinSW start/stop arguments differ from the expected worker commands.')
            }
        }
    } catch { $problems.Add('Invalid prepared plan/configuration: ' + $_.Exception.Message) }
    return $problems.ToArray()
}

function Get-ServiceRecord {
    return Get-CimInstance -ClassName Win32_Service -Filter ("Name='" + $ServiceName + "'") -ErrorAction Stop
}

function Assert-OwnedService($Service) {
    if ($null -eq $Service) { throw 'The background service is not installed.' }
    $image = ([string]$Service.PathName).Trim().Trim([char]34)
    if (-not (Test-SamePath $image $WrapperPath)) {
        throw 'A service with this name points to a different executable; no changes were made.'
    }
}

function Assert-LocalService($Service) {
    Assert-OwnedService $Service
    if ($Service.StartName -notin @('NT AUTHORITY\LocalService', 'NT AUTHORITY\LOCAL SERVICE')) {
        throw 'Windows did not register the expected LocalService account.'
    }
}

function Invoke-ServiceControl([string]$Action) {
    $arguments = @($Action, $ServiceName)
    if ($Action -eq 'sidtype') { $arguments += 'unrestricted' }
    & (Join-Path $env:SystemRoot 'System32/sc.exe') @arguments | Out-Null
    if ($LASTEXITCODE -ne 0) { throw ('Service control ' + $Action + ' failed with code ' + $LASTEXITCODE + '.') }
}

function Invoke-Wrapper($Plan, [string]$Command) {
    & $Plan.wrapper $Command
    if ($LASTEXITCODE -ne 0) { throw ('WinSW ' + $Command + ' failed with exit code ' + $LASTEXITCODE + '.') }
}

function Get-TaskSnapshot {
    $snapshot = @()
    foreach ($name in $TaskNames) {
        $task = Get-ScheduledTask -TaskPath $TaskFolder -TaskName $name -ErrorAction SilentlyContinue
        if ($null -eq $task) {
            $snapshot += [pscustomobject]@{ name = $name; present = $false; enabled = $false; xml = $null }
        } else {
            $xml = Export-ScheduledTask -TaskPath $TaskFolder -TaskName $name
            $snapshot += [pscustomobject]@{ name = $name; present = $true; enabled = [bool]$task.Settings.Enabled; xml = [string]$xml }
        }
    }
    return $snapshot
}

function Get-TaskDefinition([string]$Content) {
    $document = Read-SafeXml $Content
    foreach ($node in @($document.SelectNodes("//*[local-name()='Settings']/*[local-name()='Enabled']"))) {
        $node.ParentNode.RemoveChild($node) | Out-Null
    }
    return $document.OuterXml
}

function Restore-TaskSnapshot($Tasks) {
    $conflicts = @()
    foreach ($saved in @($Tasks)) {
        if (-not $saved.present) { continue }
        try {
            $task = Get-ScheduledTask -TaskPath $TaskFolder -TaskName $saved.name -ErrorAction SilentlyContinue
            if ($null -eq $task) {
                Register-ScheduledTask -TaskPath $TaskFolder -TaskName $saved.name -Xml $saved.xml | Out-Null
            } else {
                $currentXml = Export-ScheduledTask -TaskPath $TaskFolder -TaskName $saved.name
                if ((Get-TaskDefinition $currentXml) -cne (Get-TaskDefinition $saved.xml)) {
                    throw 'Task was edited after migration and was left unchanged.'
                }
                if ([bool]$task.Settings.Enabled -eq $saved.enabled) { continue }
            }
            if ($saved.enabled) { Enable-ScheduledTask -TaskPath $TaskFolder -TaskName $saved.name | Out-Null }
            else { Disable-ScheduledTask -TaskPath $TaskFolder -TaskName $saved.name | Out-Null }
        } catch {
            $conflicts += $saved.name
            Write-Warning ($saved.name + ': ' + $_.Exception.Message)
        }
    }
    return $conflicts
}

function Get-ServiceSid {
    # The service SID is deterministic even after this service was removed.
    $output = & (Join-Path $env:SystemRoot 'System32/sc.exe') showsid $ServiceName
    if ($LASTEXITCODE -ne 0 -or ($output -join ' ') -notmatch 'S-1-5-80-\d+-\d+-\d+-\d+-\d+') {
        throw 'Windows could not resolve the per-service SID.'
    }
    return [Security.Principal.SecurityIdentifier]::new($Matches[0])
}

function Get-ServiceAccessRules {
    $sid = Get-ServiceSid
    $data = Join-Path $Root 'data'
    $tree = 'ContainerInherit, ObjectInherit'
    $noChanges = 'Write, Delete, DeleteSubdirectoriesAndFiles, ChangePermissions, TakeOwnership'
    # Deny writes even where the volume grants Modify to Authenticated Users.
    # Data files need SQLite journals, locks and atomic replacement. Do not
    # propagate their grant into the runtime, wrapper, XML or recovery file.
    foreach ($entry in @(
        @($ServiceDirectory, $noChanges, $tree, 'None', 'Deny'),
        @((Join-Path $Root 'app'), $noChanges, $tree, 'None', 'Deny'),
        @((Join-Path $Root 'scripts'), $noChanges, $tree, 'None', 'Deny'),
        @($Root, 'ReadAndExecute', $tree, 'None', 'Allow'),
        @($data, 'Modify', 'ObjectInherit', 'NoPropagateInherit', 'Allow'),
        @((Join-Path $data 'logs'), 'Modify', $tree, 'None', 'Allow'),
        @((Join-Path $data 'backups'), 'Modify', $tree, 'None', 'Allow'),
        @((Join-Path $data 'opportunities'), 'Modify', $tree, 'None', 'Allow')
    )) {
        $rule = [Security.AccessControl.FileSystemAccessRule]::new($sid,
            [Security.AccessControl.FileSystemRights]$entry[1], [Security.AccessControl.InheritanceFlags]$entry[2],
            [Security.AccessControl.PropagationFlags]$entry[3], [Security.AccessControl.AccessControlType]$entry[4])
        [pscustomobject]@{ path = $entry[0]; rule = $rule }
    }
}

function Add-ServiceAccess($Migration) {
    foreach ($entry in Get-ServiceAccessRules) {
        $path = $entry.path
        $rule = $entry.rule
        [IO.Directory]::CreateDirectory($path) | Out-Null
        $acl = Get-Acl -LiteralPath $path
        $existing = @($acl.GetAccessRules($true, $false, [Security.Principal.SecurityIdentifier]) | Where-Object {
            $_.IdentityReference.Value -eq $rule.IdentityReference.Value -and $_.AccessControlType -eq $rule.AccessControlType
        })
        if ($existing.Count) {
            if ($existing.Count -eq 1 -and $existing[0].FileSystemRights -eq $rule.FileSystemRights -and
                $existing[0].InheritanceFlags -eq $rule.InheritanceFlags -and $existing[0].PropagationFlags -eq $rule.PropagationFlags) { continue }
            throw ('An existing explicit service access rule differs at ' + $path + '. Review it before installation.')
        }
        $Migration.acl_grants = @($Migration.acl_grants) + @($path)
        Write-JsonFile $MigrationPath $Migration
        $acl.AddAccessRule($rule) | Out-Null
        Set-Acl -LiteralPath $path -AclObject $acl
    }
}

function Remove-ServiceAccess($Migration) {
    if (-not $Migration.acl_grants.Count) { return }
    # Reconstruct only our own exact rules, never accept an arbitrary SID or
    # path from a persisted file. Remove write grants before the deny rules.
    $entries = @(Get-ServiceAccessRules)
    [array]::Reverse($entries)
    foreach ($entry in $entries) {
        if ($entry.path -notin $Migration.acl_grants -or -not (Test-Path -LiteralPath $entry.path)) { continue }
        $acl = Get-Acl -LiteralPath $entry.path
        $acl.RemoveAccessRuleSpecific($entry.rule)
        Set-Acl -LiteralPath $entry.path -AclObject $acl
    }
}

function Test-FreshHeartbeat($Plan, [datetime]$Since, $Service) {
    try {
        $state = Read-JsonFile $Plan.state_path
        if ($null -eq $state -or $state.mode -ne 'background-worker' -or $state.state -notin @('running', 'idle') -or
            -not (Test-SamePath $state.root $Root)) { return $false }
        $started = [datetime]$state.started_at
        $updated = [datetime]$state.updated_at
        if ($started -lt $Since.AddSeconds(-1) -or $updated -lt (Get-Date).AddSeconds(-30) -or $updated -gt (Get-Date).AddSeconds(5)) {
            return $false
        }
        $workerProcess = Get-CimInstance -ClassName Win32_Process -Filter ('ProcessId=' + [int]$state.pid) -ErrorAction SilentlyContinue
        return ($null -ne $workerProcess -and $workerProcess.ParentProcessId -eq $Service.ProcessId -and
                (Test-SamePath $workerProcess.ExecutablePath $Plan.python) -and
                ([string]$workerProcess.CommandLine).Contains([string]$Plan.worker_script))
    } catch { return $false }
}

function Wait-ServiceState([string]$Wanted, [int]$Seconds = 120) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    do {
        $service = Get-ServiceRecord
        if ($null -ne $service -and $service.State -eq $Wanted) { return $service }
        Start-Sleep -Milliseconds 500
    } while ((Get-Date) -lt $deadline)
    throw ('Service did not reach ' + $Wanted + ' within ' + $Seconds + ' seconds.')
}

function Start-VerifiedService($Plan) {
    $service = Get-ServiceRecord
    Assert-LocalService $service
    if ($service.State -eq 'Running') { throw 'Service is already running; inspect -Status instead of starting another worker.' }
    $started = Get-Date
    Invoke-Wrapper $Plan 'start'
    $deadline = (Get-Date).AddSeconds($WaitSeconds)
    do {
        $service = Get-ServiceRecord
        if ($null -ne $service -and $service.State -eq 'Running') {
            Assert-LocalService $service
            if (Test-FreshHeartbeat $Plan $started $service) { return }
        }
        Start-Sleep -Milliseconds 500
    } while ((Get-Date) -lt $deadline)
    throw 'Service did not produce a fresh verified worker heartbeat. Legacy tasks have not been disabled.'
}

function Stop-OwnedService {
    $service = Get-ServiceRecord
    Assert-OwnedService $service
    if ($service.State -ne 'Stopped') {
        if ($service.State -ne 'Stop Pending') { Invoke-ServiceControl 'stop' }
        Wait-ServiceState 'Stopped' 125 | Out-Null
    }
}

function Read-Migration {
    $migration = Read-JsonFile $MigrationPath
    if ($null -eq $migration -or $migration.version -ne 2 -or -not (Test-SamePath $migration.root $Root) -or
        $migration.service_name -ne $ServiceName -or $migration.tasks.Count -ne $TaskNames.Count -or
        @($TaskNames | Where-Object { $_ -notin $migration.tasks.name }).Count) {
        throw 'Migration recovery state is missing or belongs to a different checkout.'
    }
    return $migration
}

function Undo-Migration($Migration) {
    $failures = @()
    try {
        if (Get-ServiceRecord) {
            Stop-OwnedService
            Invoke-ServiceControl 'delete'
        }
    } catch { $failures += $_.Exception.Message }
    # A failure during registration, shutdown, or ACL cleanup must not leave
    # both previously enabled fallback tasks disabled. Allow retry after delete.
    $serviceRemoved = -not $failures.Count
    if ($Migration.tasks_touched) {
        $conflicts = @(Restore-TaskSnapshot $Migration.tasks)
        if ($conflicts.Count) { $failures += 'Check legacy tasks: ' + ($conflicts -join ', ') }
        else { $Migration.tasks_touched = $false }
    }
    if ($serviceRemoved) {
        try { Remove-ServiceAccess $Migration } catch { $failures += $_.Exception.Message }
    }
    if (-not $failures.Count) {
        $Migration.installed = $false
        $Migration | Add-Member -NotePropertyName removed_at -NotePropertyValue (Get-Date).ToString('s') -Force
    }
    Write-JsonFile $MigrationPath $Migration
    if ($failures.Count) { throw (($failures -join ' ') + ' Retry -Uninstall after resolving the issue. Recovery file: ' + $MigrationPath) }
}

$plan = $null
$planReadError = $null
try { $plan = Read-JsonFile $PlanPath } catch { $planReadError = $_.Exception.Message }
$problems = @(Get-PlanProblems $plan)
if ($planReadError) { $problems += 'Plan JSON cannot be read: ' + $planReadError }
$service = Get-ServiceRecord

if ($PSCmdlet.ParameterSetName -in @('Preview', 'Status')) {
    $tasks = @()
    foreach ($name in $TaskNames) {
        $task = Get-ScheduledTask -TaskPath $TaskFolder -TaskName $name -ErrorAction SilentlyContinue
        $tasks += [pscustomobject]@{ name = $name; present = $null -ne $task;
            enabled = if ($task) { [bool]$task.Settings.Enabled } else { $null };
            state = if ($task) { [string]$task.State } else { $null } }
    }
    $heartbeat = $null
    try { $heartbeat = Read-JsonFile (Join-Path $Root 'data/background-worker-state.json') } catch {}
    [pscustomobject]@{ root = $Root; service_name = $ServiceName; mode = $PSCmdlet.ParameterSetName;
        admin_available = Test-Administrator; runtime_ready = $problems.Count -eq 0;
        plan_path = $PlanPath; plan = $plan; problems = @($problems);
        service = if ($service) { [pscustomobject]@{ state = $service.State; executable = $service.PathName; account = $service.StartName } } else { $null };
        worker = $heartbeat; legacy_tasks = @($tasks) } | ConvertTo-Json -Depth 10
    return
}

if (($Install -or $Start) -and $problems.Count) { throw ('Service preparation is incomplete: ' + ($problems -join ' ')) }
if (($Install -or $Start) -and (Get-FileHash -LiteralPath $WrapperPath -Algorithm SHA256).Hash -ne $WrapperSha256) {
    throw 'WinSW checksum mismatch. Run preparation again before installing or starting.'
}
if (-not (Test-Administrator)) { throw 'Administrator is required. Open PowerShell as Administrator and run this command again; no system changes were made.' }

if ($Install) {
    if ($service) { throw 'A service with this name is already installed. Use -Status/-Start, or uninstall it before preparing a replacement.' }
    if ((Test-Path -LiteralPath $MigrationPath) -and -not (Read-Migration).removed_at) {
        throw 'Unfinished migration. Use -Uninstall to recover the saved tasks before installing again.'
    }
    $migration = [pscustomobject]@{ version = 2; root = $Root; service_name = $ServiceName;
        created_at = (Get-Date).ToString('s'); installed = $false; tasks_touched = $false;
        tasks = @(Get-TaskSnapshot); acl_grants = @() }
    Write-JsonFile $MigrationPath $migration
    try {
        Invoke-Wrapper $plan 'install'
        Assert-LocalService (Get-ServiceRecord)
        Invoke-ServiceControl 'sidtype'
        Add-ServiceAccess $migration
        Start-VerifiedService $plan
        $migration.tasks_touched = $true
        Write-JsonFile $MigrationPath $migration
        foreach ($saved in $migration.tasks) {
            if ($saved.present -and $saved.enabled) { Disable-ScheduledTask -TaskPath $TaskFolder -TaskName $saved.name | Out-Null }
        }
        $migration.installed = $true
        Write-JsonFile $MigrationPath $migration
        Write-Output 'Background service is running with a verified heartbeat. Legacy scheduled tasks were paused; their definitions and original states were saved.'
    } catch {
        $failure = $_
        try { Undo-Migration $migration }
        catch { Write-Warning ('Automatic rollback needs attention: ' + $_.Exception.Message) }
        throw $failure
    }
    return
}

if ($Start) { Start-VerifiedService $plan; Write-Output 'Background service started and produced a verified heartbeat.'; return }
if ($Stop) { Stop-OwnedService; Write-Output 'Background service stopped. Legacy task migration remains unchanged.'; return }
if ($Uninstall) {
    if ($service) { Assert-OwnedService $service }
    $migration = Read-Migration
    if ($migration.removed_at) { throw 'This migration was already removed.' }
    Undo-Migration $migration
    Write-Output 'Background service removed. Original scheduled-task states were restored; data and prepared runtime were retained.'
}
