# Run once from the project folder. The bot then checks the mailbox every 5 minutes.
$action   = New-ScheduledTaskAction -Execute "$PSScriptRoot\run_daily.bat" -WorkingDirectory $PSScriptRoot
$trigger  = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 5)
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName "PRAMAAN Daily Reconciliation" -Action $action -Trigger $trigger -Settings $settings -Force
