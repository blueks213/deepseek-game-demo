param([string]$Text, [string]$Image, [int[]]$Crop)
$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (!(Test-Path $python)) { throw 'Install the virtual environment first. See README.md.' }
if ($Image -and !$Text -and $Crop.Count -eq 4) {
    $options = @('--image', $Image, '--crop') + $Crop
} elseif ($Text -and !$Image) {
    $options = @('--text', $Text)
} else { throw 'Use -Text or -Image with -Crop left,top,right,bottom' }
$temporary = !$env:DEEPSEEK_API_KEY
try {
    if ($temporary) {
        $secret = Read-Host 'DeepSeek API Key' -AsSecureString
        $env:DEEPSEEK_API_KEY = [Net.NetworkCredential]::new('', $secret).Password
    }
    & $python (Join-Path $PSScriptRoot 'demo.py') @options
    exit $LASTEXITCODE
} finally {
    if ($temporary) { Remove-Item Env:DEEPSEEK_API_KEY -ErrorAction SilentlyContinue }
}
