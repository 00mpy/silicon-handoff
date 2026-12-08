#requires -Version 5.1
<#
.SYNOPSIS
Build the Windows icon from the checked-in Open Grove SVG, without downloads.
.DESCRIPTION
Uses Windows WPF to rasterize the small, fixed SVG subset used by the project
artwork. This is not a general SVG renderer. No XAML is loaded or executed.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$OutputPath,
    [string]$SvgPath
)
$ErrorActionPreference = 'Stop'
if (!$SvgPath) { $SvgPath = Join-Path (Split-Path $PSScriptRoot -Parent) 'docs\assets\open-grove.svg' }
if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT) {
    throw 'The shortcut icon is generated on Windows. The project site uses the SVG directly.'
}
if ([Threading.Thread]::CurrentThread.GetApartmentState() -ne [Threading.ApartmentState]::STA) {
    throw 'Build-ShortcutIcon requires an STA PowerShell session. Open pwsh -STA and rerun the command.'
}
Add-Type -AssemblyName WindowsBase, PresentationCore

$svg = Get-Item -LiteralPath $SvgPath
if ($svg.PSIsContainer -or $svg.Length -gt 16384) { throw 'Expected a small SVG source file.' }
$settings = [Xml.XmlReaderSettings]::new()
$settings.DtdProcessing = [Xml.DtdProcessing]::Prohibit
$settings.XmlResolver = $null
$settings.MaxCharactersInDocument = 16384
$xml = [Xml.XmlDocument]::new()
$xml.XmlResolver = $null
$reader = [Xml.XmlReader]::Create($svg.FullName, $settings)
try { $xml.Load($reader) } finally { $reader.Dispose() }
$root = $xml.DocumentElement
$svgNamespace = 'http://www.w3.org/2000/svg'
if ($root.LocalName -cne 'svg' -or $root.NamespaceURI -cne $svgNamespace -or
    $root.GetAttribute('viewBox') -cne '0 0 128 128') {
    throw 'Expected the Open Grove SVG with its 128-unit square view box.'
}

function Read-Number([string]$Value) {
    $number = [double]::Parse($Value, [Globalization.CultureInfo]::InvariantCulture)
    if ([double]::IsNaN($number) -or [double]::IsInfinity($number)) { throw 'Invalid SVG number.' }
    $number
}
function Read-Style([Xml.XmlElement]$Element, [string]$Name, [string]$Default) {
    for ($item = $Element; $item -is [Xml.XmlElement]; $item = $item.ParentNode) {
        if ($item.HasAttribute($Name)) { return $item.GetAttribute($Name) }
    }
    $Default
}
function New-Brush([string]$Color) {
    if ($Color -ceq 'none') { return $null }
    if ($Color -notmatch '^#[0-9A-Fa-f]{6}$') { throw "Unsupported SVG paint: $Color" }
    [Windows.Media.SolidColorBrush]::new([Windows.Media.ColorConverter]::ConvertFromString($Color))
}
function Draw-Svg([Windows.Media.DrawingContext]$Canvas, [Xml.XmlElement]$Parent, [int]$Depth) {
    if ($Depth -gt 8) { throw 'Unexpected nesting in the icon SVG.' }
    foreach ($shape in $Parent.ChildNodes) {
        if ($shape -isnot [Xml.XmlElement]) { continue }
        if ($shape.NamespaceURI -cne $svgNamespace -or $shape.HasAttribute('style') -or
            $shape.HasAttribute('transform')) { throw 'Unsupported SVG namespace, style or transform.' }
        if ($shape.LocalName -cin @('title','desc')) { continue }
        if ($shape.LocalName -ceq 'g') { Draw-Svg $Canvas $shape ($Depth + 1); continue }
        $fill = New-Brush (Read-Style $shape 'fill' '#000000')
        $strokeBrush = New-Brush (Read-Style $shape 'stroke' 'none')
        $pen = $null
        if ($null -ne $strokeBrush) {
            $pen = [Windows.Media.Pen]::new($strokeBrush, (Read-Number (Read-Style $shape 'stroke-width' '1')))
            if ((Read-Style $shape 'stroke-linecap' 'butt') -ceq 'round') {
                $pen.StartLineCap = $pen.EndLineCap = [Windows.Media.PenLineCap]::Round
            }
            if ((Read-Style $shape 'stroke-linejoin' 'miter') -ceq 'round') {
                $pen.LineJoin = [Windows.Media.PenLineJoin]::Round
            }
        }
        switch -CaseSensitive ($shape.LocalName) {
            'rect' {
                $x = Read-Number $shape.GetAttribute('x')
                $y = Read-Number $shape.GetAttribute('y')
                $width = Read-Number $shape.GetAttribute('width')
                $height = Read-Number $shape.GetAttribute('height')
                $radius = Read-Number $shape.GetAttribute('rx')
                $Canvas.DrawRoundedRectangle($fill, $pen, [Windows.Rect]::new($x,$y,$width,$height), $radius, $radius)
            }
            'path' {
                $Canvas.DrawGeometry($fill, $pen, [Windows.Media.Geometry]::Parse($shape.GetAttribute('d')))
            }
            'circle' {
                $center = [Windows.Point]::new((Read-Number $shape.GetAttribute('cx')), (Read-Number $shape.GetAttribute('cy')))
                $radius = Read-Number $shape.GetAttribute('r')
                $Canvas.DrawEllipse($fill, $pen, $center, $radius, $radius)
            }
            default { throw "Unsupported SVG element: $($shape.LocalName)" }
        }
    }
}

