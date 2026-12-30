# 日序 · Rixu 第三方声明

日序的项目代码采用 [GPL-3.0-only](LICENSE)。下列录音、第三方软件和服务各自适用其许可或服务条款。导入的照片、用户自己的作品和外部下载缓存不随源码发布。

## 随附的五首录音

下列歌曲均由 [Josh Woodward](https://www.joshwoodward.com/faq) 创作和演唱，使用 [Creative Commons 署名 4.0 国际许可协议（CC BY 4.0）](https://creativecommons.org/licenses/by/4.0/)。曲名链接指向作者的原曲页。

- [Infinite Horizon](https://www.joshwoodward.com/song/InfiniteHorizon)
- [The Maze](https://www.joshwoodward.com/song/TheMaze)
- [Bloom](https://www.joshwoodward.com/song/Bloom)
- [Motionless Land](https://www.joshwoodward.com/song/MotionlessLand)
- [Follow the Road](https://www.joshwoodward.com/song/FollowtheRoad)

随附 MP3 已转码。视频导出时可能截取、循环、淡入淡出并与画面同步。文件对应关系见 [catalog.json](app/songs/catalog.json)，可复制的逐曲署名见 [CREDITS.txt](app/songs/CREDITS.txt)。

公开发布使用这些录音的视频时，请把对应的曲名、作者、原曲链接、许可链接和改动说明放在视频简介或片尾。正常导出带署名的配乐时，日序会在成片旁生成 `*.配乐署名.txt`。上传视频时请一并提供署名，平台可能会移除视频元数据。

## 在线搜索

[在线曲目索引](app/songs/online.json)记录了 [Josh Woodward](https://www.joshwoodward.com/) 和 [Kevin MacLeod / Incompetech](https://incompetech.com/music/royalty-free/) 的曲目信息。下载和使用具体曲目时，请核对原曲页的许可及署名要求。

[下歌宝](https://www.xiagebao.com/) 是外部网站。搜索结果、试听和下载权限不能证明已取得配乐或公开传播的权利。上面的 CC BY 4.0 声明仅针对列出的五首录音。

## 运行与构建依赖

具体版本和校验值见 [requirements.txt](requirements.txt)、[requirements-build.txt](requirements-build.txt) 和 [build.ps1](build.ps1)。

| 组件 | 用途及许可 |
| --- | --- |
| [CPython](https://docs.python.org/3.14/license.html) | Python 运行时。保留 PSF 及解释器所附的第三方许可。 |
| [Pillow](https://pillow.readthedocs.io/en/stable/about.html) | 照片处理。MIT-CMU，随包许可文件还列出所捆绑的图像库。 |
| [Segno](https://pypi.org/project/segno/) | 手机导入二维码。BSD-3-Clause。 |
| [Microsoft.Web.WebView2 SDK](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.4402.50) | Windows 窗口和网页控件。分发 SDK 组件时保留其 `LICENSE.txt` 和 `NOTICE.txt`。WebView2 Runtime 由系统另行提供。 |
| [PyInstaller](https://pyinstaller.org/en/stable/license.html) | 桌面打包工具。其 GPL 许可附有打包例外，详见随包 `COPYING.txt`。其他构建工具各自的声明由下方脚本收集。 |
| [pillow-heif](https://github.com/bigcat88/pillow_heif/blob/master/LICENSES_bundled.txt) | 可选 HEIC 支持。源码为 BSD-3-Clause，锁定版本的 Windows wheel 对其二进制包标明 GPLv2。另见该包的 `LICENSES_bundled.txt`。 |
| [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) 与 [FFmpeg](https://ffmpeg.org/legal.html) | 前者的 Python 包装代码采用 BSD-2-Clause。外部 FFmpeg 程序的许可取决于编译配置。可用 `ffmpeg -version` 和 `ffmpeg -L` 核对实际版本与条款。 |

## 准备发布时

公开源码不附带 FFmpeg 可执行文件或 HEIF 二进制库。制作分发包前，需单独核对各组件许可的兼容性和对应源码提供要求，尤其是上述标明 GPLv2 的 HEIF 组件与启用了 GPL 编解码器的 FFmpeg 构建。未经核对，请将完整构建留作本地使用。

安装构建依赖并运行构建脚本后，在同一 Python 环境中指定一个新的空目录，收集该环境的许可原文、SDK 声明、录音署名和文件索引。

```powershell
python tools/collect_notices.py .build/notices
```

本地构建若包含 HEIF，运行时加上 `--include-heif`。脚本不收集 FFmpeg 可执行文件的许可证或对应源码。分发时请另外保留本声明、项目 [LICENSE](LICENSE) 和相应的源码及构建说明。
