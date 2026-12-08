#requires -Version 7.2
[CmdletBinding(DefaultParameterSetName='Export')]
param(
    [Parameter(ParameterSetName='Export')]
    [ValidateNotNullOrEmpty()][string]$PromptPath,
    [Parameter(Mandatory, ParameterSetName='Score')]
    [ValidateNotNullOrEmpty()][string]$ResponsePath
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

# Export reads no files. Neither mode uses the network or opens the checkout.
$suite = 'silicon-handoff-model-check-v1'
$expected = [ordered]@{
    'extract'='Q-82'; 'arithmetic'='550'; 'code-review'='B'; 'routing'='CPU>NPU>GPU'
}
$prompt = @'
You are taking a small, synthetic model check for Silicon Handoff.
Use only the information below; do not use tools, files, browser access or the internet.
Return exactly one JSON object, with no Markdown, explanations, timestamps, extra
fields, or claims about the real machine. Replace each question mark in this
response shape with one string answer:

{"suite":"silicon-handoff-model-check-v1","answers":{"extract":"?","arithmetic":"?","code-review":"?","routing":"?"}}

1. extract: A synthetic job ledger has P-17 queued, Q-82 accepted, and T-33 rejected.
   What is the exact ID of the accepted item?

2. arithmetic: An offline job takes 90 ms to start, runs three steps of 140 ms
   sequentially, then spends 40 ms saving results. What is the total elapsed time
   in milliseconds? Respond with digits only, no units.

3. code-review: A function must return false for an invalid index and must never
   index the list in that case. Its pseudocode is:
       if index <= length(items) and index >= 0:
           return items[index] == wanted
       return false
   List indexing starts at zero. Which single change fixes the boundary issue?
   A: Change index >= 0 to index > 0.
   B: Change index <= length(items) to index < length(items).
   C: Change the final false to true.
   Answer with the letter only.

4. routing: In this fictional system, scope the Git changes first using exact
   enumeration. Next reuse the warm compatible embedder to rank the selected
   snippets. Last draft a review using a text-generating model. Exact
   enumeration's only supported device is CPU, the warm embedder's only
   available device is NPU, and the generator's only supported device is GPU.
   Give the device order, uppercase abbreviations separated by > with no spaces.
'@

function Read-ExactObject {
    param([System.Text.Json.JsonElement]$Node, [string[]]$Fields)
    if ($Node.ValueKind -ne [System.Text.Json.JsonValueKind]::Object) {
        throw 'Each required JSON section must be an object.'
    }
    $seen = [Collections.Generic.Dictionary[string,System.Text.Json.JsonElement]]::new([StringComparer]::Ordinal)
    foreach ($prop in $Node.EnumerateObject()) {
        if ($Fields -cnotcontains $prop.Name -or $seen.ContainsKey($prop.Name)) {
            throw 'Response contains an unknown or duplicate field.'
        }
        $seen.Add($prop.Name, $prop.Value)
    }
    if ($seen.Count -ne $Fields.Count) { throw 'Response is missing required fields.' }
    return ,$seen
}

if ($PSCmdlet.ParameterSetName -eq 'Export') {
    if ($PromptPath) {
        $stream = $null
        try {
            $target = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($PromptPath)
            $stream = [IO.File]::Open($target, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
            $bytes = [Text.UTF8Encoding]::new($false).GetBytes($prompt + [Environment]::NewLine)
            $stream.Write($bytes, 0, $bytes.Length)
        } catch {
            Write-Error 'Could not create the new prompt file. Check the parent folder or pick an unused filename.' -ErrorAction Continue
            exit 2
        } finally {
            if ($null -ne $stream) { $stream.Dispose() }
        }
        Write-Output 'Synthetic prompt saved. Review it before pasting it into an AI service.'
    } else {
        Write-Output $prompt
    }
    exit 0
}

$doc = $null
$stream = $null
$checks = [ordered]@{}
$passed = 0
try {
    # Cap allocation even if a file changes after we first inspect its size.
    $sizeLimit = 8192
    $file = Get-Item -LiteralPath $ResponsePath
    if ($file -isnot [IO.FileInfo] -or $file.Length -gt $sizeLimit) { throw 'Response must be a file up to 8 KiB.' }
    $stream = $file.OpenRead()
    $buffer = [byte[]]::new($sizeLimit + 1)
    $count = 0
    while ($count -lt $buffer.Length) {
        $bytesRead = $stream.Read($buffer, $count, $buffer.Length - $count)
        if ($bytesRead -eq 0) { break }
        $count += $bytesRead
    }
    if ($count -gt $sizeLimit) { throw 'Response must be a file up to 8 KiB.' }
    $raw = [Text.UTF8Encoding]::new($false, $true).GetString($buffer, 0, $count)
    if ($raw.Length -gt 0 -and $raw[0] -eq [char]0xfeff) { $raw = $raw.Substring(1) }
    $settings = [System.Text.Json.JsonDocumentOptions]::new()
    $settings.MaxDepth = 4
    $doc = [System.Text.Json.JsonDocument]::Parse($raw, $settings)
    $root = Read-ExactObject $doc.RootElement @('suite','answers')
    if ($root['suite'].ValueKind -ne [System.Text.Json.JsonValueKind]::String -or $root['suite'].GetString() -cne $suite) {
        throw 'Use the response that belongs to the exported suite.'
    }
    $answers = Read-ExactObject $root['answers'] @($expected.Keys)
    foreach ($id in $expected.Keys) {
        if ($answers[$id].ValueKind -ne [System.Text.Json.JsonValueKind]::String) {
            throw 'Every answer must be a JSON string.'
        }
        $checks[$id] = $answers[$id].GetString() -ceq $expected[$id]
        if ($checks[$id]) { $passed += 1 }
    }
} catch {
    # Don't echo response material or parser internals; it could be pasted inadvertently.
    Write-Error 'Invalid model-check response. Save one UTF-8 JSON object from the prompt with the exact fields, no Markdown fencing and no extra text.' -ErrorAction Continue
    exit 2
} finally {
    if ($null -ne $doc) { $doc.Dispose() }
    if ($null -ne $stream) { $stream.Dispose() }
}

[ordered]@{
    suite = $suite
    passed = $passed
    total = $expected.Count
    checks = $checks
    hardware_verified = $false
} | ConvertTo-Json -Depth 4

if ($passed -ne $expected.Count) { exit 1 }
exit 0
