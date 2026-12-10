# Capture only the Windows-01 factory dashboard window. No changes to foreground focus.
param([switch]$FloorOnly)
$ErrorActionPreference='Stop'
$state='C:/Swarm/state'
$instance=Get-Content "$state/instance.json" -Raw|ConvertFrom-Json
if($instance.id -ne 'windows-01'){throw 'This tool belongs to Windows-01.'}
$edge=@(Get-Process msedge -ErrorAction SilentlyContinue|Where-Object {$_.MainWindowHandle -ne 0 -and $_.MainWindowTitle -match 'Factory Planning'})
if($edge.Count -ne 1){throw 'Open the Factory Planning dashboard in the guest Edge window and retry.'}
Add-Type -AssemblyName System.Drawing
Add-Type @'
using System;
using System.Runtime.InteropServices;
public static class FactoryWindow {
 [StructLayout(LayoutKind.Sequential)] public struct Rect {public int left,top,right,bottom;}
 [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out Rect r);
 [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);
 [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
 [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)] public static extern bool MoveFileEx(string from,string to,uint flags);
}
'@
[void][FactoryWindow]::SetProcessDPIAware()
$hwnd=$edge[0].MainWindowHandle
$rc=New-Object FactoryWindow+Rect
if(![FactoryWindow]::GetWindowRect($hwnd,[ref]$rc)){throw 'Window dimensions unavailable'}
$width=$rc.right-$rc.left; $height=$rc.bottom-$rc.top
if($width -lt 100 -or $height -lt 100 -or $width -gt 8192 -or $height -gt 8192){throw 'Factory window is minimized or outside capture bounds'}
$full=New-Object Drawing.Bitmap $width,$height
try{
 $g=[Drawing.Graphics]::FromImage($full)
 try{$dc=$g.GetHdc();try{$ok=[FactoryWindow]::PrintWindow($hwnd,$dc,2)}finally{$g.ReleaseHdc($dc)}}finally{$g.Dispose()}
 if(!$ok){throw 'Factory window capture failed'}
 $samples=@($(foreach($i in 1..12){foreach($j in 1..8){$full.GetPixel([int]($width*$i/13),[int]($height*$j/9)).ToArgb()}})|Sort-Object -Unique)
 if($samples.Count -lt 5){throw 'Factory window capture is blank'}
 $sourceRect=New-Object Drawing.Rectangle 0,0,$width,$height
 $name='factory-window'
 if($FloorOnly){
  # Capture the map only from the wide factory kiosk. Verify the canvas's actual
  # #e3e6da ground pixels before uploading. Other tabs or scrolled-away canvases fail closed.
  if($width -lt 1400 -or $width/$height -lt 1.65 -or $width/$height -gt 2.1){throw 'Factory vision expects the maximized widescreen native dashboard.'}
  $left=[int]($width*.022);$top=[int]($height*.466)
  $right=[int]($width*.61);$bottom=[int]($height*.86)
  $ground=0
  for($i=1;$i -le 32;$i++){for($j=1;$j -le 16;$j++){
    $px=[int]($left+($right-$left)*$i/33);$py=[int]($top+($bottom-$top)*$j/17)
    $color=$full.GetPixel($px,$py)
    if([Math]::Abs([int]$color.R-227) -le 3 -and [Math]::Abs([int]$color.G-230) -le 3 -and [Math]::Abs([int]$color.B-218) -le 3){$ground++}
  }}
  if($ground -lt 60){throw 'Expected map ground is not visible. Select Campus and Accepted floor, scroll to the map, then retry.'}
  $sourceRect=New-Object Drawing.Rectangle $left,$top,($right-$left),($bottom-$top)
  $name='factory-campus-crop'
 }
 $widthLimit=if($FloorOnly){1000}else{1440}
 $scaledWidth=[Math]::Min($widthLimit,$sourceRect.Width);$scaledHeight=[int]($sourceRect.Height*$scaledWidth/$sourceRect.Width)
 $small=New-Object Drawing.Bitmap $scaledWidth,$scaledHeight
 try{$g=[Drawing.Graphics]::FromImage($small);try{$g.InterpolationMode='HighQualityBicubic';$targetRect=New-Object Drawing.Rectangle 0,0,$scaledWidth,$scaledHeight;$g.DrawImage($full,$targetRect,$sourceRect,[Drawing.GraphicsUnit]::Pixel)}finally{$g.Dispose()}
 $dst="$state/$name.jpg";$tmp="$state/$name.$PID.jpg"
 $small.Save($tmp,[Drawing.Imaging.ImageFormat]::Jpeg)
 if(![FactoryWindow]::MoveFileEx($tmp,$dst,9)){throw 'Could not atomically update the latest screenshot'}
 }finally{$small.Dispose()}
 @{file=$dst;width=$scaledWidth;height=$scaledHeight;source='Windows PrintWindow on the native factory Edge window';captured_utc=[DateTime]::UtcNow.ToString('o')}|ConvertTo-Json -Compress
}finally{$full.Dispose()}
