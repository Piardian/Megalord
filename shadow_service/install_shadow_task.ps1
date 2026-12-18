$TaskName = "Megalord_Phase3_30_70_Shadow"
$PythonExe = (Get-Command python).Source
$ScriptPath = "c:\Users\piard\Desktop\MegalordProject\shadow_service\run_shadow_service.py"

$Action = New-ScheduledTaskAction -Execute $PythonExe -Argument "`"$ScriptPath`"" -WorkingDirectory "c:\Users\piard\Desktop\MegalordProject"
$TriggerLogon = New-ScheduledTaskTrigger -AtLogOn
$TriggerHourly = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Hours 1)
$Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -RestartCount 5 -RestartInterval (New-TimeSpan -Minutes 5) -Hidden

Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger @($TriggerLogon, $TriggerHourly) -Settings $Settings -Force | Out-Null
Write-Host "REGISTERED: $TaskName"
