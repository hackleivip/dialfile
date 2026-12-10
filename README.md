# 格式转盘 · DialFile

> 一个转盘，转出你要的格式。
> 把文件拖进来，转动转盘选好目标格式，点一下就开始转换 —— 全部在本机离线完成。

![转盘界面](docs/screenshot-dial.png)

| 关于页 | 赞助 |
| --- | --- |
| ![关于](docs/screenshot-about.png) | ![赞助](docs/screenshot-sponsor.png) |

## 这是什么

一个 Windows 桌面版的格式转换工具：把文件拖进窗口 → 在转盘上选目标格式 → 转换。
程序会自己在 394 种格式、9639 条转换路线里规划最省事的那条路（必要时自动中转）。

- **18 个大类**：图片、矢量、PDF、文档、表格、演示、文本、电子书、视频、音频、字幕、压缩包、字体、数据、3D、地理信息、CAD、色板
- **完全离线**：文件不上传、不联网、不收集任何个人信息（只有"检查更新"会访问 GitHub）
- **桌面外壳**：无边框窗口 + 自绘标题栏、托盘图标、全局热键、原生文件对话框、单实例接力
- **两种运行形态**：桌面程序（按本地路径直接转换，结果落在源文件旁边）和本机网页版（`python run.py`）

## 官网

<https://hackleivip.github.io/dialfile/>

源码在 `website/`，是纯静态站点，数字（格式数、路线数、分类）直接从程序的注册表导出，改了格式只需要重新构建：

```bash
python website/build.py --check   # 生成 website/dist 并做 SEO 自检
python website/deploy.py          # 发布到 gh-pages 分支
```

## 安装

### 方式一：安装包（推荐）

到 [Releases](../../releases/latest) 下载 `DialFile-1.0.1-setup.exe`，双击安装。

- 默认装给当前用户，**不需要管理员权限**
- 目标电脑没有 WebView2 运行时的话，安装包会自动装上
- FFmpeg 已内置，**不需要另外安装任何东西**就能转视频/音频

### 方式二：绿色版（免安装）

把 `dist/DialFile` 整个目录拷走，双击 `DialFile.exe` 即可（`exe` 必须和同级的 `_internal/` 放在一起）。
这个目录由 `python build_desktop.py` 生成，不随 Release 分发。

### 方式三：从源码运行

```bash
pip install -r requirements.txt
python tools/fetch_deps.py        # 下载 FFmpeg（音视频转换需要）
python dialfile.py                # 桌面版
python dialfile.py a.png b.mp4    # 带着文件启动
```

浏览器版：`python run.py`，然后打开 <http://127.0.0.1:8765>。

## 怎么用

- **外圈**是格式分类，**内圈**是该分类下的目标格式，**中心**显示当前目标
- 指针永远指向正上方那一格：滚轮、拖动内圈、点扇区都能转
- 键盘：`←` `→` 换格式，`↑` `↓` 换分类，`Enter` 开始转换，`Ctrl+O` 添加文件
- 转换完右侧直接给：打开 / 另存为 / 所在文件夹 / 打开输出文件夹
- 标题栏右侧的月亮按钮，或「关于」页，可以一键切换 浅色 / 深色 / 跟随系统

## 可选组件

以下格式需要额外安装对应的外部程序，**不装也不影响主程序**：

| 组件 | 用途 | 安装 |
| --- | --- | --- |
| LibreOffice | doc / xls / ppt / wps 等老 Office 格式 | 安装包里可勾选，或自行安装 |
| Ghostscript | PDF/A | 安装包里可勾选 |
| 7-Zip | rar 等压缩包解压 | 安装包里可勾选 |

## 自己打包

```bash
pip install -r requirements.txt
python tools/fetch_deps.py          # FFmpeg + 安装包用的官方安装器 + 中文语言包
python build_desktop.py             # → dist/DialFile/DialFile.exe
python build_installer.py           # → dist/installer/格式转盘-1.0.1-安装包.exe（需要 Inno Setup）
```

Inno Setup：`winget install --id JRSoftware.InnoSetup -e`

## 测试

```bash
python tests/e2e.py            # 内核回归：119 通过 / 0 失败 / 1 跳过
python tests/desktop_smoke.py  # 真实窗口里的端到端自检（需要桌面会话）
python tests/about_smoke.py    # 关于页自检
```

## 目录结构

```
filee/
  registry.py     格式注册表 + 多跳路由规划（Dijkstra）
  jobs.py         任务队列、进度、取消
  server.py       FastAPI 接口（只监听本机回环地址）
  env.py          外部引擎探测（内置优先，其次 PATH）
  engines/        各类格式的转换引擎
  desktop/app.py  pywebview + WebView2 桌面外壳
  web/            网页版界面
  web/dial/       桌面版转盘界面
  about.json      关于页文案、版本号、赞助与 GitHub 配置
installer/        Inno Setup 安装脚本
tools/            依赖下载脚本
tests/            自检与回归测试
```

## 已知限制

- 从资源管理器**拖进窗口**的文件拿不到本地路径（WebView2 的限制），会走本机上传再转换，
  结果写到默认输出目录；用「添加」按钮、命令行参数或"打开方式"进来的文件按路径转换，结果在源文件旁边
- 需要系统自带的 WebView2 运行时（Win10/11 一般都有）；以管理员身份运行时程序会自动关闭 WebView2 沙箱
- doc / xls / ppt / wps 等遗留格式依赖 LibreOffice，未安装时这些格式不可用

## 许可证

本项目源码以 [MIT](LICENSE) 授权。

随程序分发的第三方组件版权归各自作者所有，按其各自的许可协议授权：

- **FFmpeg**（GPL-3.0）—— 许可证见 `filee/bin/LICENSE-FFmpeg.txt`，源码可从 <https://ffmpeg.org/download.html> 获取
- **LibreOffice**（MPL-2.0）、**Ghostscript**（AGPL-3.0）、**7-Zip**（LGPL-2.1）—— 可选组件，不随安装包分发
- **Inno Setup 简体中文语言包** —— 来自 [kira-96/Inno-Setup-Chinese-Simplified-Translation](https://github.com/kira-96/Inno-Setup-Chinese-Simplified-Translation)

界面的交互灵感来自开源项目 [Filee](https://github.com/KnifeLemon/Filee)。
