<#
Quita Tlacuache de esta computadora: su tarea de arranque y su Linux, con todo lo que hay dentro (entregas y sesión de Claude).
No toca WSL ni tus otros Linux. Quítala también del panel, en Ajustes > Computadoras.   -Si: no pregunta.
#>
param([switch]$Si)
$env:WSL_UTF8 = '1'
$Nombre = 'Tlacuache'
if (-not $Si -and (Read-Host 'Se borra el Linux «Tlacuache» con sus entregas y su sesión de Claude. ¿Seguir? [s/N]') -notmatch '^[sS]') { exit 0 }
if (Get-ScheduledTask -TaskName $Nombre -ErrorAction SilentlyContinue) {
    Stop-ScheduledTask -TaskName $Nombre -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $Nombre -Confirm:$false
}
Remove-Item (Join-Path ([Environment]::GetFolderPath('Startup')) "$Nombre.lnk") -ErrorAction SilentlyContinue
if ((@(wsl.exe --list --quiet) | ForEach-Object { $_.Trim() }) -contains $Nombre) {
    wsl.exe --terminate $Nombre | Out-Null
    wsl.exe --unregister $Nombre
    if ($LASTEXITCODE -ne 0) { Write-Host 'No se pudo borrar el Linux. Reinicia y repite.' -ForegroundColor Red; exit 1 }
}
Write-Host 'Listo. Quítala también del panel, en Ajustes > Computadoras.' -ForegroundColor Green
exit 0
