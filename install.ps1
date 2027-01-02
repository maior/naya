# Installs Naya on Windows, and before it what it needs: Rust.
#
#     irm https://raw.githubusercontent.com/maior/naya/main/install.ps1 | iex
#
# It asks nothing: it says what it will do and does it. Rust comes from https://rustup.rs and is left alone when it is
# there. Naya goes to .naya in your user folder (NAYA_HOME names another place). Run it again to update. To remove Naya,
# delete that folder and its entry in the Path of your user.
& {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'  # the bar makes downloads many times slower in Windows PowerShell
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

    # Runs a command and gives what it says, or $null when it fails or is not there
    function Ask([string]$exe, [string[]]$words) {
        $ErrorActionPreference = 'SilentlyContinue'  # Windows PowerShell makes an error of every line on stderr
        if (-not (Get-Command $exe)) { return $null }
        $said = & $exe @words 2>$null
        if ($LASTEXITCODE -ne 0) { return $null }
        return "$said "
    }

    # Runs a command, shows what it says, and stops when it fails
    function Work([string]$failed, [string]$exe, [string[]]$words) {
        $ErrorActionPreference = 'Continue'
        & $exe @words 2>&1 | ForEach-Object { "$_" } | Out-Host
        if ($LASTEXITCODE -ne 0) { throw $failed }
    }

    function Find-Rust {
        $version = Ask 'rustc' @('--version')
        if (-not $version -or -not (Get-Command cargo -ErrorAction SilentlyContinue)) { return $null }
        if ([int]($version -split '\.')[1] -lt 91) { throw "this is $version, and Naya needs 1.91 or newer. Update it and start again:  rustup update" }
        return $version.Trim()
    }

    # -> the command and its first words, for a Python that is new enough and can make a place of its own
    function Find-Python {
        $fit = 'import sys, venv, ensurepip; sys.exit(sys.version_info < (3, 11))'
        foreach ($v in '3.14', '3.13', '3.12', '3.11') { if ($null -ne (Ask 'py' @("-$v", '-c', $fit))) { return @('py', "-$v") } }
        if ($null -ne (Ask 'python' @('-c', $fit))) { return @('python') }
        return @()
    }

    $place = if ($env:NAYA_HOME) { $env:NAYA_HOME } else { Join-Path $env:USERPROFILE '.naya' }
    $package = if ($env:NAYA_PACKAGE) { $env:NAYA_PACKAGE } else { 'naya-lang' }
    $cargo = Join-Path $(if ($env:CARGO_HOME) { $env:CARGO_HOME } else { Join-Path $env:USERPROFILE '.cargo' }) 'bin'
    if (-not (Get-Command cargo -ErrorAction SilentlyContinue)) { $env:Path += ";$cargo" }  # just installed: not on PATH yet
    $arm = $env:PROCESSOR_ARCHITECTURE -eq 'ARM64'

    $rust = Find-Rust
    if (-not $rust) {
        $part = if ($arm) { 'Microsoft.VisualStudio.Component.VC.Tools.ARM64' } else { 'Microsoft.VisualStudio.Component.VC.Tools.x86.x64' }
        $where = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
        $tools = if (Test-Path $where) { "$(Ask $where @('-products', '*', '-requires', $part, '-property', 'installationPath'))".Trim() }
        if (-not $tools) {
            throw "Rust needs Microsoft's C++ build tools to link programs. Install them and start again:`n    winget install Microsoft.VisualStudio.2022.BuildTools --override `"--passive --wait --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended`""
        }
    }
    $python = @(Find-Python)
    $other = Get-Command naya -ErrorAction SilentlyContinue

    Write-Host 'This will'
    if ($rust) { Write-Host "  - use the Rust that is here: $rust" }
    elseif (Get-Command rustup -ErrorAction SilentlyContinue) { Write-Host '  - install Rust with the rustup that is here' }
    else { Write-Host "  - install Rust from https://win.rustup.rs, in $cargo" }
    if (-not $python) { Write-Host "  - get a Python for Naya alone, in $place (none here is 3.11 or newer)" }
    Write-Host "  - install Naya in $place"
    Write-Host "  - build a small program to see that all of it works`n"

    $tmp = Join-Path ([IO.Path]::GetTempPath()) "naya-$([Guid]::NewGuid())"
    New-Item -ItemType Directory $tmp | Out-Null
    try {
        if (-not $rust) {
            Write-Host 'Installing Rust ...'
            if (Get-Command rustup -ErrorAction SilentlyContinue) {
                Work 'Rust was not installed' 'rustup' @('toolchain', 'install', 'stable', '--profile', 'minimal', '--component', 'rustfmt')
                Work 'Rust was not installed' 'rustup' @('default', 'stable')
            } else {
                Invoke-WebRequest -UseBasicParsing "https://win.rustup.rs/$(if ($arm) { 'aarch64' } else { 'x86_64' })" -OutFile "$tmp\rustup-init.exe"
                Work 'Rust was not installed' "$tmp\rustup-init.exe" @('-y', '--profile', 'minimal', '--component', 'rustfmt')
            }
            if (-not (Find-Rust)) { throw 'Rust was installed but is not found' }
        }

        New-Item -ItemType Directory -Force "$place\bin" | Out-Null
        if ($python) {
            $first, $rest = $python
            Work "cannot make $place\venv" $first (@($rest) + @('-m', 'venv', '--clear', "$place\venv") | Where-Object { $_ })
        } else {
            Write-Host 'Getting a Python for Naya alone ...'
            Invoke-WebRequest -UseBasicParsing 'https://astral.sh/uv/install.ps1' -OutFile "$tmp\uv-init.ps1"
            $env:UV_UNMANAGED_INSTALL = "$place\uv"; $env:UV_PYTHON_INSTALL_DIR = "$place\python"; $env:UV_CACHE_DIR = "$tmp\uv"
            Work 'uv, which gets the Python, was not installed' 'powershell' @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "$tmp\uv-init.ps1")
            Work 'cannot get a Python' "$place\uv\uv.exe" @('venv', '--quiet', '--clear', '--seed', '--managed-python', '--python', '3.11', "$place\venv")
        }
        Write-Host 'Installing Naya ...'
        Work 'Naya was not installed' "$place\venv\Scripts\python.exe" @('-m', 'pip', 'install', '--quiet', '--disable-pip-version-check', '--upgrade', $package)
        foreach ($n in 'naya', 'naya-lens', 'naya-mcp') { Copy-Item "$place\venv\Scripts\$n.exe" "$place\bin\$n.exe" -Force }

        Write-Host 'Building a first program ...'
        [IO.File]::WriteAllText("$tmp\hello.naya", "// req R1: Greets.`n// test T1 R1: Hello, Naya!`nfn main() {`n    print(`"Hello, Naya!`")`n}`n")
        Push-Location $tmp
        try { Work 'Naya is installed, but the first program was not built. Please report it with the lines above: https://github.com/maior/naya/issues' "$place\bin\naya.exe" @('verify', 'hello.naya') } finally { Pop-Location }
    } finally {
        Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
        Remove-Item Env:UV_UNMANAGED_INSTALL, Env:UV_PYTHON_INSTALL_DIR, Env:UV_CACHE_DIR -ErrorAction SilentlyContinue
    }

    Write-Host "`n$((Ask "$place\bin\naya.exe" @('--version')).Trim()): Naya is ready."
    # by way of the registry: GetEnvironmentVariable would write every %NAME% in it back as it is today
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment', $true)
    $mine = $key.GetValue('Path', '', [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
    if (";$mine;" -notlike "*;$place\bin;*") {
        $key.SetValue('Path', ((@("$place\bin", $mine) | Where-Object { $_ }) -join ';'), [Microsoft.Win32.RegistryValueKind]::ExpandString)
        [Environment]::SetEnvironmentVariable('NAYA_UNUSED', $null, 'User')  # tells the running programs that something changed
        Write-Host 'Its place is on your PATH.'
    }
    if ($other -and $other.Source -ne "$place\bin\naya.exe") { Write-Host "There is another naya, $($other.Source). 'where naya' shows which one a new terminal takes." }
    Write-Host 'Open a new terminal, then:  naya new hello'
    Write-Host 'The first ten minutes:    https://github.com/maior/naya/blob/main/docs/start.md'
    Write-Host 'The same in Korean:       https://github.com/maior/naya/blob/main/docs/start.ko.md'
}
