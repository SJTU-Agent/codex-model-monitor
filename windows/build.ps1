$ErrorActionPreference = 'Stop'
Set-Location "$PSScriptRoot\.."
New-Item -ItemType Directory -Path build -Force | Out-Null
$python = 'https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip'
Invoke-WebRequest -Uri $python -OutFile build/python.zip
python -ISB windows/stage.py build/python.zip
if ($LASTEXITCODE) { throw 'Staging failed' }
$compiler = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
& $compiler /Qp windows/setup.iss
if ($LASTEXITCODE) { throw 'Compilation failed' }
$setup = (Resolve-Path build/windows/CodexModelMonitor-Windows-x64.exe).Path
$dest = Join-Path $env:TEMP ("Monitor Test " + [guid]::NewGuid())
$proc = Start-Process $setup -ArgumentList "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR=`"$dest`"" -Wait -PassThru
if ($proc.ExitCode) { throw "Installation failed $($proc.ExitCode)" }
$shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) 'Codex Model Monitor.lnk'
$desktop = Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) 'Codex Model Monitor.lnk'
foreach ($link in @($shortcut,$desktop)) {
    if (!(Test-Path $link)) { throw 'Missing shortcut' }
    $item = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
    if ($item.TargetPath -ne "$dest\python\pythonw.exe" -or $item.Arguments -ne "-ISB `"$dest\panel.py`"") { throw 'Invalid shortcut' }
}
& "$dest\python\python.exe" -ISB windows/smoke.py $dest
if ($LASTEXITCODE) { throw 'Installed panel test failed' }
$proc = Start-Process "$dest\unins000.exe" -ArgumentList '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART' -Wait -PassThru
if ($proc.ExitCode -or (Test-Path "$dest\panel.py") -or (Test-Path $shortcut) -or (Test-Path $desktop)) { throw 'Uninstall failed' }
Write-Host 'Install, shortcuts and uninstall passed'
Get-FileHash $setup -Algorithm SHA256 | Format-List
