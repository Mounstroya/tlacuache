<#
Instala Tlacuache en Windows como relevo de un panel que ya tienes en otra computadora. Se puede repetir.

Crea un Linux aparte dentro de Windows (WSL2) que se llama «Tlacuache». Los agentes trabajan ahí: no ven tus discos, tus
archivos ni tus programas de Windows, y tu Ubuntu o Debian de siempre, si tienes, no se toca.

  -Codigo           el código que da el panel en Ajustes > Computadoras. Sin él, lo pregunta.
  -Automatico       si | no: si puede trabajar sola en los espacios encendidos. Sin él, pregunta.
  -Claude           ruta de Windows de un programa claude para Linux. Sin él, se descarga el oficial.
  -Carpeta          dónde guardar el disco del Linux. Sin él, donde Windows lo pone.
  -SinSesion        no inicia sesión en Claude ni activa el servicio.
#>
param([string]$Codigo, [ValidateSet('', 'si', 'no')][string]$Automatico = '', [string]$Claude, [string]$Carpeta, [switch]$SinSesion)
$ErrorActionPreference = 'Stop'
$env:WSL_UTF8 = '1'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$Nombre = 'Tlacuache'
$Raiz = Split-Path -Parent $PSScriptRoot

function Alto($texto) { Write-Host ''; Write-Host "ALTO: $texto" -ForegroundColor Red; exit 1 }
# Los programas de Windows avisan por el canal de errores aunque todo vaya bien: aquí solo cuenta el código de salida.
function Correr([scriptblock]$orden) {
    $antes = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try { & $orden } finally { $ErrorActionPreference = $antes }
}
# La orden viaja en base64: PowerShell 5 pierde las comillas al llamar a otro programa.
function EnLinux([string]$orden) {
    $b = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($orden + "`n"))
    Correr { wsl.exe -d $Nombre -u root --cd / --exec /bin/sh -c "echo $b|base64 -d>/root/.orden;. /root/.orden" }
}

if (-not (Test-Path (Join-Path $Raiz 'vigilante\instalacion\instalar_relevo.sh'))) {
    Alto 'no encuentro los demás archivos de Tlacuache. Si lo descargaste en ZIP, primero extráelo completo.'
}
if ([Environment]::OSVersion.Version.Build -lt 19041) { Alto 'hace falta Windows 10 versión 2004 o posterior, o Windows 11.' }

# 1. WSL
Correr { wsl.exe --version *> $null }
if ($LASTEXITCODE -ne 0) {
    Write-Host 'Falta WSL, el Linux de Windows. Windows te va a pedir permiso para instalarlo.'
    $p = Start-Process wsl.exe -ArgumentList '--install --no-distribution' -Verb RunAs -Wait -PassThru
    Correr { wsl.exe --update *> $null }
    Correr { wsl.exe --version *> $null }
    if ($LASTEXITCODE -ne 0) {
        if ($p.ExitCode -ne 0) { Alto 'no se pudo instalar WSL. Revisa que la virtualización esté encendida en la BIOS y que Windows esté actualizado.' }
        Write-Host ''; Write-Host 'WSL quedó instalado. REINICIA la computadora y abre otra vez este instalador para seguir.' -ForegroundColor Yellow
        exit 0
    }
}

# 2. Su propio Linux
$hay = @(Correr { wsl.exe --list --quiet }) | ForEach-Object { $_.Trim() }
if ($hay -notcontains $Nombre) {
    Write-Host 'Descargo Debian para Tlacuache. Tarda unos minutos.'
    $op = @('--install', 'Debian', '--name', $Nombre, '--no-launch', '--version', '2')
    if ($Carpeta) { $op += @('--location', $Carpeta) }
    Correr { wsl.exe @op }
    if ($LASTEXITCODE -ne 0) {
        Alto "no se pudo crear el Linux. Si acabas de instalar WSL, reinicia y repite. Si no, actualízalo con «wsl --update» y revisa que la virtualización esté encendida en la BIOS."
    }
}
EnLinux 'uname -r'
if ($LASTEXITCODE -ne 0) { Alto 'el Linux no arranca. Reinicia la computadora y repite.' }

