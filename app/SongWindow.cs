// This WebView has no editor bridge, credentials, or access to the editor profile.
using System;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

internal sealed class SongWindow : Form
{
    const string Home = "https://www.xiagebao.com/";
    const string Hint = "在下歌宝点「下载歌曲」，返回后再确认使用";
    const string UseBrowser = "网页打不开或无法试听时，请点右上角「用浏览器打开」。";
    const long MaxBytes = 32L * 1024 * 1024;
    readonly WebView2 view = new WebView2();
    readonly Label status = new Label();
    readonly Label notice = new Label();
    readonly Button back, refresh, home, leave, external;
    readonly string profile, inbox, start, query;
    CoreWebView2DownloadOperation pending;
    bool closing, oversized;
    int displayVersion;
    ulong navigation;
    string token, name, source;
    internal object Reply { get; private set; }

    internal SongWindow(string profile, string encodedQuery)
    {
        Reply = new { type = "xiagebao", cancelled = true };
        this.profile = Path.Combine(profile, "song-site");
        inbox = Path.Combine(profile, "music-inbox");
        string term = encodedQuery.Length <= 1000 ? Uri.UnescapeDataString(encodedQuery).Trim() : "";
        query = term.Length > 80 || term == "." || term == ".." ? "" : term;
        start = query.Length == 0 ? Home : Home + "s/" + Uri.EscapeDataString(query);
        Text = "下歌宝 · www.xiagebao.com";
        BackColor = Color.FromArgb(32, 32, 35);
        ForeColor = Color.White;
        Font = new Font("Microsoft YaHei UI", 10);
        StartPosition = FormStartPosition.CenterParent;
        Size area = Screen.FromPoint(Cursor.Position).WorkingArea.Size;
        Size = new Size(area.Width * 4 / 5, area.Height * 4 / 5);
        MinimumSize = new Size(710, 450);
        ShowInTaskbar = MinimizeBox = false;
        var bar = new TableLayoutPanel { Dock = DockStyle.Top, RowCount = 1, ColumnCount = 6,
            Padding = new Padding(9, 5, 9, 5), Height = Font.Height + 38 };
        for (int i = 0; i < 6; i++)
            bar.ColumnStyles.Add(i == 3 ? new ColumnStyle(SizeType.Percent, 100) : new ColumnStyle(SizeType.AutoSize));
        back = Tool("后退", delegate { if (view.CanGoBack) view.GoBack(); });
        refresh = Tool("刷新", delegate { view.Reload(); });
        home = Tool("首页", delegate { view.CoreWebView2.Navigate(Home); });
        leave = Tool("返回编辑器", delegate { Close(); });
        external = Tool("用浏览器打开", delegate {
            if (closing || pending != null) return;
            // Send only the original search term. Never open a URL supplied by the page.
            Reply = new { type = "xiagebao", external = true, query = query };
            Close();
        });
        external.BackColor = Color.FromArgb(245, 199, 126);
        external.ForeColor = Color.FromArgb(42, 30, 12);
        status.Dock = DockStyle.Fill;
        status.AutoEllipsis = true;
        status.TextAlign = ContentAlignment.MiddleCenter;
        status.ForeColor = Color.FromArgb(245, 199, 126);
        status.Text = "正在打开下歌宝…";
        bar.Controls.AddRange(new Control[] { back, refresh, home, status, external, leave });
        back.Enabled = refresh.Enabled = home.Enabled = false;
        view.Dock = DockStyle.Fill;
        var privacy = new Label {
            Dock = DockStyle.Bottom, TextAlign = ContentAlignment.MiddleCenter,
            Height = 2 * Font.Height + 10, ForeColor = Color.FromArgb(210, 208, 201),
            Text = "用浏览器打开后，5 分钟内会接收「下载」文件夹中的下歌宝 MP3，来源不明时请核对。"
        };
        notice.Dock = DockStyle.Fill;
        notice.TextAlign = ContentAlignment.MiddleCenter;
        notice.BackColor = Color.FromArgb(26, 27, 29);
        notice.Text = "正在连接下歌宝…\r\n\r\n" + UseBrowser;
        Controls.Add(notice);
        Controls.Add(view);
        Controls.Add(bar);
        Controls.Add(privacy);
    }

    static Button Tool(string text, EventHandler handler)
    {
        var button = new Button { Text = text, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink,
            FlatStyle = FlatStyle.Flat, BackColor = Color.FromArgb(53, 53, 55), Padding = new Padding(6, 0, 6, 0) };
        button.FlatAppearance.BorderSize = 0;
        button.Click += handler;
        return button;
    }