$sizes = @(16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
$frames = foreach ($px in $sizes) {
    $visual = [Windows.Media.DrawingVisual]::new()
    $canvas = $visual.RenderOpen()
    try {
        $canvas.PushTransform([Windows.Media.ScaleTransform]::new($px / 128.0, $px / 128.0))
        Draw-Svg $canvas $root 0
        $canvas.Pop()
    } finally { $canvas.Close() }
    $bitmap = [Windows.Media.Imaging.RenderTargetBitmap]::new($px,$px,96,96,[Windows.Media.PixelFormats]::Pbgra32)
    $bitmap.Render($visual)
    $png = [Windows.Media.Imaging.PngBitmapEncoder]::new()
    $png.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($bitmap))
    $data = [IO.MemoryStream]::new()
    try {
        $png.Save($data)
        [pscustomobject]@{ Size = $px; Bytes = $data.ToArray() }
    } finally { $data.Dispose() }
}

# ICO uses a six-byte header, one sixteen-byte directory entry per frame and
# PNG image payloads. A zero size in the directory denotes 256 by 256.
$path = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputPath)
if ([IO.Path]::GetExtension($path) -ine '.ico') { throw 'Use a .ico output path.' }
$directory = Split-Path $path -Parent
if (!(Test-Path -LiteralPath $directory -PathType Container)) { throw 'The ICO output directory does not exist.' }
$temp = Join-Path $directory ([IO.Path]::GetRandomFileName())
try {
    $file = [IO.File]::Open($temp, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)
    try {
        $writer = [IO.BinaryWriter]::new($file)
        $writer.Write([uint16]0)
        $writer.Write([uint16]1)
        $writer.Write([uint16]($frames.Count))
        $offset = 6 + 16 * $frames.Count
        foreach ($frame in $frames) {
            $width = [byte]($frame.Size % 256)
            $writer.Write($width)
            $writer.Write($width)
            $writer.Write([byte]0)
            $writer.Write([byte]0)
            $writer.Write([uint16]1)
            $writer.Write([uint16]32)
            $writer.Write([uint32]$frame.Bytes.Length)
            $writer.Write([uint32]$offset)
            $offset += $frame.Bytes.Length
        }
        foreach ($frame in $frames) { $writer.Write([byte[]]$frame.Bytes) }
        $writer.Flush()
    } finally { $file.Dispose() }
    if ([IO.File]::Exists($path)) { [IO.File]::Replace($temp, $path, [NullString]::Value) }
    else { [IO.File]::Move($temp, $path) }
} finally {
    if ([IO.File]::Exists($temp)) { [IO.File]::Delete($temp) }
}
Get-Item -LiteralPath $path
