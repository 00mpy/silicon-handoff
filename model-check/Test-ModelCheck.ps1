#requires -Version 7.2
$ErrorActionPreference='Stop'
$ps7=Join-Path $PSHOME 'pwsh.exe'
$script=Join-Path (Split-Path -Parent $PSScriptRoot) 'scripts\Model-Check.ps1'
$test=Join-Path ([IO.Path]::GetTempPath()) ('sh-model-check-'+[guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($test)
try {
    $errors=$null
    $null=[System.Management.Automation.Language.Parser]::ParseFile($script,[ref]$null,[ref]$errors)
    if($errors.Count){throw 'Script parser failed'}
    $prompt=Join-Path $test 'prompt.txt'
    $export= & $ps7 -NoProfile -NonInteractive -File $script -PromptPath $prompt
    if($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $prompt)){throw 'File export failed'}
    $txt=[IO.File]::ReadAllText($prompt)
    if(-not $txt.Contains('{"suite":"silicon-handoff-model-check-v1","answers":{"extract":"?","arithmetic":"?","code-review":"?","routing":"?"}}')){throw 'Prompt schema missing'}
    if($txt.Contains('"extract":"Q-82"')){throw 'Prompt exported answer key'}
    $outExport=(& $ps7 -NoProfile -NonInteractive -File $script | Out-String).Trim()
    if($LASTEXITCODE -ne 0 -or ($outExport -replace '\r?\n','|') -cne ($txt.Trim() -replace '\r?\n','|')){throw 'Stdout export differs'}
    $ok = '{"suite":"silicon-handoff-model-check-v1","answers":{"extract":"Q-82","arithmetic":"550","code-review":"B","routing":"CPU>NPU>GPU"}}'
    $cases=@(
        @{ Name='correct'; Body=$ok; Code=0; Score=4 },
        @{ Name='wrong'; Body=$ok.Replace('"550"','"555"'); Code=1; Score=3 },
        @{ Name='malformed'; Body='{invalid}'; Code=2 },
        @{ Name='duplicate'; Body=$ok.Replace('"550"','"550","arithmetic":"550"'); Code=2 },
        @{ Name='extra-field'; Body=$ok.Replace('"550"','"550","paths":"omit"'); Code=2 },
        @{ Name='non-string'; Body=$ok.Replace('"550"','550'); Code=2 },
        @{ Name='oversized'; Body=($ok+(' ' * 8192)); Code=2 }
    )
    foreach($row in $cases) {
      $f=Join-Path $test ($row.Name+'.json')
      [IO.File]::WriteAllText($f,$row.Body,[Text.UTF8Encoding]::new($false))
      $out= & $ps7 -NoProfile -NonInteractive -File $script -ResponsePath $f 2>$null
      $code=$LASTEXITCODE
      if($code -ne $row.Code){ throw "Unexpected result for $($row.Name): code $code vs $($row.Code)" }
      if($row.ContainsKey('Score')){
        $j=$out | Out-String | ConvertFrom-Json
        if($j.passed -ne $row.Score -or $j.total -ne 4 -or $j.hardware_verified -ne $false){throw 'Score fields wrong'}
      }
      "PASS $($row.Name) (exit $code)"
    }
    $null= & $ps7 -NoProfile -NonInteractive -File $script -PromptPath $prompt 2>$null
    if($LASTEXITCODE -ne 2 -or $txt -cne [IO.File]::ReadAllText($prompt)){throw 'Existing prompt overwritten'}
    'PASS prompt stdout and file export; no overwrite and no answer key'
} finally {
    # The only files removed are in the new per-run test directory.
    foreach ($name in @('prompt.txt','correct.json','wrong.json','malformed.json','duplicate.json',
                        'extra-field.json','non-string.json','oversized.json')) {
        [IO.File]::Delete((Join-Path $test $name))
    }
    [IO.Directory]::Delete($test, $false)
}