    static bool IsSite(string value)
    {
        Uri u;
        return Uri.TryCreate(value, UriKind.Absolute, out u) && u.Scheme == "https" &&
            u.IsDefaultPort && u.UserInfo.Length == 0 && (u.Host == "www.xiagebao.com" || u.Host == "xiagebao.com");
    }

    static bool DownloadUri(string value)
    {
        // MP3s can be delivered by a CDN or Blob. We never fetch a supplied URL ourselves.
        if (value.StartsWith("blob:", StringComparison.Ordinal)) return IsSite(value.Substring(5));
        Uri u;
        return Uri.TryCreate(value, UriKind.Absolute, out u) && u.Scheme == "https" &&
               u.UserInfo.Length == 0 && u.IsDefaultPort && !u.IsLoopback;
    }

    // Keep help and cancellation available even when WebView2 never paints a page.
    void ShowNotice(string message)
    {
        notice.Text = message + "\r\n\r\n" + UseBrowser;
        notice.Visible = true;
        notice.BringToFront();
    }

    async void WatchLoad(int version)
    {
        await Task.Delay(10000);
        if (closing || IsDisposed || displayVersion != version || pending != null) return;
        status.Text = "下歌宝响应较慢";
        // A verification page can be interactive before navigation finishes.
        if (notice.Visible) ShowNotice("还没有加载出网页，可以刷新重试。");
    }

