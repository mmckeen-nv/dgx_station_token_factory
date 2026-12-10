# A single native Desktop loop is submitted via the standard CFD worker's interactive session.
$ErrorActionPreference='Stop'
if($env:COMPUTERNAME -ne '__DGX_CFD_COMPUTER__' -or $env:USERNAME -ne '__DGX_CFD_USER__'){throw 'Wrong desktop'}
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes,System.Windows.Forms
$proof=Join-Path $env:LOCALAPPDATA 'hermes\cfd-loop-submitted.json'
if(Test-Path $proof){throw 'CFD loop already submitted; inspect the current native session before retrying'}
$p=Get-Process -Name 'Hermes Agent'|Where-Object MainWindowHandle -ne 0|Select-Object -First 1
$w=[Windows.Automation.AutomationElement]::FromHandle($p.MainWindowHandle)
function FindNamed($label){$w.FindFirst([Windows.Automation.TreeScope]::Descendants,[Windows.Automation.PropertyCondition]::new([Windows.Automation.AutomationElement]::NameProperty,$label))}
if(!(FindNamed 'Backend ready')){throw 'Desktop backend is not ready'}
$composer=FindNamed 'Message'
if(!$composer -or $composer.Current.ControlType -ne [Windows.Automation.ControlType]::Edit){throw 'No composer in current window'}
$value=$null
if($composer.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern,[ref]$value) -and $value.Current.Value -notin '','Start with a goal','What should we tackle?'){throw 'Worker has a draft'}
$message=(Get-Content C:\CFD\loop.txt -Raw).Trim()
$ws=New-Object -ComObject WScript.Shell
if(!$ws.AppActivate($p.Id)){throw 'Could not activate Hermes Desktop'}
$composer.SetFocus()
[Windows.Forms.SendKeys]::SendWait($message)
Start-Sleep -Milliseconds 350
$button=FindNamed 'Send'
if($button -and $button.Current.IsEnabled){$button.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()}
else{[Windows.Forms.SendKeys]::SendWait('{ENTER}')}
@{requestedAt=[DateTime]::UtcNow.ToString('o');pid=$p.Id}|ConvertTo-Json|Set-Content $proof
