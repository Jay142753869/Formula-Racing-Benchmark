# Parse text from the archive only. Never dot source or run project code.
param([string]$Label='cutoff')
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive = [System.IO.Compression.ZipFile]::OpenRead((Join-Path $PSScriptRoot "..\Evidence\$Label\sources.zip"))
try {
    $results = foreach ($entry in $archive.Entries) {
        if ($entry.FullName -notlike '*.ps1') { continue }
        $reader = [System.IO.StreamReader]::new($entry.Open())
        try { $content = $reader.ReadToEnd() } finally { $reader.Dispose() }
        $tokens = $null
        $errorsFound = $null
        [void][System.Management.Automation.Language.Parser]::ParseInput($content, [ref]$tokens, [ref]$errorsFound)
        [PSCustomObject]@{
            file = $entry.FullName
            errors = @($errorsFound | ForEach-Object { "$($_.Extent.StartLineNumber) $($_.Message)" })
        }
    }
    [PSCustomObject]@{ version = $PSVersionTable.PSVersion.ToString(); scripts = @($results) } | ConvertTo-Json -Depth 6
} finally { $archive.Dispose() }
