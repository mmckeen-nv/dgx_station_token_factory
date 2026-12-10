$ErrorActionPreference='Stop'
$k=switch($env:COMPUTERNAME){'__DGX_CFD_COMPUTER__'{'CFD'} '__DGX_AEC_COMPUTER__'{'AEC'} default {if ((Test-Path C:/AEC/cliff_house_FREECAD_MASTER.FCStd)){'AEC'}else{throw 'Unexpected guest'}}}
$path="C:/$k/brief.txt"
$text=[IO.File]::ReadAllText($path)
if(-not (Test-Path "$path.pre-native-cycles")){Copy-Item $path "$path.pre-native-cycles"}
if($k -eq 'AEC'){
$split=$text.IndexOf('The running FreeCAD window');if($split -lt 0){throw 'Tool reference missing'}
$text="Operate the original Cliff House in visible FreeCAD. From your native terminal run C:/AEC/current-cycle.cmd first. In a fresh work cycle open its supplied Cliff-House-working.FCStd copy in FreeCAD. If absent, copy C:/AEC/cliff_house_FREECAD_MASTER.FCStd there before beginning. Choose and build a substantial visible house design improvement of your own, show it on the live desktop, save a new FCStd inside that cycle folder, close and reopen the new file and measure the edited geometry using its units. Save your findings in this cycle folder. A cooldown response ends the current wake. The prior numbered jobs are closed; leave those files alone. Retain current work across wakes until verified. Keep the immutable source safe. Close previously completed documents after opening current work, preserving operator drafts. Use only the original house as the AEC project."+[Environment]::NewLine+[Environment]::NewLine+$text.Substring($split)
}else{
if($text -like 'Operate the current native cycle*'){
$text=$text.Substring($text.IndexOf('You operate the Airfoil CFD Lab'))
}
if($text -notlike 'Operate the current native cycle*'){
$text="Operate the current native cycle. Use the native Git Bash terminal commands bash /c/CFD/cfd-tools.sh cycle, bash /c/CFD/cfd-tools.sh solve <cfg>, and bash /c/CFD/cfd-tools.sh show <baseline> [candidate]. Use the exact work directory it returns for your geometry, source, run configurations, solver output and notes. Inspect current files before continuing. An empty cycle folder begins a fresh design. Old program closure and reports refer only to prior cycles. The demo continues. Show a real matched baseline as soon as you start, followed by the new candidate once measured. Conclude each cycle with one new tested section and its visible comparison, then wait for the cycle helper."+[Environment]::NewLine+[Environment]::NewLine+$text
$text=$text.Replace('Keep one distinct successor in development. When a long run is underway, use the last completed result to design and save the next section before the solver becomes available.','Use the active run to test your own distinct new section. During a solve inspect its actual residual history and baseline.')
}
}
if($k -eq 'CFD') {
    $text=$text.Replace('C:/CFD/cfd-python.cmd C:/CFD/check_mesh.py','bash /c/CFD/cfd-tools.sh python C:/CFD/check_mesh.py')
}
[IO.File]::WriteAllText($path,$text,[Text.UTF8Encoding]::new($false))
Get-ScheduledTask -TaskName "$k-NativeWindowLayout"|select TaskName,State
