# Retain the original pilot installation entry point for the noVNC console.
[CmdletBinding()]
param([string]$NoVncPath)
& (Join-Path $PSScriptRoot 'Install-VncConsole.ps1') @PSBoundParameters
