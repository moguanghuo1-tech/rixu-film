// Standalone Windows host. The launcher owns the local server and the disposable profile.
using System;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

internal sealed class JournalWindow : Form
{
    [DllImport("user32.dll")]
    static extern bool SetProcessDpiAwarenessContext(IntPtr context);
    [DllImport("user32.dll")]
    static extern bool SetProcessDPIAware();
    [DllImport("dwmapi.dll")]
    static extern int DwmSetWindowAttribute(IntPtr hwnd, int attribute, ref int value, int length);

    readonly WebView2 view = new WebView2();
    readonly Uri home;
    readonly string profile;
    readonly bool smoke;
    BrowserSongReceiver browserSong;
    bool ready, stopping, checking, fullscreen, choosingSong;
    int result = 1;
    Rectangle oldBounds;
    FormWindowState oldState;

    [STAThread]
    static int Main(string[] args)
    {
        Uri url;
        if (args.Length < 2 || args.Length > 3 || (args.Length == 3 && args[2] != "--smoke") ||
            !Uri.TryCreate(args[0], UriKind.Absolute, out url) || url.Scheme != "http" ||
            url.Host != "127.0.0.1" || url.UserInfo != "" || url.AbsolutePath.Length < 3 ||
            !url.AbsolutePath.EndsWith("/") || String.IsNullOrWhiteSpace(args[1])) return 2;
        try {
            try { SetProcessDpiAwarenessContext(new IntPtr(-4)); }
            catch (EntryPointNotFoundException) { SetProcessDPIAware(); }
            Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            using (var form = new JournalWindow(url, Path.GetFullPath(args[1]), args.Length == 3)) {
                Application.Run(form);
                return form.result;
            }
        } catch (Exception) { return 3; }
    }

    JournalWindow(Uri url, string userDataFolder, bool test)
    {
        home = url;
        profile = userDataFolder;
        smoke = test;
        Text = "日序 · Rixu 1.2.4";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        BackColor = Color.FromArgb(18, 19, 20);
        AutoScaleMode = AutoScaleMode.None;
        MinimumSize = new Size(960, 680);
        Rectangle area = Screen.PrimaryScreen.WorkingArea;
        Size = new Size(area.Width * 9 / 10, area.Height * 9 / 10);
        StartPosition = FormStartPosition.CenterScreen;
        if (smoke) {
            ShowInTaskbar = false;
            Opacity = 0;
            StartPosition = FormStartPosition.Manual;
            Location = new Point(-32000, -32000);
        }
        view.Dock = DockStyle.Fill;
        view.DefaultBackgroundColor = BackColor;
        Controls.Add(view);
    }

    protected override bool ShowWithoutActivation { get { return smoke; } }

    protected override async void OnShown(EventArgs args)
    {
        base.OnShown(args);
        try {
            int dark = 1;
            DwmSetWindowAttribute(Handle, 20, ref dark, sizeof(int));
            Task startup = OpenEditor();
            if (await Task.WhenAny(startup, Task.Delay(40000)) != startup) { Finish(4); return; }
            await startup;
        } catch (Exception) { Finish(5); }
    }

