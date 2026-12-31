# 日序 · Rixu

把一组照片做成一部有节奏的横屏短片。选好照片，试试三种版式，再决定哪里停久一点、写哪句话、要不要音乐。

**Windows 10 / 11 x64** · **1.2.5** · [使用说明](使用说明.md) · [更新记录](CHANGELOG.md) · [GPL-3.0-only](LICENSE)

[![下载 Windows 版](https://img.shields.io/badge/%E4%B8%8B%E8%BD%BD%20Windows%20%E7%89%88-v1.2.5%20%E8%A7%A3%E5%8E%8B%E5%8D%B3%E7%94%A8-f5c77e?style=for-the-badge&logo=windows11&logoColor=1f2125)](https://github.com/moguanghuo1-tech/rixu-film/releases/download/v1.2.5/rixu-film-1.2.5-windows-x64.zip)
[![查看全部版本](https://img.shields.io/badge/%E6%9F%A5%E7%9C%8B%20Releases-%E6%BA%90%E7%A0%81%E4%B8%8E%E6%A0%A1%E9%AA%8C-24292f?style=for-the-badge&logo=github&logoColor=ffffff)](https://github.com/moguanghuo1-tech/rixu-film/releases/latest)

> **普通用户直接下载**：点击 **[下载 Windows 版（v1.2.5 解压即用）](https://github.com/moguanghuo1-tech/rixu-film/releases/download/v1.2.5/rixu-film-1.2.5-windows-x64.zip)**，完整解压后双击 **`日序 · Rixu-1.2.5.exe`** 即可使用，无需安装 Python 或 FFmpeg。

![日序编辑器中的示例作品《八月的海》，左边是封面预览，右边是影片设置，下方是可以拖动的分镜](docs/images/editor.jpg)

## 从照片到影片

1. **添加照片**　拖入照片或文件夹，也可以在同一可信网络内让一部手机扫码发送。手机默认选中「高清」，「快速」会先压缩。照片库可跨作品复用。
2. **编排画面**　拖动分镜、拼图、写批注、调整停留时间。封面默认无字，可以随时切换模板试映。
3. **决定声音**　新作品默认静音。可浏览署名曲库，或在下歌宝完成选歌和验证后接收 MP3。下载和试听都不会改变配乐，点「使用」才加入影片。
4. **导出 MP4**　选择 1080p 或 720p，输出 16∶9、30 fps 的视频。相同作品和画质再次打开导出窗口时可以直接找到已有成片。

| 模板 | 画面 | 适合的素材 |
| --- | --- | --- |
| 手写日记 | 纸张、胶带和逐笔展开的批注 | 旅行、生活片段 |
| 胶片光阴 | 胶片齿孔、暖光和缓慢横移 | 街景、傍晚人像 |
| 独立杂志 | 非对称留白、大页码和翻页 | 建筑、摄影组图 |

## 在 Windows 上运行

### 普通用户直接下载使用

前往 [Releases 最新版本](https://github.com/moguanghuo1-tech/rixu-film/releases/latest)，下载 **`rixu-film-1.2.5-windows-x64.zip`**，完整解压后双击 **`日序 · Rixu-1.2.5.exe`** 即可使用。无需安装 Python、FFmpeg 或其他开发环境，支持苹果 HEIC / HEIF 照片导入和 720p / 1080p 离线 MP4 导出。

> 系统要求：64 位 Windows 10 / 11（需已安装 Microsoft Edge WebView2 运行时、.NET Framework 4.8 和中文字体）。同页还附带对应第三方开源组件源码包 `rixu-film-1.2.5-third-party-sources.zip` 与 `SHA256SUMS.txt` 校验文件。

### 从源码自行构建

构建桌面版需要 **64 位标准 CPython 3.14、PowerShell 7、.NET Framework 4.8、Edge WebView2 运行时和 Windows 中文字体**。首次构建需联网下载锁定的 Python 包和 WebView2 SDK。请先解压源码，在项目根目录用 PowerShell 7 执行以下命令。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\build.ps1 -Python .\.venv\Scripts\python.exe
```

成功后双击 **`发布\日序 · Rixu-1.2.5.exe`**。完整构建已包含 Python 和视频编码器。可在本地编辑和导出，在线曲目和外部网站需要联网。自行构建与再分发前请阅读[第三方声明](THIRD_PARTY_NOTICES.md)。

开发时可运行 `.\.venv\Scripts\python.exe -X utf8 -B app/main.py`，在浏览器预览编辑器。浏览器模式没有桌面选歌桥接，测试下歌宝接收和直链请运行桌面版。

## 数据和音乐

- 正式桌面版把作品保存到 Windows「视频 → 日序」，升级时会沿用已有的「视频 → 手账分镜板」。通过「更多 → 打开数据文件夹」查看实际位置。换电脑前请备份作品和照片库。
- 手机照片走局域网 HTTP，传输未经加密。请使用可信网络，接收完成后关闭二维码。详情见[数据边界](SECURITY.md)。
- 下歌宝是第三方网站。搜索后 5 分钟内，日序识别系统「下载」目录中新到的 MP3，来源不明会请你确认。可直接粘贴有权使用的 HTTPS MP3 文件链接。网盘分享页、需登录的链接或验证页请在浏览器处理。
- 日序代码采用 [GPL-3.0-only](LICENSE)。随附的五首录音采用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)，作者为 Josh Woodward。分享成片时请保留相应[署名](app/songs/CREDITS.txt)。其他音乐请单独确认使用权限。

## 参与开发

[贡献指南](CONTRIBUTING.md) 包含代码结构、测试命令和提交检查。反馈问题时，请用匿名示例复现，不要上传私人作品或带签名的下载链接。