    async void CheckPage(CoreWebView2 core, int version, bool verification)
    {
        // Only a boolean is returned. Do not inspect search results, requests or credentials.
        const string visible = @"Boolean(document.body && (document.body.innerText.trim() ||
            Array.from(document.querySelectorAll('iframe,video,audio,input,button,canvas')).some(e=>
              e.offsetWidth > 0 && e.offsetHeight > 0)))";
        for (int i = 0; i < 3; i++) {
            if (i != 0) await Task.Delay(i == 1 ? 1500 : 4500);
            if (closing || IsDisposed || displayVersion != version || pending != null) return;
            string result;
            try { result = await core.ExecuteScriptAsync(visible); }
            catch (Exception) { result = "false"; }
            if (closing || IsDisposed || displayVersion != version || pending != null) return;
            if (result == "true") {
                notice.Visible = false;
                status.Text = verification ? "请在网页中完成验证，或改用浏览器" : Hint;
                return;
            }
            if (i == 1) {
                status.Text = verification ? "网站验证页未显示" : "网页没有显示内容";
                ShowNotice(status.Text + "，可以刷新重试。");
            }
        }
    }

    protected override async void OnShown(EventArgs args)
    {
        base.OnShown(args);
        WatchLoad(++displayVersion);
        try {
            Directory.CreateDirectory(inbox);
            var environment = await CoreWebView2Environment.CreateAsync(null, profile);
            if (closing) return;
            await view.EnsureCoreWebView2Async(environment);
            if (closing) return;
            var core = view.CoreWebView2;
            // Chromium may stage bytes in its default download folder before DownloadStarting.
            // Keep these temporary files apart from both the user's Downloads and the inbox.
            string staging = Path.Combine(profile, "downloads");
            Directory.CreateDirectory(staging);
            core.Profile.DefaultDownloadFolderPath = staging;
            var settings = core.Settings;
            settings.IsWebMessageEnabled = settings.AreHostObjectsAllowed = false;
            settings.IsPasswordAutosaveEnabled = settings.IsGeneralAutofillEnabled = false;
            settings.AreDevToolsEnabled = settings.AreDefaultContextMenusEnabled = false;
            settings.AreDefaultScriptDialogsEnabled = settings.AreBrowserAcceleratorKeysEnabled = false;
            core.LaunchingExternalUriScheme += (s, e) => e.Cancel = true;
            core.PermissionRequested += (s, e) => {
                e.State = CoreWebView2PermissionState.Deny;
                e.Handled = true;
            };
            core.NavigationStarting += (s, e) => {
                e.Cancel = !IsSite(e.Uri);
                if (closing || pending != null) return;
                if (e.Cancel) { status.Text = "仅允许在下歌宝内选歌"; return; }
                navigation = e.NavigationId;
                status.Text = "正在加载下歌宝…";
                if (notice.Visible) ShowNotice(status.Text);
                WatchLoad(++displayVersion);
            };
            core.DOMContentLoaded += (s, e) => {
                if (!closing && pending == null && e.NavigationId == navigation)
                    notice.Visible = false;
            };
            core.NavigationCompleted += (s, e) => {
                if (closing || pending != null || e.NavigationId != navigation) return;
                int version = ++displayVersion;
                back.Enabled = view.CanGoBack;
                if (e.HttpStatusCode == 403) {
                    status.Text = "请在网页中完成验证，或改用浏览器";
                    CheckPage(core, version, true);
                } else if (e.HttpStatusCode >= 400 || !e.IsSuccess) {
                    // A browser navigation to an attachment ends before the DownloadStarting event.
                    if (e.WebErrorStatus == CoreWebView2WebErrorStatus.OperationCanceled ||
                        e.WebErrorStatus == CoreWebView2WebErrorStatus.ConnectionAborted) {
                        CheckPage(core, version, false);
                        return;
                    }
                    status.Text = "网页加载失败";
                    ShowNotice("没有连上下歌宝，请检查网络或刷新重试。");
                } else CheckPage(core, version, false);
            };
            core.NewWindowRequested += (s, e) => {
                e.Handled = true;
                string target = e.Uri;
                if (!closing && e.IsUserInitiated && IsSite(target))
                    BeginInvoke((Action)delegate { if (!closing && pending == null) core.Navigate(target); });
            };
            core.DownloadStarting += Download;
            core.ProcessFailed += (s, e) => {
                if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.BrowserProcessExited ||
                    e.ProcessFailedKind == CoreWebView2ProcessFailedKind.RenderProcessExited)
                    Failed();
            };
            refresh.Enabled = home.Enabled = true;
            core.Navigate(start);
        } catch (Exception) { Failed(); }
    }

    void Failed()
    {
        if (closing) return;
        ++displayVersion;
        status.Text = "内置窗口不可用";
        back.Enabled = refresh.Enabled = home.Enabled = false;
        ShowNotice("无法启动内置网页。");
    }

    void Download(object sender, CoreWebView2DownloadStartingEventArgs e)
    {
        // No default save dialog or downloads outside this one ephemeral inbox.
        e.Handled = true;
        e.Cancel = true;
        if (closing || pending != null) return;
        var operation = e.DownloadOperation;
        string page = view.CoreWebView2.Source;
        try {
            if (!IsSite(page) || !DownloadUri(operation.Uri) ||
                !String.Equals(Path.GetExtension(e.ResultFilePath), ".mp3", StringComparison.OrdinalIgnoreCase)) {
                status.Text = "只接收 MP3，请点歌曲页面的「下载歌曲」";
                return;
            }
            if (operation.TotalBytesToReceive > MaxBytes) {
                status.Text = "歌曲超过 32 MB，请换一首";
                return;
            }
            var match = Regex.Match(new Uri(page).AbsolutePath, @"^/music/([0-9]{1,20})/?$");
            source = match.Success ? Home + "music/" + match.Groups[1].Value : "";
            name = Regex.Replace(Path.GetFileNameWithoutExtension(e.ResultFilePath), @"[\p{Cc}\p{Cf}]", "").Trim();
            token = Guid.NewGuid().ToString("N");
            e.ResultFilePath = Path.Combine(inbox, token + ".mp3");
            pending = operation;
            ++displayVersion;
            notice.Visible = false;
            oversized = false;
            pending.BytesReceivedChanged += Progress;
            pending.StateChanged += Changed;
            leave.Text = "取消下载";
            status.Text = "正在接收歌曲…";
            back.Enabled = refresh.Enabled = home.Enabled = external.Enabled = false;
            e.Cancel = false;
        } catch (Exception) {
            pending = null;
            status.Text = "无法接收歌曲，请重试";
        }
    }

    void Progress(object sender, object args)
    {
        if (closing || pending != sender) return;
        long count = pending.BytesReceived;
        if (count > MaxBytes || pending.TotalBytesToReceive > MaxBytes) {
            oversized = true;
            pending.Cancel();
            return;
        }
        long total = (long)pending.TotalBytesToReceive.GetValueOrDefault();
        status.Text = "正在接收歌曲    " + (total > 0 ? (count * 100 / total) + "%" : (count / 1048576d).ToString("0.0") + " MB");
    }

    void Changed(object sender, object args)
    {
        if (closing || pending != sender || pending.State == CoreWebView2DownloadState.InProgress) return;
        var operation = pending;
        pending = null;
        operation.BytesReceivedChanged -= Progress;
        operation.StateChanged -= Changed;
        if (!oversized && operation.State == CoreWebView2DownloadState.Completed &&
            operation.BytesReceived > 0 && operation.BytesReceived <= MaxBytes) {
            Reply = new { type = "xiagebao", token = token, name = name, source = source };
            BeginInvoke((Action)Close);
            return;
        }
        status.Text = oversized ? "歌曲超过 32 MB，请换一首" : "下载中断，请重新选择";
        leave.Text = "返回编辑器";
        home.Enabled = refresh.Enabled = external.Enabled = true;
        back.Enabled = view.CanGoBack;
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        closing = true;
        try { if (pending != null) pending.Cancel(); }
        catch (COMException) { }
        base.OnFormClosing(e);
    }
}
