#requires -Version 7.2
[CmdletBinding()]
param()
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
$docs=Join-Path $root 'docs'
$export=Join-Path $docs 'benchmarks-source'
$null=[IO.Directory]::CreateDirectory($export)
$enc=[Text.UTF8Encoding]::new($false)
$site='https://00mpy.github.io/silicon-handoff/'
$repo='https://github.com/00mpy/silicon-handoff'
$landingHtml=[IO.File]::ReadAllText((Join-Path $docs 'benchmarks.html'))
$header=[regex]::Match($landingHtml,'(?s)<header class="site-header">.*?</header>').Value.Replace(' aria-current="page"','').Replace('>Benchmarks</a>',' aria-current="true">Benchmarks</a>')
if(!$header -or !$header.Contains('href="benchmarks.html"')){throw 'Benchmark site header is missing.'}
$quick='<nav class="bench-jumps" aria-label="Benchmark pages"><a href="benchmarks.html">Overview</a><a href="benchmark-comparison.html">Charts</a><a href="benchmark-results.html">Results table</a><a href="benchmark-method.html">Test method</a><a href="benchmark-scripts.html">Source scripts</a></nav>'
function Write-Page([string]$Name,[string]$Title,[string]$Description,[string]$Body,[switch]$Wide){
    $h=[Net.WebUtility]::HtmlEncode($Title)
    $d=[Net.WebUtility]::HtmlEncode($Description)
    $jsonLd=[ordered]@{
        '@context'='https://schema.org'
        '@type'='WebPage'
        url="$site$Name"
        name="$Title | Silicon Handoff"
        description=$Description
        isPartOf=[ordered]@{
            '@type'='WebSite'
            name='Silicon Handoff'
            url=$site
        }
    } | ConvertTo-Json -Depth 4 -Compress -EscapeHandling EscapeHtml
    $size=if($Wide){'container bench-document'}else{'container doc-body bench-document'}
    $page=@"
<!doctype html>
<html lang="en-AU">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark">
<link rel="icon" type="image/svg+xml" href="assets/open-grove.svg">
<title>$h | Silicon Handoff</title>
<meta name="description" content="$d">
<link rel="canonical" href="$site$Name">
<meta property="og:title" content="$h | Silicon Handoff">
<meta property="og:description" content="$d">
<meta property="og:url" content="$site$Name">
<meta property="og:type" content="article">
<script type="application/ld+json">$jsonLd</script>
<link rel="stylesheet" href="assets/docs.css">
<link rel="stylesheet" href="assets/benchmarks.css">
</head>
<body id="top">
<a class="skip" href="#main">Skip to content</a>
$header
<nav class="breadcrumb" aria-label="Breadcrumb"><ol class="container"><li><a href="index.html">Home</a></li><li><a href="benchmarks.html">Benchmarks</a></li><li aria-current="page">$h</li></ol></nav>
<main id="main">
<section class="hero-doc"><div class="container"><p class="eyebrow">Silicon Handoff benchmarks</p><h1>$h</h1><p class="lead">$d</p>$quick</div></section>
<section class="band"><div class="$size">$Body</div></section>
</main>
<footer class="site-footer"><div class="container"><span>Silicon Handoff</span><span><a href="benchmarks.html">Benchmark overview</a> · <a href="#top">Back to top</a></span></div></footer>
</body>
</html>
"@
    [IO.File]::WriteAllText((Join-Path $docs $Name),$page.TrimEnd()+[char]10,$enc)
}
function Guide-Html([string]$File){
    $md=[IO.File]::ReadAllText((Join-Path $root "guides/$File"))
    $md=[regex]::Replace($md,'^# [^\r\n]+\r?\n','')
    $md=$md.Replace('https://00mpy.github.io/silicon-handoff/benchmarks.html','benchmarks.html')
    $md=$md.Replace('https://00mpy.github.io/silicon-handoff/benchmark-comparison.html','benchmark-comparison.html')
    $md=$md.Replace('](warm-benchmarks.md)','](benchmark-method.html)').Replace('](warm-benchmark-results.md)','](benchmark-results.html)')
    $md=$md.Replace('](../docs/assets/benchmark-results.json)','](assets/benchmark-results.json)')
    $md=$md.Replace('](../scripts/bench-models)','](benchmark-scripts.html#per-model)')
    $md=$md.Replace('https://00mpy.github.io/silicon-handoff/benchmark-direct-bridge.html','benchmark-direct-bridge.html')
    $md=$md.Replace('](../docs/assets/direct-bridge-comparison.json)','](assets/direct-bridge-comparison.json)').Replace('](../docs/assets/direct-bridge-trials.csv.txt)','](assets/direct-bridge-trials.csv.txt)')
    $html=($md | ConvertFrom-Markdown).Html.Trim()
    if($File -eq 'benchmark-bridge-variation.md'){
        $html=$html.Replace('href="assets/direct-bridge-trials.csv.txt"', 'href="assets/direct-bridge-trials.csv.txt" download="direct-bridge-trials.csv"')
        $html+='<p><a href="benchmark-scripts.html#direct-bridge">Browse current and historical runner/exporter source</a>.</p>'
    }
    $counter=[ref]0
    $html=[regex]::Replace($html,'(?s)<table>.*?</table>',{
        param($m)
        $counter.Value++
        '<div class="table-wrap" role="region" tabindex="0" aria-label="Benchmark data table '+$counter.Value+' (scroll horizontally if needed)">'+$m.Value+'</div>'
    })
    return $html
}
Write-Page 'benchmark-method.html' 'Benchmark test method' 'The tests, hardware routes, warm-up rules and Windows commands used to reproduce this benchmark.' (Guide-Html 'warm-benchmarks.md')
Write-Page 'benchmark-results.html' 'Warm benchmark results table' 'The full dated snapshot: case timings, observed settings and sample counts. No JavaScript is required.' (Guide-Html 'warm-benchmark-results.md') -Wide
Write-Page 'benchmark-direct-bridge-method.html' 'Reproduce the direct-vs-bridge benchmark' 'Run the matched Windows direct versus review bridge trials, verify the controls and export private checkpoints as public-safe results.' (Guide-Html 'benchmark-bridge-variation.md')
$groups=[ordered]@{
    'launchers|Batch launchers'=@('scripts/Start-WarmBenchmarks.ps1','scripts/bench-models/Invoke-AllModelBatch.ps1','scripts/bench-models/Invoke-WarmBenchmark.ps1')
    'per-model|Individual model scripts'=@('scripts/bench-models/Run-bonsai-ptq1.ps1','scripts/bench-models/Run-bonsai-ptq1-mtp.ps1','scripts/bench-models/Run-bonsai-q2.ps1','scripts/bench-models/Run-bonsai-q2-mtp.ps1','scripts/bench-models/Run-qwen-iq2-s.ps1','scripts/bench-models/Run-qwen-iq2-xs.ps1','scripts/bench-models/Run-qwen-iq2-xxs.ps1')
    'engines|Measurement and report source'=@('scripts/run_warm_benchmarks.py','scripts/benchmark_reference.py','scripts/benchmark_warm_engine.py','scripts/benchmark_warm_bridge.py','scripts/warm_batch_compat.py','scripts/build_warm_benchmark_report.py','scripts/warm_benchmark_comparison.html')
    'direct-bridge|Direct vs bridge: reproduction files'=@('guides/benchmark-bridge-variation.md','scripts/benchmark_warm_bridge_variation.py','scripts/export_direct_bridge_results.py','scripts/export_passed_bridge_results.py')
    'verification|Verification tests'=@('tests/test_benchmark_reference.py','tests/test_benchmark_warm_bridge.py','tests/test_benchmark_warm_engine.py','tests/test_run_warm_benchmarks.py','tests/test_warm_benchmark_report.py','tests/test_warm_benchmark_launcher.ps1')
}
$manifest=[Collections.Generic.List[string]]::new()
$parts=[Collections.Generic.List[string]]::new()
$parts.Add('<p>These are browser-readable, plain-text copies of the benchmark scripts and tests. Use the full <a href="'+$repo+'">GitHub checkout</a> when running the suite: it includes the companion bridge code and preserves the required folder structure. Read the <a href="benchmark-method.html">test method</a> before choosing Run.</p><p><a href="benchmarks-source/SHA256SUMS.txt">Checksums for every source copy</a> · <a href="benchmarks-source/LICENSE.txt">Project licence</a></p>')
foreach($entry in $groups.GetEnumerator()){
    $id,$label=$entry.Key.Split('|',2)
    $parts.Add('<h2 id="'+$id+'">'+$label+'</h2><ul class="bench-source-list">')
    if($id -eq 'direct-bridge'){
        $parts.Add('<li><a href="benchmark-direct-bridge.html">Interactive report and both data downloads</a></li><li><a href="benchmark-direct-bridge-method.html">Reproduction guide</a></li>')
    }
    foreach($source in $entry.Value){
        $file=Join-Path $root $source
        $name=Split-Path -Leaf $source
        $published=Join-Path $export ($name+'.txt')
        [IO.File]::Copy($file,$published,$true)
        $hash=(Get-FileHash -LiteralPath $published -Algorithm SHA256).Hash.ToLowerInvariant()
        $manifest.Add("$hash  $name.txt")
        $parts.Add('<li><a href="benchmarks-source/'+$name+'.txt"><code>'+$name+'</code></a> <small class="bench-muted">'+$source+'</small></li>')
    }
    $parts.Add('</ul>')
}
[IO.File]::Copy((Join-Path $root 'LICENSE'),(Join-Path $export 'LICENSE.txt'),$true)
$manifest.Add((Get-FileHash -LiteralPath (Join-Path $export 'LICENSE.txt') -Algorithm SHA256).Hash.ToLowerInvariant()+'  LICENSE.txt')
[IO.File]::WriteAllText((Join-Path $export 'SHA256SUMS.txt'),($manifest -join [char]10)+[char]10,$enc)
Write-Page 'benchmark-scripts.html' 'Benchmark scripts and tests' 'Browse the Windows batch launchers, per-model commands, measurement code and verification tests directly on the site.' ($parts -join [char]10)
