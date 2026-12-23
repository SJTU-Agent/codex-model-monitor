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
if ($env:GITHUB_ACTIONS -ne 'true') {
    Get-FileHash $setup -Algorithm SHA256
    exit 0
}
$dest = Join-Path $env:RUNNER_TEMP ("Monitor Test " + [guid]::NewGuid())
$proc = Start-Process $setup -ArgumentList "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /DIR=`"$dest`"" -Wait -PassThru
if ($proc.ExitCode) { throw "Installation failed $($proc.ExitCode)" }
$shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) 'Codex Model Monitor.lnk'
$desktop = Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) 'Codex Model Monitor.lnk'
foreach ($link in @($shortcut,$desktop)) {
    if (!(Test-Path $link)) { throw 'Missing shortcut' }
    $item = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
    Write-Host "Target $($item.TargetPath) arguments $($item.Arguments) expected directory $dest"
    if ($item.Arguments -notmatch '^-ISB "(.+)"$') { throw 'Unexpected arguments' }
    $script = $Matches[1]
    python -ISB -c "import os,sys;assert os.path.samefile(sys.argv[1],sys.argv[2]) and os.path.samefile(sys.argv[3],sys.argv[4])" $item.TargetPath "$dest\python\pythonw.exe" $script "$dest\panel.py"
    if ($LASTEXITCODE) { throw 'Invalid shortcut' }
}
& "$dest\python\python.exe" -ISB windows/smoke.py $dest
if ($LASTEXITCODE) { throw 'Installed panel test failed' }
$proc = Start-Process "$dest\unins000.exe" -ArgumentList '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART' -Wait -PassThru
if ($proc.ExitCode -or (Test-Path "$dest\panel.py") -or (Test-Path $shortcut) -or (Test-Path $desktop)) { throw 'Uninstall failed' }
Write-Host 'Install, shortcuts and uninstall passed'
Get-FileHash $setup -Algorithm SHA256 | Format-List