    async Task OpenEditor()
    {
        Directory.CreateDirectory(profile);
        var env = await CoreWebView2Environment.CreateAsync(null, profile);
        await view.EnsureCoreWebView2Async(env);
        var core = view.CoreWebView2;
        core.Profile.PreferredColorScheme = CoreWebView2PreferredColorScheme.Dark;
        core.Settings.AreDevToolsEnabled = false;
        core.Settings.AreDefaultContextMenusEnabled = false;
        core.Settings.AreBrowserAcceleratorKeysEnabled = false;
        core.Settings.IsStatusBarEnabled = false;
        core.Settings.IsBuiltInErrorPageEnabled = false;
        core.Settings.IsPasswordAutosaveEnabled = false;
        core.Settings.IsGeneralAutofillEnabled = false;
        core.Settings.AreDefaultScriptDialogsEnabled = !smoke;
        core.NewWindowRequested += (s, e) => e.Handled = true;
        core.FrameNavigationStarting += (s, e) => e.Cancel = true;
        core.NavigationStarting += (s, e) => e.Cancel = !e.Uri.StartsWith(home.AbsoluteUri, StringComparison.Ordinal);
        core.LaunchingExternalUriScheme += (s, e) => e.Cancel = true;
        core.DownloadStarting += SaveBackup;
        browserSong = new BrowserSongReceiver(this, profile, reply => {
            if (!stopping && !IsDisposed && core.Source.StartsWith(home.AbsoluteUri, StringComparison.Ordinal))
                core.PostWebMessageAsJson(new JavaScriptSerializer().Serialize(reply));
        });
        core.NavigationStarting += (s, e) => { if (!e.Cancel) browserSong.Cancel(); };
        FormClosed += (s, e) => browserSong.Dispose();
        core.WebMessageReceived += (s, e) => {
            if (smoke || stopping || !e.Source.StartsWith(home.AbsoluteUri, StringComparison.Ordinal)) return;
            string message;
            try { message = e.TryGetWebMessageAsString(); }
            catch (ArgumentException) { return; }
            if (message == "xiagebao-browser-cancel") {
                browserSong.Cancel();
                return;
            }
            const string browserPrefix = "xiagebao-browser:";
            if (message.StartsWith(browserPrefix, StringComparison.Ordinal)) {
                if (choosingSong) return;
                try { browserSong.Start(message.Substring(browserPrefix.Length)); }
                catch (Exception) {
                    browserSong.Cancel();
                    core.PostWebMessageAsJson(new JavaScriptSerializer().Serialize(new {
                        type = "xiagebao-browser", error = "无法打开系统浏览器，请试试在应用内选歌。"
                    }));
                }
                return;
            }
            if (message.StartsWith("xiagebao:", StringComparison.Ordinal)) {
                if (choosingSong) return;
                browserSong.Cancel();
                choosingSong = true;
                BeginInvoke((Action)delegate {
                    object reply;
                    try {
                        using (var picker = new SongWindow(profile, message.Substring("xiagebao:".Length))) {
                            picker.ShowDialog(this);
                            reply = picker.Reply;
                        }
                    } catch (Exception) {
                        reply = new { type = "xiagebao", error = "无法打开下歌宝，请重试或换个来源。" };
                    } finally { choosingSong = false; }
                    if (!stopping && !IsDisposed && core.Source.StartsWith(home.AbsoluteUri, StringComparison.Ordinal))
                        core.PostWebMessageAsJson(new JavaScriptSerializer().Serialize(reply));
                });
                return;
            }
            if (message != "gallery-folder") return;
            BeginInvoke((Action)delegate {
                string selected = "";
                try {
                    using (var dialog = new FolderBrowserDialog()) {
                        dialog.Description = "选择保存位置，程序会在此新建一个名为「照片库」的文件夹";
                        dialog.ShowNewFolderButton = true;
                        if (dialog.ShowDialog(this) == DialogResult.OK) selected = dialog.SelectedPath;
                    }
                } catch (Exception) { selected = ""; }
                if (!stopping && !IsDisposed) core.PostWebMessageAsString(selected);
            });
        };
        core.ContainsFullScreenElementChanged += (s, e) => SetFullScreen(core.ContainsFullScreenElement);
        core.ProcessFailed += (s, e) => {
            if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.BrowserProcessExited ||
                e.ProcessFailedKind == CoreWebView2ProcessFailedKind.RenderProcessExited) Finish(6);
        };
        if (smoke) {
            await core.AddScriptToExecuteOnDocumentCreatedAsync(
                "window.addEventListener('error',()=>window.hostPageFailed=true);" +
                "window.addEventListener('unhandledrejection',()=>window.hostPageFailed=true);");
        }
        var loaded = new TaskCompletionSource<bool>();
        core.NavigationCompleted += (s, e) => loaded.TrySetResult(e.IsSuccess);
        core.Navigate(home.AbsoluteUri);
        if (!await loaded.Task) { Finish(7); return; }
        // The HTML may have finished loading before the server has returned the project.
        const string state = @"(()=>{
            if (window.hostPageFailed) return -1;
            if (typeof pid==='undefined' || !pid || !document.querySelector('#savestate.ok')) return 0;
            const blank = document.getElementById('empty');
            return document.querySelector('#galleryDialog') && document.querySelector('#musicDialog') &&
                   typeof openGallery==='function' && typeof selectedTrack==='function' && tracks.length===5 &&
                   PJ.coverTitle==='' && !PJ.showDates && selectedTrack()===null && !document.querySelector('input#music') &&
                   document.querySelector('#fromPhone') && typeof receivePhotos==='function' &&
                   document.querySelectorAll('#themes [data-theme]').length===3 &&
                   document.querySelector('#themes [aria-pressed=true]') &&
                   blank && !blank.hidden && !Object.keys(DATA).length && shots.length===0 &&
                   !document.querySelector('#grid .card') ? 1 : 2;
        })()";
        while (!stopping && !IsDisposed) {
            await Task.Delay(130);
            string status = await core.ExecuteScriptAsync(state);
            if (status == "0") continue;
            if (status != "1" && status != "2") { Finish(8); return; }
            if (smoke) { Finish(status == "1" ? 0 : 9); return; }
            ready = true;
            view.Focus();
            return;
        }
    }

    void SaveBackup(object sender, CoreWebView2DownloadStartingEventArgs e)
    {
        e.Handled = true;
        if (smoke || !String.Equals(Path.GetExtension(e.ResultFilePath), ".json", StringComparison.OrdinalIgnoreCase)) {
            e.Cancel = true;
            return;
        }
        var deferral = e.GetDeferral();
        // Do not run a modal Windows dialog from inside the WebView2 event callback.
        BeginInvoke((Action)delegate {
            try {
                using (var dialog = new SaveFileDialog()) {
                    dialog.Title = "备份分镜";
                    dialog.FileName = Path.GetFileName(e.ResultFilePath);
                    dialog.Filter = "分镜备份 (*.json)|*.json";
                    dialog.DefaultExt = "json";
                    dialog.RestoreDirectory = true;
                    if (dialog.ShowDialog(this) == DialogResult.OK) e.ResultFilePath = dialog.FileName;
                    else e.Cancel = true;
                }
            } catch (Exception) { e.Cancel = true; }
            finally { deferral.Complete(); }
        });
    }

    void SetFullScreen(bool value)
    {
        if (smoke || value == fullscreen) return;
        fullscreen = value;
        if (value) {
            Rectangle screen = Screen.FromControl(this).Bounds;
            oldState = WindowState;
            oldBounds = oldState == FormWindowState.Normal ? Bounds : RestoreBounds;
            WindowState = FormWindowState.Normal;
            FormBorderStyle = FormBorderStyle.None;
            Bounds = screen;
        } else {
            FormBorderStyle = FormBorderStyle.Sizable;
            Bounds = oldBounds;
            WindowState = oldState;
        }
    }

    protected override async void OnFormClosing(FormClosingEventArgs e)
    {
        base.OnFormClosing(e);
        if (stopping || !ready) return;
        e.Cancel = true;
        if (checking) return;
        checking = true;
        try {
            string message = await view.ExecuteScriptAsync(
                "encodeURIComponent(typeof window.canLeaveStudio==='function' ? (window.canLeaveStudio()||'') : '')");
            if (message == "null") { Finish(10); return; }
            string warning = Uri.UnescapeDataString(message.Trim('"'));
            if (warning.Length == 0) Finish(0);
            else MessageBox.Show(this, warning, Text, MessageBoxButtons.OK, MessageBoxIcon.Information);
        } catch (Exception) { Finish(10); }
        finally { checking = false; }
    }

    void Finish(int code)
    {
        if (stopping || IsDisposed) return;
        stopping = true;
        if (browserSong != null) browserSong.Cancel();
        result = code;
        BeginInvoke((Action)Close);
    }
}
