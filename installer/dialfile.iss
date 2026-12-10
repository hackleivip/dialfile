; 格式转盘（DialFile）安装包脚本 —— 用 Inno Setup 6 编译
;
;   python build_installer.py            # 用现有的 dist/DialFile
;   python build_installer.py --rebuild  # 先重新打包 exe，再打安装包
;
; 依赖环境怎么处理：
;   · FFmpeg / FFprobe  —— 已经打包进程序本体，装完就能用
;   · VC++ 运行库       —— 打包时已内置 DLL，不需要装
;   · WebView2 运行时    —— 缺失时自动静默安装（内置官方安装器）
;   · .NET Framework 4.8 —— 缺失时自动安装（内置官方在线安装器）
;   · LibreOffice / Ghostscript / 7-Zip —— 可选组件，勾选后联网下载并静默安装

#define MyAppName "格式转盘"
#define MyAppVersion "1.0.1"
#define MyAppExeName "DialFile.exe"
#define MyAppPublisher "格式转盘"
#define SourceDir "..\dist\DialFile"

[Setup]
AppId={{6F1E4C2A-9B3D-4E7A-8C51-2D0A7B4E9F13}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
; 默认装给当前用户（不需要管理员）；选了需要管理员的组件时请选"为所有用户安装"
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
DefaultDirName={userpf}\{#MyAppName}
DefaultGroupName={#MyAppName}
; 64 位 Windows 10 1809 及以上 / Windows 11
ArchitecturesInstallIn64BitMode=x64compatible
ArchitecturesAllowed=x64compatible
MinVersion=10.0.17763
OutputDir=..\dist\installer
OutputBaseFilename=格式转盘-{#MyAppVersion}-安装包
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\assets\dialfile.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
DisableProgramGroupPage=yes
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "zh"; MessagesFile: "lang\ChineseSimplified.isl"

[Types]
Name: "full"; Description: "完整安装（含全部可选组件）"
Name: "compact"; Description: "仅主程序（体积最小）"
Name: "custom"; Description: "自定义"

[Components]
Name: "main"; Description: "格式转盘主程序（含视频/音频转换所需的 FFmpeg）"; Types: full compact custom; Flags: fixed
Name: "office"; Description: "Office 旧格式支持：LibreOffice（doc/xls/ppt/wps，约 350 MB，联网下载）"; Types: full custom
Name: "pdfa"; Description: "PDF/A 支持：Ghostscript（约 30 MB，联网下载）"; Types: full custom
Name: "zip7"; Description: "RAR 等压缩包解压：7-Zip（约 2 MB，联网下载）"; Types: full custom

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: main
; 下面两个只在缺失时才会用到
Source: "vendor\MicrosoftEdgeWebView2Setup.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: not WebView2Installed
Source: "vendor\ndp48-web.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: not DotNetOk

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Components: main
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"; Components: main
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon; Components: main

[Run]
Filename: "{tmp}\MicrosoftEdgeWebView2Setup.exe"; Parameters: "/silent /install"; \
  StatusMsg: "正在安装 WebView2 运行时（首次安装需要，可能要几分钟）…"; \
  Flags: waituntilterminated; Check: not WebView2Installed
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; \
  Flags: nowait postinstall skipifsilent; Components: main

[UninstallDelete]
Type: filesandordirs; Name: "{userpf}\{#MyAppName}"
; 个人设置与最近记录
Type: filesandordirs; Name: "{userappdata}\DialFile"

[Code]
const
  LO_URL = 'https://download.documentfoundation.org/libreoffice/stable/26.2.7/win/x86_64/LibreOffice_26.2.7_Win_x86-64.msi';
  GS_URL = 'https://github.com/ArtifexSoftware/ghostpdl-downloads/releases/download/gs10081/gs10081w64.exe';
  SZ_URL = 'https://github.com/ip7z/7zip/releases/download/26.06/7z2606-x64.msi';

var
  Notes: String;

// ---------------- 环境检测 ----------------

function WebView2Installed: Boolean;
var
  Ver: String;
begin
  Result := False;
  if RegQueryStringValue(HKLM, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}',
    'pv', Ver) and (Ver <> '') then
    Result := True;
  if not Result then
    if RegQueryStringValue(HKLM, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}',
      'pv', Ver) and (Ver <> '') then
      Result := True;
  if not Result then
    if RegQueryStringValue(HKCU, 'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}',
      'pv', Ver) and (Ver <> '') then
      Result := True;
end;

function DotNetRelease: Cardinal;
var
  V: Cardinal;
begin
  Result := 0;
  if RegQueryDWordValue(HKLM, 'SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full', 'Release', V) then
    Result := V;
end;

// 程序里的 pythonnet 需要 .NET Framework 4.7.2 及以上
function DotNetOk: Boolean;
begin
  Result := DotNetRelease >= 461808;
end;

function Elevated: Boolean;
begin
  Result := IsAdminInstallMode or IsAdmin;
end;

function LibreOfficeInstalled: Boolean;
begin
  Result := FileExists(ExpandConstant('{commonpf}\LibreOffice\program\soffice.exe')) or
            FileExists(ExpandConstant('{commonpf32}\LibreOffice\program\soffice.exe'));
end;

function GhostscriptInstalled: Boolean;
begin
  Result := DirExists(ExpandConstant('{commonpf}\gs')) or
            DirExists(ExpandConstant('{commonpf32}\gs'));
end;

function SevenZipInstalled: Boolean;
begin
  Result := FileExists(ExpandConstant('{commonpf}\7-Zip\7z.exe')) or
            FileExists(ExpandConstant('{commonpf32}\7-Zip\7z.exe'));
end;

// ---------------- 下载与安装 ----------------

function DownloadFile(const URL, Dest: String): Boolean;
var
  RC: Integer;
  Curl: String;
begin
  Result := False;
  Curl := ExpandConstant('{sys}\curl.exe');
  if FileExists(Curl) then
  begin
    // Windows 10 1803 以上自带 curl.exe
    if Exec(Curl, '-L --fail --retry 3 --connect-timeout 30 -o "' + Dest + '" "' + URL + '"',
            '', SW_HIDE, ewWaitUntilTerminated, RC) and (RC = 0) and FileExists(Dest) then
      Result := True;
  end
  else
  begin
    if Exec('powershell.exe',
            '-NoProfile -ExecutionPolicy Bypass -Command "Invoke-WebRequest -Uri ''' + URL +
            ''' -OutFile ''' + Dest + '''"',
            '', SW_HIDE, ewWaitUntilTerminated, RC) and (RC = 0) and FileExists(Dest) then
      Result := True;
  end;
end;

function InstallMsi(const File, Extra: String): Boolean;
var
  RC: Integer;
begin
  Result := Exec('msiexec.exe', '/i "' + File + '" /qn /norestart ' + Extra,
                 '', SW_HIDE, ewWaitUntilTerminated, RC) and (RC = 0);
end;

function InstallExe(const File, Params: String): Boolean;
var
  RC: Integer;
begin
  Result := Exec(File, Params, '', SW_HIDE, ewWaitUntilTerminated, RC) and (RC = 0);
end;

procedure AddNote(const S: String);
begin
  Notes := Notes + #13#10 + '· ' + S;
end;

// ---------------- 安装前：提示缺什么 ----------------

function InitializeSetup: Boolean;
var
  Report: String;
begin
  Result := True;
  Report := '安装环境检查：' + #13#10;
  Report := Report + '✔ 操作系统：Windows 10 / 11（64 位）' + #13#10;
  Report := Report + '✔ VC++ 运行库：已随程序内置，无需安装' + #13#10;
  Report := Report + '✔ FFmpeg（视频/音频转换）：已随程序内置，无需安装' + #13#10;

  if WebView2Installed then
    Report := Report + '✔ WebView2 运行时：已安装' + #13#10
  else
    Report := Report + '⚠ WebView2 运行时：未安装，将自动安装（需联网，约 1~2 分钟）' + #13#10;

  if DotNetOk then
    Report := Report + '✔ .NET Framework：已安装' + #13#10
  else
    Report := Report + '⚠ .NET Framework 4.8：未安装，将自动安装（需联网，需要管理员权限）' + #13#10;

  Report := Report + #13#10 + '下一步可以勾选要一起安装的可选组件（LibreOffice / Ghostscript / 7-Zip），' +
            '没装的组件不影响主程序，只是对应的转换格式用不了。';
  MsgBox(Report, mbInformation, MB_OK);
end;

// ---------------- 勾选组件时：提前提示权限问题 ----------------

function NextButtonClick(CurPageID: Integer): Boolean;
var
  NeedAdmin: Boolean;
begin
  Result := True;
  if CurPageID = wpSelectComponents then
  begin
    NeedAdmin := (WizardIsComponentSelected('office') and not LibreOfficeInstalled) or
                 (WizardIsComponentSelected('pdfa') and not GhostscriptInstalled) or
                 (WizardIsComponentSelected('zip7') and not SevenZipInstalled);
    if NeedAdmin and not Elevated then
      if MsgBox('你勾选的组件需要管理员权限。' + #13#10 + #13#10 +
                '当前是"仅为我安装"模式，这些组件会被跳过（主程序不受影响）。' + #13#10 +
                '想一起装的话：点"否"，回到上一步选"为所有用户安装"，' +
                '或者右键安装包选"以管理员身份运行"。' + #13#10 + #13#10 +
                '继续安装（跳过这些组件）吗？', mbConfirmation, MB_YESNO) = IDNO then
        Result := False;
  end;
end;

// ---------------- 安装中：把缺的环境补上 ----------------

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Tmp: String;
begin
  Result := '';
  Notes := '';
  Tmp := ExpandConstant('{tmp}');

  // .NET Framework 4.8（系统组件，必须管理员权限）
  if not DotNetOk then
  begin
    if Elevated then
    begin
      WizardForm.StatusLabel.Caption := '正在安装 .NET Framework 4.8 …';
      if not InstallExe(Tmp + '\ndp48-web.exe', '/q /norestart') then
        AddNote('.NET Framework 安装失败，程序可能无法启动。请手动安装 .NET Framework 4.8。');
    end
    else
      AddNote('.NET Framework 4.8 需要管理员权限，本次未安装。请以管理员身份重新运行安装包。');
  end;

  // LibreOffice（Office 旧格式）
  if WizardIsComponentSelected('office') and not LibreOfficeInstalled then
  begin
    if Elevated then
    begin
      WizardForm.StatusLabel.Caption := '正在下载 LibreOffice（约 350 MB，请耐心等待）…';
      if DownloadFile(LO_URL, Tmp + '\libreoffice.msi') then
      begin
        WizardForm.StatusLabel.Caption := '正在安装 LibreOffice …';
        if not InstallMsi(Tmp + '\libreoffice.msi', 'ALLUSERS=2 MSIINSTALLPERUSER=1') then
          AddNote('LibreOffice 安装失败，可稍后手动安装：https://www.libreoffice.org/download/');
      end
      else
        AddNote('LibreOffice 下载失败（需要联网），可稍后手动安装：https://www.libreoffice.org/download/');
    end
    else
      AddNote('LibreOffice 需要管理员权限，本次未安装。可重新运行安装包并选择"为所有用户安装"。');
  end;

  // Ghostscript（PDF/A）
  if WizardIsComponentSelected('pdfa') and not GhostscriptInstalled then
  begin
    if Elevated then
    begin
      WizardForm.StatusLabel.Caption := '正在下载 Ghostscript（约 30 MB）…';
      if DownloadFile(GS_URL, Tmp + '\ghostscript.exe') then
      begin
        WizardForm.StatusLabel.Caption := '正在安装 Ghostscript …';
        if not InstallExe(Tmp + '\ghostscript.exe', '/S') then
          AddNote('Ghostscript 安装失败，可稍后手动安装：https://ghostscript.com/releases/gsdnld.html');
      end
      else
        AddNote('Ghostscript 下载失败（需要联网），可稍后手动安装：https://ghostscript.com/releases/gsdnld.html');
    end
    else
      AddNote('Ghostscript 需要管理员权限，本次未安装。可重新运行安装包并选择"为所有用户安装"。');
  end;

  // 7-Zip（RAR 等解压）
  if WizardIsComponentSelected('zip7') and not SevenZipInstalled then
  begin
    if Elevated then
    begin
      WizardForm.StatusLabel.Caption := '正在下载 7-Zip …';
      if DownloadFile(SZ_URL, Tmp + '\7zip.msi') then
      begin
        WizardForm.StatusLabel.Caption := '正在安装 7-Zip …';
        if not InstallMsi(Tmp + '\7zip.msi', 'ALLUSERS=2 MSIINSTALLPERUSER=1') then
          AddNote('7-Zip 安装失败，可稍后手动安装：https://www.7-zip.org/');
      end
      else
        AddNote('7-Zip 下载失败（需要联网），可稍后手动安装：https://www.7-zip.org/');
    end
    else
      AddNote('7-Zip 需要管理员权限，本次未安装。可重新运行安装包并选择"为所有用户安装"。');
  end;

  if Notes <> '' then
    MsgBox('主程序安装完成，但下面这些环境没装上：' + Notes, mbInformation, MB_OK);
end;
