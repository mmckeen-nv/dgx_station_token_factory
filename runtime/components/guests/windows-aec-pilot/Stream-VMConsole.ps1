# Capture Hyper-V's actual display surface without a second guest login.
param([string]$VmName='__DGX_AEC_VM__')
$ErrorActionPreference='Stop'
$ProgressPreference='SilentlyContinue'
Add-Type -AssemblyName System.Drawing
$vm=Get-VM -Name $VmName
$ns='root\virtualization\v2'
$svc=Get-CimInstance -Namespace $ns -Class Msvm_VirtualSystemManagementService
$dir=Join-Path $PSScriptRoot 'live'
New-Item -ItemType Directory -Force $dir | Out-Null
$dst=Join-Path $dir 'desktop.jpg'
$tmp=Join-Path $dir "console-$PID.jpg"
$pixel=[Drawing.Imaging.PixelFormat]::Format16bppRgb565
while($true){
    $cycle=[Diagnostics.Stopwatch]::StartNew()
    try{
        $head=Get-CimInstance -Namespace $ns -Class Msvm_VideoHead -Filter "SystemName='$($vm.Id)'"
        $w=[uint16]$head.CurrentHorizontalResolution
        $h=[uint16]$head.CurrentVerticalResolution
        if(!$w -or !$h -or $w -gt 4096 -or $h -gt 2160){throw 'Console unavailable'}
        $setting=Get-CimInstance -Namespace $ns -Class Msvm_VirtualSystemSettingData -Filter "VirtualSystemIdentifier='$($vm.Id)' AND VirtualSystemType='Microsoft:Hyper-V:System:Realized'"
        $r=Invoke-CimMethod -CimInstance $svc -MethodName GetVirtualSystemThumbnailImage -Arguments @{TargetSystem=$setting;WidthPixels=$w;HeightPixels=$h}
        [byte[]]$pixels=$r.ImageData
        # CIM returns a length-prefixed RGB565 DIB. Windows aligns its rows to four bytes.
        $stride=[int]([Math]::Ceiling($w*2/4.0)*4)
        $size=$stride*$h
        if($r.ReturnValue -ne 0 -or $pixels.Length -ne 4+$size){throw 'Invalid console image'}
        $bmp=New-Object Drawing.Bitmap([int]$w,[int]$h,$pixel)
        try{
            $rect=New-Object Drawing.Rectangle(0,0,[int]$w,[int]$h)
            $lock=$bmp.LockBits($rect,[Drawing.Imaging.ImageLockMode]::WriteOnly,$pixel)
            try{[Runtime.InteropServices.Marshal]::Copy($pixels,4,$lock.Scan0,$size)}finally{$bmp.UnlockBits($lock)}
            $bmp.Save($tmp,[Drawing.Imaging.ImageFormat]::Jpeg)
        }finally{$bmp.Dispose()}
        if([IO.File]::Exists($dst)){[IO.File]::Replace($tmp,$dst,"$dst.previous"); [IO.File]::Delete("$dst.previous")}else{[IO.File]::Move($tmp,$dst)}
    }catch{
        $_.Exception.Message | Set-Content (Join-Path $dir 'console-error.txt')
    }
    Start-Sleep -Milliseconds ([int][Math]::Max(100,10000-$cycle.ElapsedMilliseconds))
}
