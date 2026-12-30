# 参与日序

欢迎提交问题和小范围改进。复现问题时，请用几张无个人信息的图片建立临时作品，说明 Windows 版本、日序版本、操作步骤、预期和实际结果。涉及隐私或访问控制的问题请先看 [安全反馈](SECURITY.md)。

## 在本地验证

按照 [README](README.md) 准备 Windows 开发环境，打开 PowerShell 7，在项目根目录执行以下命令。

```powershell
.\.venv\Scripts\python.exe -X utf8 -B app/main.py --check
.\.venv\Scripts\python.exe -X utf8 -B tools/run_tests.py
.\.venv\Scripts\python.exe -X utf8 -B tests/browser-song/test.py
.\.venv\Scripts\python.exe -X utf8 -B tools/check_release.py
```

- `app/main.py` 提供回环编辑服务。`app/studio.py` 维护项目、分镜和渲染，`app/gallery.py` 管理独立照片库。
- `app/web/` 包含桌面编辑器和手机发送页。`app/phone.py` 负责一次只配对一部手机的局域网接收。
- `app/Window.cs` 是桌面宿主。`app/BrowserSongReceiver.cs` 接收系统浏览器的下载，`app/SongWindow.cs` 处理内置选歌窗口，`app/song_link.py` 接收用户粘贴的直链。
- `app/soundtrack.py` 管理音频缓存、试听和署名。接收与试听都不能改动项目配乐，用户选择「使用」后才保存。

测试不要依赖个人作品、外站实时响应或真实下载文件夹。浏览器接收测试使用临时目录和 NTFS 文件流。若修改桌面功能，请构建默认完整版并依次运行以下检查。

```powershell
$exe = (Resolve-Path -LiteralPath '发布\日序 · Rixu-1.2.4.exe').Path
foreach ($test in '--smoke','--check-phone','--check-export') {
    $p = Start-Process -FilePath $exe -ArgumentList $test -WindowStyle Hidden -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw "$test failed ($($p.ExitCode))" }
}
```

## 提交前

1. 一次提交聚焦一个改动。界面调整附匿名截图。功能修复附回归测试。
2. 检查 `git diff --cached`，移除私人路径、日志、音乐下载链接、二维码、令牌、个人媒体和打包产物。运行 `tools/check_release.py` 核对 Git 索引。
3. 说明测试环境与未验证部分。PR 代码应能按 GPL-3.0-only 合并，外部素材需附来源和单独许可。

CI 在 Windows 上安装固定依赖并构建桌面版，不发布可执行文件。没有中文字库时，测试进程会使用备用字体，中文排版仍需在装有中文字体的电脑上检查。
