#requires -Version 7.2
[CmdletBinding()]
param(
    [string]$RuntimeRoot = (Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'SiliconHandoff\runtime'),
    [string]$ArtifactDirectory, [string]$EngineBinDirectory, [string]$WheelDirectory, [string]$CtagsDirectory,
    [switch]$Offline, [switch]$ValidateUi
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

if (!$IsWindows -or [Runtime.InteropServices.RuntimeInformation]::ProcessArchitecture -ne 'X64') {
    throw 'Open the Silicon Handoff wizard in x64 PowerShell 7 on Windows.'
}
if ([Threading.Thread]::CurrentThread.GetApartmentState() -ne 'STA') {
    throw 'Start the wizard with: pwsh -NoProfile -STA -File .\scripts\Install-Wizard.ps1'
}
. (Join-Path $PSScriptRoot 'Install-Components.ps1')
Add-Type -AssemblyName PresentationFramework

$catalog = @(Get-SHComponentCatalog -DotNetAvailable:(Test-SHNet11Sdk))
$installer = Join-Path $PSScriptRoot 'Install.ps1'
$repo = Split-Path -Parent $PSScriptRoot
$invocationLocation = Get-Location
$pathBase = if ($invocationLocation.Provider.Name -eq 'FileSystem') { $invocationLocation.ProviderPath } else { $repo }

function New-SHWizardStartInfo {
    param(
        [string[]]$ComponentIds, [System.Collections.IDictionary]$Paths,
        [switch]$UseOffline, [switch]$OfferMicrosoftTools, [switch]$Preview
    )
    $ids = @($catalog.Id | Where-Object { $_ -in $ComponentIds })
    if ('core' -notin $ids -or $ids.Count -ne $ComponentIds.Count) {
        throw 'Choose the core runtime and any optional components.'
    }
    $start = [Diagnostics.ProcessStartInfo]::new()
    $start.FileName = Join-Path $PSHOME 'pwsh.exe'
    $start.WorkingDirectory = $repo
    $start.UseShellExecute = $true
    $start.WindowStyle = [Diagnostics.ProcessWindowStyle]::Normal
    # Use native argv, not interpolated PowerShell or cmd.exe. No elevation,
    # policy override, I/O redirection, or hidden terminal.
    foreach ($arg in @('-NoLogo', '-NoProfile', '-NoExit', '-File', $installer, '-Components', ($ids -join ','))) {
        $start.ArgumentList.Add($arg)
    }
    if ('npu' -in $ids) { $start.ArgumentList.Add('-AutoNpu') }
    if ($Preview) { $start.ArgumentList.Add('-PlanOnly') }
    if ($UseOffline) { $start.ArgumentList.Add('-Offline') }
    if (!$UseOffline -and !$Preview) {
        if ($OfferMicrosoftTools) { $start.ArgumentList.Add('-InstallMicrosoftBuildTools') }
        else { $start.ArgumentList.Add('-InstallMicrosoftBuildTools:$false') }
    }
    foreach ($name in @('RuntimeRoot', 'ArtifactDirectory', 'EngineBinDirectory', 'WheelDirectory', 'CtagsDirectory')) {
        $value = ([string]$Paths[$name]).Trim()
        if ($name -eq 'CtagsDirectory' -and 'ctags' -notin $ids) { continue }
        if ($name -eq 'WheelDirectory' -and 'npu' -notin $ids) { continue }
        if (!$value) {
            if ($name -eq 'RuntimeRoot' -or $name -eq 'CtagsDirectory') { throw "Enter a folder for $name." }
            continue
        }
        if ($value -match '[\x00-\x1f"]') { throw "The $name path contains an invalid character." }
        $start.ArgumentList.Add('-' + $name)
        $start.ArgumentList.Add([IO.Path]::GetFullPath($value, $pathBase))
    }
    $start
}

[xml]$layout = @'
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        Title="Silicon Handoff Setup" Width="744" Height="744" MinWidth="500" MinHeight="390"
        WindowStartupLocation="CenterScreen" FontFamily="Segoe UI" FontSize="14"
        Background="{DynamicResource {x:Static SystemColors.WindowBrushKey}}"
        Foreground="{DynamicResource {x:Static SystemColors.WindowTextBrushKey}}">
  <Window.Resources>
    <Style x:Key="SectionTitle" TargetType="TextBlock">
      <Setter Property="FontSize" Value="19"/>
      <Setter Property="FontWeight" Value="SemiBold"/>
      <Setter Property="Margin" Value="0,0,0,7"/>
    </Style>
    <Style x:Key="FieldLabel" TargetType="Label">
      <Setter Property="Padding" Value="0"/>
      <Setter Property="Margin" Value="0,6,0,4"/>
      <Setter Property="FontWeight" Value="SemiBold"/>
    </Style>
    <Style TargetType="TextBox">
      <Setter Property="MinHeight" Value="30"/>
      <Setter Property="Padding" Value="6,4"/>
      <Setter Property="HorizontalScrollBarVisibility" Value="Auto"/>
    </Style>
    <Style TargetType="Button">
      <Setter Property="Padding" Value="12,5"/>
      <Setter Property="MinHeight" Value="34"/>
      <Setter Property="Margin" Value="8,0,0,0"/>
    </Style>
  </Window.Resources>
  <Grid>
    <Grid.RowDefinitions>
      <RowDefinition Height="Auto"/><RowDefinition Height="*"/><RowDefinition Height="Auto"/>
    </Grid.RowDefinitions>
    <Border Background="#122443" Padding="24,16">
      <StackPanel>
        <TextBlock Text="WINDOWS  /  LOCAL AI" Foreground="#78CFFF" FontSize="11" FontWeight="SemiBold"/>
        <TextBlock Text="Silicon Handoff setup" Foreground="#F1F6FF" FontSize="28" FontWeight="SemiBold" Margin="0,4,0,0"/>
        <TextBlock Foreground="#D1E1F5" TextWrapping="Wrap" Margin="0,4,0,0"
                   Text="Choose what to install. A separate, visible PowerShell window handles the plan, approvals and setup."/>
      </StackPanel>
    </Border>
    <ScrollViewer Grid.Row="1" VerticalScrollBarVisibility="Auto" HorizontalScrollBarVisibility="Disabled">
      <StackPanel Margin="24,16,24,18">
        <TextBlock Text="1. Choose components" Style="{StaticResource SectionTitle}"/>
        <StackPanel x:Name="ComponentsPanel"/>
        <TextBlock Text="2. Choose a local folder" Style="{StaticResource SectionTitle}" Margin="0,15,0,4"/>
        <Label Content="_Runtime folder" Target="{Binding ElementName=RuntimePath}" Style="{StaticResource FieldLabel}"/>
        <TextBox x:Name="RuntimePath" AutomationProperties.Name="Runtime folder"/>
        <TextBlock Margin="0,6,0,0" TextWrapping="Wrap" FontSize="12"
                   Text="Use a separate folder on a local drive, outside OneDrive and this checkout. Preview checks what's already installed."/>
        <Expander x:Name="Advanced" Margin="0,10,0,0" Header="Advanced: offline files and supplied tools">
          <StackPanel Margin="8,7,0,5">
            <CheckBox x:Name="UseOffline" Content="_Offline setup (no downloads or system installer launches)" Margin="0,0,0,4"/>
            <Label Content="Pinned _artifact folder (optional)" Target="{Binding ElementName=ArtifactPath}" Style="{StaticResource FieldLabel}"/>
            <TextBox x:Name="ArtifactPath" AutomationProperties.Name="Pinned artifact folder"/>
            <Label Content="Prebuilt _engine bin folder (optional)" Target="{Binding ElementName=EnginePath}" Style="{StaticResource FieldLabel}"/>
            <TextBox x:Name="EnginePath" AutomationProperties.Name="Prebuilt engine bin folder"/>
            <Label Content="NPU _wheel folder (optional)" Target="{Binding ElementName=WheelPath}" Style="{StaticResource FieldLabel}"/>
            <TextBox x:Name="WheelPath" AutomationProperties.Name="NPU wheel folder"/>
            <Label Content="_Ctags kit folder (optional)" Target="{Binding ElementName=CtagsPath}" Style="{StaticResource FieldLabel}"/>
            <TextBox x:Name="CtagsPath" AutomationProperties.Name="Ctags kit folder"/>
          </StackPanel>
        </Expander>
        <TextBlock Text="3. What to do in PowerShell" Style="{StaticResource SectionTitle}" Margin="0,16,0,7"/>
        <CheckBox x:Name="OfferMicrosoftTools" Content="Offer _Microsoft C++ and Windows SDK setup if needed" Margin="0,0,0,7"
                  AutomationProperties.HelpText="Only for a source build with missing tools. You still approve the vendor installer separately."/>
        <TextBlock TextWrapping="Wrap"
                   Text="Preview is read-only. During setup, review each offered install or update separately. Read the vendor's terms and respond to any Windows permission prompts yourself."/>
        <TextBlock Margin="0,6,0,0" TextWrapping="Wrap"
                   Text="If asked to restart or install a driver manually, follow the console's instructions, then reopen this wizard and run the same selection. Matching components are reused."/>
        <TextBlock Margin="0,6,0,0" TextWrapping="Wrap"
                   Text="Read the last message in PowerShell before closing it. Leave that window open until installation, downloads and builds have finished."/>
      </StackPanel>
    </ScrollViewer>
    <Border Grid.Row="2" BorderThickness="0,1,0,0" Padding="16,10"
            BorderBrush="{DynamicResource {x:Static SystemColors.ActiveBorderBrushKey}}">
      <StackPanel>
        <TextBlock x:Name="RunStatus" TextWrapping="Wrap" FontSize="12" Margin="0,0,0,8"
                   Text="Ready. Preview shows the selected prerequisites without installing anything."
                   AutomationProperties.LiveSetting="Polite"/>
        <WrapPanel HorizontalAlignment="Right">
          <Button x:Name="CloseButton" Content="_Close wizard" IsCancel="True"/>
          <Button x:Name="PreviewButton" Content="_Preview plan"/>
          <Button x:Name="InstallButton" Content="_Start setup" FontWeight="SemiBold"/>
        </WrapPanel>
      </StackPanel>
    </Border>
  </Grid>
</Window>
'@
$reader = [System.Xml.XmlNodeReader]::new($layout)
try { $window = [Windows.Markup.XamlReader]::Load($reader) } finally { $reader.Dispose() }
$controls = @{}
foreach ($name in @('ComponentsPanel','RuntimePath','ArtifactPath','EnginePath','WheelPath','CtagsPath',
        'Advanced','UseOffline','OfferMicrosoftTools','RunStatus','CloseButton','PreviewButton','InstallButton')) {
    $controls[$name] = $window.FindName($name)
}
$controls.RuntimePath.Text = $RuntimeRoot
$controls.ArtifactPath.Text = $ArtifactDirectory
$controls.EnginePath.Text = $EngineBinDirectory
$controls.WheelPath.Text = $WheelDirectory
$controls.CtagsPath.Text = $CtagsDirectory
$controls.UseOffline.IsChecked = $Offline.IsPresent
$controls.OfferMicrosoftTools.IsEnabled = !$Offline.IsPresent
$controls.Advanced.IsExpanded = [bool]($ArtifactDirectory -or $EngineBinDirectory -or $WheelDirectory -or $CtagsDirectory -or $Offline)

$checks = @{}
foreach ($component in $catalog) {
    $check = [Windows.Controls.CheckBox]::new()
    $check.Content = [string]$component.Label
    $check.FontWeight = [Windows.FontWeights]::SemiBold
    $check.IsChecked = [bool]($component.Required -or $component.Default)
    $check.IsEnabled = !$component.Required
    $check.Margin = [Windows.Thickness]::new(0,2,0,2)
    if ($component.Id -eq 'ctags') {
        $check.IsEnabled = ![string]::IsNullOrWhiteSpace($CtagsDirectory)
        $check.IsChecked = $check.IsEnabled
    }
    $description = [Windows.Controls.TextBlock]::new()
    $description.Text = if ($component.Id -eq 'ctags') { [string]$component.Detail + ' Enter the kit folder under Advanced.' }
        else { [string]$component.Detail }
    $description.TextWrapping = [Windows.TextWrapping]::Wrap
    $description.FontSize = 12
    $description.Margin = [Windows.Thickness]::new(19,0,0,6)
    [Windows.Automation.AutomationProperties]::SetHelpText($check, $description.Text)
    $checks[$component.Id] = $check
    [void]$controls.ComponentsPanel.Children.Add($check)
    [void]$controls.ComponentsPanel.Children.Add($description)
}
$controls.CtagsPath.Add_TextChanged({
    $checks.ctags.IsEnabled = ![string]::IsNullOrWhiteSpace($controls.CtagsPath.Text)
    if (!$checks.ctags.IsEnabled) { $checks.ctags.IsChecked = $false }
})
$controls.UseOffline.Add_Checked({ $controls.OfferMicrosoftTools.IsEnabled = $false })
$controls.UseOffline.Add_Unchecked({ $controls.OfferMicrosoftTools.IsEnabled = $true })

function Get-SHWizardLaunch {
    param([switch]$Preview)
    $selected = @($catalog.Id | Where-Object { $checks[$_].IsChecked })
    $folders = [ordered]@{
        RuntimeRoot=$controls.RuntimePath.Text; ArtifactDirectory=$controls.ArtifactPath.Text
        EngineBinDirectory=$controls.EnginePath.Text; WheelDirectory=$controls.WheelPath.Text
        CtagsDirectory=$controls.CtagsPath.Text
    }
    $arguments = @{ComponentIds=$selected; Paths=$folders; UseOffline=$controls.UseOffline.IsChecked
        OfferMicrosoftTools=$controls.OfferMicrosoftTools.IsChecked; Preview=$Preview}
    New-SHWizardStartInfo @arguments
}

if ($ValidateUi) {
    # Construct and measure the real WPF controls and verify the actual
    # launch contract without showing any window or starting a process.
    $window.Measure([Windows.Size]::new(744, 700))
    foreach ($id in @('core', 'knowledge', 'npu')) {
        if (!$checks[$id].IsChecked) { throw "Missing default component in wizard: $id." }
    }
    if ($checks.core.IsEnabled) { throw 'Core must remain selected.' }
    $testPath = Join-Path $env:TEMP 'Silicon Handoff test & setup'
    $normalizedTestPath = [IO.Path]::GetFullPath($testPath, $pathBase)
    $controls.RuntimePath.Text = $testPath
    $controls.OfferMicrosoftTools.IsChecked = $true
    $controls.UseOffline.IsChecked = $true
    $run = Get-SHWizardLaunch -Preview
    if (!$run.UseShellExecute -or $run.CreateNoWindow -or $run.WindowStyle -ne 'Normal' -or
        $run.Verb -or $run.ArgumentList -notcontains $normalizedTestPath -or $run.ArgumentList -notcontains '-PlanOnly' -or
        $run.ArgumentList -notcontains '-Offline' -or $run.ArgumentList -notcontains '-NoExit' -or
        $run.ArgumentList -notcontains '-AutoNpu' -or
        $run.ArgumentList -contains '-NonInteractive' -or $run.ArgumentList -contains '-ExecutionPolicy' -or
        [bool]($run.ArgumentList -like '-InstallMicrosoftBuildTools*')) {
        throw 'Wizard does not use a safe, visible read-only launch.'
    }
    $checks.npu.IsChecked = $false
    $controls.WheelPath.Text = $testPath
    $controls.CtagsPath.Text = $testPath
    if (!$checks.ctags.IsEnabled) { throw 'The supplied ctags folder cannot be selected.' }
    $checks.ctags.IsChecked = $true
    $run = Get-SHWizardLaunch
    $ids = $run.ArgumentList[$run.ArgumentList.IndexOf('-Components') + 1] -split ','
    if ('ctags' -notin $ids -or 'npu' -in $ids -or $run.ArgumentList -notcontains '-CtagsDirectory' -or
        $run.ArgumentList -contains '-PlanOnly' -or $run.ArgumentList -contains '-WheelDirectory' -or
        $run.ArgumentList -contains '-AutoNpu' -or
        [bool]($run.ArgumentList -like '-InstallMicrosoftBuildTools*')) {
        throw 'Wizard did not pass the selected component set to PowerShell.'
    }
    $controls.UseOffline.IsChecked = $false
    if ((Get-SHWizardLaunch).ArgumentList -notcontains '-InstallMicrosoftBuildTools') {
        throw 'The explicitly selected Microsoft setup offer was not passed to PowerShell.'
    }
    $controls.OfferMicrosoftTools.IsChecked = $false
    $run = Get-SHWizardLaunch
    if ($run.ArgumentList -notcontains '-InstallMicrosoftBuildTools:$false' -or
        $run.ArgumentList -contains '-InstallMicrosoftBuildTools') {
        throw 'Deselecting the Microsoft setup offer did not explicitly opt out.'
    }
    $controls.CtagsPath.Text = ''
    if ($checks.ctags.IsEnabled -or $checks.ctags.IsChecked) { throw 'A missing ctags kit cannot be installed.' }
    Write-Output 'Wizard WPF controls and preview/setup launch arguments passed. No window or child process started.'
    return
}

$state = @{ Process = $null }
$timer = [Windows.Threading.DispatcherTimer]::new()
$timer.Interval = [TimeSpan]::FromMilliseconds(450)
$timer.Add_Tick({
    if (!$state.Process -or !$state.Process.HasExited) { return }
    $timer.Stop()
    $state.Process.Dispose()
    $state.Process = $null
    $controls.InstallButton.IsEnabled = $true
    $controls.PreviewButton.IsEnabled = $true
    $controls.RunStatus.Text = 'PowerShell closed. Use the final message from that window to confirm what finished or what still needs attention.'
})

function Start-SHWizardRun {
    param([switch]$Preview)
    if ($state.Process) { return }
    try {
        $start = Get-SHWizardLaunch -Preview:$Preview
        $state.Process = [Diagnostics.Process]::Start($start)
        if (!$state.Process) { throw 'Windows did not return a PowerShell process.' }
        $controls.InstallButton.IsEnabled = $false
        $controls.PreviewButton.IsEnabled = $false
        $controls.RunStatus.Text = if ($Preview) {
            'Read-only preview opened in PowerShell. Close that window when finished to return here.'
        } else {
            'Setup opened in PowerShell. Follow prompts there. Closing this wizard does not stop setup.'
        }
        $timer.Start()
    } catch {
        $controls.RunStatus.Text = 'PowerShell could not start: ' + $_.Exception.Message
    }
}

$controls.PreviewButton.Add_Click({ Start-SHWizardRun -Preview })
$controls.InstallButton.Add_Click({ Start-SHWizardRun })
$controls.CloseButton.Add_Click({ $window.Close() })
$window.Add_Closed({
    $timer.Stop()
    if ($state.Process) { $state.Process.Dispose() } # Disposes the handle; the child stays open.
})

$workArea = [Windows.SystemParameters]::WorkArea
$window.MaxWidth = [Math]::Max($window.MinWidth, $workArea.Width)
$window.MaxHeight = [Math]::Max($window.MinHeight, $workArea.Height)
[void]$window.ShowDialog()