# Sin tus discos ni tus programas de Windows, y con systemd para que el servicio arranque solo.
EnLinux 'printf "[boot]\nsystemd=true\n[automount]\nenabled=false\n[interop]\nenabled=false\nappendWindowsPath=false\n[user]\ndefault=root\n" > /etc/wsl.conf.nuevo; if cmp -s /etc/wsl.conf.nuevo /etc/wsl.conf; then rm /etc/wsl.conf.nuevo; else mv /etc/wsl.conf.nuevo /etc/wsl.conf; exit 7; fi'
if ($LASTEXITCODE -eq 7) { Correr { wsl.exe --terminate $Nombre | Out-Null }; Start-Sleep 2 }
EnLinux 'n=0; until [ -d /run/systemd/system ] && systemctl is-system-running 2>/dev/null | grep -Eq "running|degraded"; do n=$((n+1)); [ $n -lt 60 ] || exit 1; sleep 1; done; command -v systemctl >/dev/null'
if ($LASTEXITCODE -ne 0) { Alto 'systemd no arrancó. Actualiza WSL con «wsl --update», reinicia y repite.' }

# 3. Los archivos de Tlacuache. Entran por un paquete porque ese Linux no ve tus discos. Si git o un editor les puso fin de línea de Windows, se corrige.
$paquete = Join-Path ([IO.Path]::GetTempPath()) "tlacuache-$PID.tar"
$lista = @('-C', $Raiz, 'vigilante')
if ($Claude) { $c = Get-Item $Claude; $lista += @('-C', $c.DirectoryName, $c.Name) }
try {
    Correr { tar.exe -cf $paquete --exclude __pycache__ @lista }
    if ($LASTEXITCODE -ne 0) { Alto 'no se pudieron preparar los archivos.' }
    EnLinux 'rm -rf /root/tlacuache; mkdir -p /root/tlacuache'
    $p = Start-Process wsl.exe -ArgumentList "-d $Nombre -u root --cd / --exec /bin/tar -xf - -C /root/tlacuache --no-same-owner" -RedirectStandardInput $paquete -NoNewWindow -Wait -PassThru
    if ($p.ExitCode -ne 0) { Alto 'no se pudieron copiar los archivos.' }
} finally { Remove-Item $paquete -ErrorAction SilentlyContinue }
EnLinux 'cd /root/tlacuache/vigilante && find . -type f \( -name "*.sh" -o -name "*.py" -o -name "*.json" -o -name "*.service" \) -exec sed -i "s/\r$//" {} + && chmod 755 instalacion/*.sh'

# 4. Lo demás es el instalador de Linux. El código no va en la orden, para que no quede en la lista de procesos.
$orden = '/root/tlacuache/vigilante/instalacion/instalar_relevo.sh'
if ($Automatico) { $orden += " --automatico $Automatico" }
if ($Claude) { $orden += " --claude '/root/tlacuache/$((Get-Item $Claude).Name)' " }
if ($SinSesion) { $orden += ' --sin-sesion' }
if ($Codigo) {
    Correr { $Codigo | wsl.exe -d $Nombre -u root --cd / --exec /bin/sh -c 'umask 077; cat > /root/.codigo' }
    $orden += ' --codigo-de /root/.codigo'
}
EnLinux $orden
if ($LASTEXITCODE -ne 0) {
    Alto 'no se terminó de instalar; el motivo está arriba. Si no llega al panel y en Windows sí se abre, pon «networkingMode=mirrored» bajo [wsl2] en %UserProfile%\.wslconfig, ejecuta «wsl --shutdown» y repite.'
}

# 5. Que arranque con Windows. WSL apaga un Linux que nadie usa; esta tarea lo mantiene encendido, sin ventana.
$accion = New-ScheduledTaskAction -Execute 'conhost.exe' -Argument "--headless wsl.exe -d $Nombre -u root --cd / --exec /bin/sleep infinity"
$cuando = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$como = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew `
    -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero)
$quien = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
try {
    Register-ScheduledTask -TaskName $Nombre -Action $accion -Trigger $cuando -Settings $como -Principal $quien -Force | Out-Null
} catch {   # sin permiso para el Programador de tareas: la carpeta Inicio hace lo mismo
    Write-Host 'No pude usar el Programador de tareas; lo dejo en la carpeta Inicio.'
    $s = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Startup')) "$Nombre.lnk"))
    $s.TargetPath = 'conhost.exe'; $s.Arguments = $accion.Arguments; $s.Save()
    Start-Process conhost.exe -ArgumentList $accion.Arguments -WindowStyle Hidden
}
Start-ScheduledTask -TaskName $Nombre -ErrorAction SilentlyContinue

Write-Host ''
Write-Host 'Listo. Arranca cuando entras a Windows.' -ForegroundColor Green
Write-Host 'Mientras la computadora duerme, no trabaja: lo que llevaba lo sigue otra. Si quieres que siga, en Configuración > Sistema > Energía pon «Suspender: Nunca» con corriente.'
exit 0
