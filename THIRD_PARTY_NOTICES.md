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
| [pillow-heif](https://github.com/bigcat88/pillow_heif/blob/master/LICENSES_bundled.txt) | 可选 HEIC 支持。源码为 BSD-3-Clause；Windows wheel 捆绑 `libheif v1.23.4`（LGPL-3.0-or-later）、`libde265 v1.1.3`（LGPL-3.0-or-later）、`x265 4.2`（上游 `source/x265.h` 与 `COPYING` 授权为 `GPL-2.0-or-later`，兼容 `GPL-3.0-only` 与 LGPLv3）及 MinGW-w64 运行时（GPL-3.0-with-GCC-exception / MIT / BSD）。 |
| [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) 与 [FFmpeg](https://ffmpeg.org/legal.html) | 前者的 Python 包装代码采用 BSD-2-Clause，仅用于本地开发参考。正式发布版使用公开可复现工作流 [release-windows.yml](.github/workflows/release-windows.yml) 从固定上游源码 `FFmpeg 9.0.3` 与 `x264`（commit `0480cb05fa188d37ae87e8f4fd8f1aea3711f7ee`，`GPL-2.0-or-later`）自编译的最小静态 `ffmpeg.exe`（`--enable-gpl --enable-version3 --enable-static --disable-autodetect --disable-network --enable-libx264`，整体适用 `GPL-3.0-or-later`）。 |

## 准备发布时

公开源码仓库不提交 FFmpeg 可执行文件或 HEIF 二进制库。正式 GitHub Release（`v1.2.5` 起）的 Windows 解压即用包内已包含 `第三方声明/` 文件夹、`LICENSE` 与 `THIRD_PARTY_NOTICES.md`，并在同一个 Release 页面提供 `rixu-film-<版本>-third-party-sources.zip`，完整托管 `FFmpeg 9.0.3`、`x264`、`pillow-heif 1.8.0`、`libheif 1.23.4`、`libde265 1.1.3`、`x265 4.2` 的未修改上游对应源码、校验清单一并附带构建脚本，以履行 GPLv3 第 6 条与 LGPLv3 第 4 条义务。

安装构建依赖并运行构建脚本后，在同一 Python 环境中指定一个新的空目录，收集该环境的许可原文、SDK 声明、录音署名和文件索引。

```powershell
python tools/collect_notices.py .build/notices --include-heif --ffmpeg-notices .build/ffmpeg-notices
```

本地测试或再分发时，请保留本声明、项目 [LICENSE](LICENSE)、对应 `第三方声明/` 以及与所用二进制完全对应的上游源码与构建说明。
