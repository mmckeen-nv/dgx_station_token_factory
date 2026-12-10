# Authenticate with both host-held roles, request a real rectangle, and leave the guest untouched.
[CmdletBinding()]
param([ValidateRange(0,8)][int]$MotionSeconds = 0)
$ErrorActionPreference = 'Stop'
Add-Type -TypeDefinition @'
using System;
using System.IO;
using System.Net.Sockets;
using System.Linq;
using System.Security.Cryptography;
using System.Text;

public static class AecRfbProbe
{
    private static byte[] Read(Stream s, int size)
    {
        byte[] data = new byte[size];
        for (int pos = 0; pos < size; )
        {
            int count = s.Read(data,pos,size-pos);
            if (count <= 0) throw new EndOfStreamException();
            pos += count;
        }
        return data;
    }
    private static void Write(Stream s, byte[] data) { s.Write(data,0,data.Length); }
    private static int U16(byte[] b, int offset) { return (b[offset]<<8) | b[offset+1]; }
    private static int U32(byte[] b, int offset)
    {
        return (b[offset]<<24) | (b[offset+1]<<16) | (b[offset+2]<<8) | b[offset+3];
    }
    public static string Run(string password, int seconds)
    {
        using(var tcp = new TcpClient("__DGX_AEC_ADDRESS__",5900))
        {
            tcp.ReceiveTimeout = 7000;
            tcp.SendTimeout = 7000;
            tcp.NoDelay = true;
            Stream s = tcp.GetStream();
            string banner = Encoding.ASCII.GetString(Read(s,12));
            if (banner != "RFB 003.008\n") throw new IOException("Unexpected RFB banner: " + banner);
            Write(s,Encoding.ASCII.GetBytes(banner));
            byte[] types = Read(s,Read(s,1)[0]);
            if (!types.Contains((byte)2) || types.Contains((byte)1)) throw new IOException("Unexpected RFB security types");
            Write(s,new byte[]{2});
            byte[] challenge = Read(s,16);
            byte[] key = Encoding.ASCII.GetBytes(password);
            if (key.Length != 8) throw new IOException("Unexpected password length");
            for (int i=0;i<key.Length;i++)
            {
                int reversed = 0;
                for (int bit=0;bit<8;bit++) reversed = reversed*2 + ((key[i]>>bit)&1);
                key[i] = (byte)reversed;
            }
            using (var des = DES.Create())
            {
                des.Mode=CipherMode.ECB;
                des.Padding=PaddingMode.None;
                des.Key=key;
                using(var cipher=des.CreateEncryptor()) Write(s,cipher.TransformFinalBlock(challenge,0,16));
            }
            if (U32(Read(s,4),0)!=0) throw new IOException("RFB authentication rejected");
            Write(s,new byte[]{1});
            byte[] init = Read(s,24);
            int nameBytes = U32(init,20);
            if (nameBytes < 0 || nameBytes > 8192) throw new IOException("Invalid desktop name");
            string name = Encoding.UTF8.GetString(Read(s,nameBytes));
            int width = U16(init,0), height = U16(init,2), bpp = init[4] / 8;
            if (width<1 || height<1 || bpp<1 || bpp>4) throw new IOException("Invalid framebuffer size");
            // Use an explicit little-endian RGB layout so optical measurements can compare native pixels.
            Write(s,new byte[]{0,0,0,0,32,24,0,1,0,255,0,255,0,255,16,8,0,0,0,0});
            bpp=4;
            Write(s,new byte[]{2,0,0,1,0,0,0,0});
            byte[] request = new byte[]{3,0,0,0,0,0,(byte)(width>>8),(byte)width,(byte)(height>>8),(byte)height};
            byte[] frame = new byte[checked(width*height*bpp)];
            var positions = new System.Collections.Generic.HashSet<int>[seconds];
            for(int i=0;i<seconds;i++)positions[i]=new System.Collections.Generic.HashSet<int>();
            var watch = new System.Diagnostics.Stopwatch();
            int updates=0;
            do
            {
                Write(s,request);
                request[1]=1;
                for (;;)
                {
                    byte message=Read(s,1)[0];
                    if(message==0) break;
                    if(message==2)continue; // Bell
                    if(message==3) // ServerCutText
                    {
                        byte[] head=Read(s,7);
                        int length=U32(head,3);
                        if(length<0 || length>1048576)throw new IOException("Invalid clipboard length");
                        Read(s,length);
                        continue;
                    }
                    throw new IOException("Unexpected server message");
                }
                int count=U16(Read(s,3),1);
                int pixelsRead=0;
                for(int i=0;i<count;i++)
                {
                    byte[] rect=Read(s,12);
                    int x=U16(rect,0),y=U16(rect,2),rw=U16(rect,4),rh=U16(rect,6);
                    if(U32(rect,8)!=0 || rw<1 || rh<1 || x+rw>width || y+rh>height) throw new IOException("Invalid raw rectangle");
                    byte[] pixels=Read(s,checked(rw*rh*bpp));
                    for(int row=0;row<rh;row++)Buffer.BlockCopy(pixels,row*rw*bpp,frame,((y+row)*width+x)*bpp,rw*bpp);
                    pixelsRead+=rw*rh;
                }
                if(!watch.IsRunning)
                {
                    if(pixelsRead==0) throw new IOException("First update has no pixels");
                    if(seconds==0) return String.Format("{0}, {1}, {2}x{3}, received {4} pixels", banner.Trim(),name,width,height,pixelsRead);
                    watch.Start();
                }
                int bucket=(int)watch.Elapsed.TotalSeconds;
                if(bucket>=seconds)break;
                updates++;
                int patch=(102*width+405)*4;
                bool magenta=frame[patch]>190 && frame[patch+1]<60 && frame[patch+2]>190;
                bool green=frame[patch]<60 && frame[patch+1]>190 && frame[patch+2]<60;
                if(magenta || green)
                {
                    for(int x=16;x<=329;x++)
                    {
                        int p=(128*width+x)*4;
                        if(frame[p]>190 && frame[p+1]>115 && frame[p+2]<70) { positions[bucket].Add(x);break; }
                    }
                }
            }while(true);
            return String.Format("{0}x{1}, {2} updates over {3:F2}s, unique moving positions per second [{4}]", width,height,updates,watch.Elapsed.TotalSeconds,
                String.Join(",",positions.Select(set=>set.Count.ToString()).ToArray()));
        }
    }
}
'@
if ($MotionSeconds) {
    & (Join-Path $PSScriptRoot 'Start-GuestMotionCheck.ps1') | Out-Null
    $password=[IO.File]::ReadAllText((Join-Path $PSScriptRoot 'private\vnc-view')).Trim()
    [AecRfbProbe]::Run($password,$MotionSeconds)
    return
}
foreach ($role in 'view','control') {
    $password=[IO.File]::ReadAllText((Join-Path $PSScriptRoot "private\vnc-$role")).Trim()
    [pscustomobject]@{Role=$role;Session=[AecRfbProbe]::Run($password,0)}
}
