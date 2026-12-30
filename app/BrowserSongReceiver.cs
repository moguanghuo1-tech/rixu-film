using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Windows.Forms;
using Microsoft.Win32.SafeHandles;

// One user-initiated browser handoff. No directory listing, existing file search,
// browser profile access or automatic music selection. All state lives on the UI thread.
internal sealed class BrowserSongReceiver : IDisposable
{
    const string Home = "https://www.xiagebao.com/";
    const long Limit = 32L * 1024 * 1024;
    readonly Form owner;
    readonly string inbox;
    readonly Action<object> reply;
    readonly Timer poll = new Timer { Interval = 650 };
    readonly Stopwatch clock = new Stopwatch();
    readonly HashSet<string> candidates = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
    FileSystemWatcher watcher;
    string folder;
    readonly HashSet<string> settling = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
    long started;
    bool disposed, prompting;

    internal BrowserSongReceiver(Form owner, string profile, Action<object> reply)
    {
        this.owner = owner;
        this.reply = reply;
        inbox = Path.Combine(profile, "music-inbox");
        poll.Tick += Poll;
    }

    [DllImport("shell32.dll")]
    static extern int SHGetKnownFolderPath(ref Guid id, uint flags, IntPtr user, out IntPtr path);

    static string Downloads()
    {
        Guid id = new Guid("374DE290-123F-4565-9164-39C4925E467B");
        IntPtr path;
        int result = SHGetKnownFolderPath(ref id, 0, IntPtr.Zero, out path);
        try {
            if (result != 0 || path == IntPtr.Zero) throw new IOException();
            return Path.GetFullPath(Marshal.PtrToStringUni(path));
        } finally { Marshal.FreeCoTaskMem(path); }
    }

    static string SearchAddress(string query)
    {
        if (String.IsNullOrEmpty(query) || query.Length > 1000) return Home;
        string word = Uri.UnescapeDataString(query).Trim();
        if (word.Length == 0 || word.Length > 80 || word == "." || word == ".." ||
            Regex.IsMatch(word, @"[\p{Cc}\p{Cf}]")) return Home;
        return Home + "s/" + Uri.EscapeDataString(word);
    }

    internal void Start(string encodedQuery)
    {
        if (disposed) return;
        Cancel();
        try {
            folder = Downloads();
            if (!Directory.Exists(folder) || (File.GetAttributes(folder) & FileAttributes.ReparsePoint) != 0)
                throw new IOException();
            watcher = new FileSystemWatcher(folder, "*.mp3");
            watcher.NotifyFilter = NotifyFilters.FileName;
            watcher.IncludeSubdirectories = false;
            watcher.SynchronizingObject = owner;
            watcher.Created += NewFile;
            watcher.Renamed += NewFile;
            watcher.Error += delegate(object sender, ErrorEventArgs e) {
                if (sender == watcher) Fail("error", "暂时无法接收下载，请再试一次。");
            };
            started = DateTime.UtcNow.ToFileTimeUtc();
            clock.Restart();
            watcher.EnableRaisingEvents = true;
            poll.Start();
        } catch (Exception) {
            Fail("error", "无法读取系统「下载」文件夹的位置，请检查文件夹是否可用。");
            return;
        }
        try {
            using (Process.Start(new ProcessStartInfo(SearchAddress(encodedQuery)) { UseShellExecute = true })) {}
        } catch (Exception) {
            Fail("error", "无法打开下歌宝，请检查默认浏览器后再试。");
        }
    }

    void NewFile(object sender, FileSystemEventArgs e)
    {
        if (watcher != sender || String.IsNullOrEmpty(e.Name) || candidates.Count >= 16) return;
        if (String.Equals(Path.GetExtension(e.Name), ".mp3", StringComparison.OrdinalIgnoreCase) &&
            e.Name == Path.GetFileName(e.Name) && !e.Name.Contains(":"))
            candidates.Add(e.FullPath);
    }

    // First check attributes with a handle that excludes writers. A writer
    // still downloading the file prevents the read-only sharing mode from opening.
    [StructLayout(LayoutKind.Sequential)]
    struct FileIdentity
    {
        public uint attributes, createdLow, createdHigh, accessedLow, accessedHigh;
        public uint modifiedLow, modifiedHigh, volume, sizeHigh, sizeLow, links, idHigh, idLow;
        public long Created { get { return ((long)createdHigh << 32) | createdLow; } }
        public bool Matches(FileIdentity b)
        {
            return volume == b.volume && idHigh == b.idHigh && idLow == b.idLow &&
                Created == b.Created && sizeHigh == b.sizeHigh && sizeLow == b.sizeLow &&
                modifiedHigh == b.modifiedHigh && modifiedLow == b.modifiedLow;
        }
    }

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern SafeFileHandle CreateFile(string path, uint access, FileShare share,
        IntPtr security, FileMode mode, uint flags, IntPtr template);
    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool GetFileInformationByHandle(SafeFileHandle file, out FileIdentity info);

    static SafeFileHandle Open(string path, bool approved)
    {
        // Open the audio only after source matching or manual confirmation.
        return CreateFile(path, approved ? 0x80000000u : 0x80u, FileShare.Read,
                          IntPtr.Zero, FileMode.Open, 0x00200000, IntPtr.Zero); // OPEN_REPARSE_POINT
    }

    bool Eligible(FileIdentity info)
    {
        return info.Created >= started && info.links == 1 &&
            (info.attributes & (uint)(FileAttributes.Directory | FileAttributes.ReparsePoint)) == 0;
    }

    bool Expired()
    {
        if (clock.Elapsed < TimeSpan.FromMinutes(5)) return false;
        Fail("timeout", "接收已满 5 分钟。请重新搜索，并把歌曲另存到系统「下载」文件夹。");
        return true;
    }

    // Windows origin metadata is a convenience hint, not proof. Read at most
    // 8 KiB and never persist a signed URL. Python still checks the audio.
    static bool SiteUrl(string value)
    {
        if (value.StartsWith("blob:", StringComparison.Ordinal)) value = value.Substring(5);
        Uri uri;
        return Uri.TryCreate(value, UriKind.Absolute, out uri) && uri.Scheme == "https" &&
            uri.IsDefaultPort && uri.UserInfo.Length == 0 &&
            (uri.Host == "www.xiagebao.com" || uri.Host == "xiagebao.com");
    }

    static bool SiteDownload(string path)
    {
        try {
            using (var handle = Open(path + ":Zone.Identifier", true)) {
                if (handle.IsInvalid) return false;
                using (var stream = new FileStream(handle, FileAccess.Read)) {
                    if (stream.Length == 0 || stream.Length > 8192) return false;
                    var data = new byte[(int)stream.Length];
                    int pos = 0;
                    while (pos < data.Length) {
                        int n = stream.Read(data, pos, data.Length - pos);
                        if (n <= 0) return false;
                        pos += n;
                    }
                    string zone = null, host = null, refer = null;
                    string[] lines = Encoding.UTF8.GetString(data).TrimStart('\uFEFF').Split('\n');
                    if (lines[0].Trim() != "[ZoneTransfer]") return false;
                    foreach (string line in lines) {
                        if (line.StartsWith("ZoneId=")) zone = line.Substring(7).Trim();
                        if (line.StartsWith("HostUrl=")) host = line.Substring(8).Trim();
                        if (line.StartsWith("ReferrerUrl=")) refer = line.Substring(12).Trim();
                    }
                    return zone == "3" && SiteUrl(!String.IsNullOrEmpty(refer) ? refer : host ?? "");
                }
            }
        } catch (IOException) { return false; }
          catch (UnauthorizedAccessException) { return false; }
    }

    void Poll(object sender, EventArgs e)
    {
        if (watcher == null || Expired() || prompting || candidates.Count == 0) return;
        try {
            if ((File.GetAttributes(folder) & FileAttributes.ReparsePoint) != 0) throw new IOException();
            foreach (string path in new List<string>(candidates)) {
                FileIdentity info;
                bool fromSite;
                using (var handle = Open(path, false)) {
                    if (handle.IsInvalid || !GetFileInformationByHandle(handle, out info)) continue;
                    if (!Eligible(info)) { candidates.Remove(path); continue; }
                    if (info.sizeLow == 0 && info.sizeHigh == 0) continue;
                    // Give the browser one timer tick to finish tagging the file.
                    if (settling.Add(path)) continue;
                    fromSite = SiteDownload(path);
                }
                if (info.sizeHigh != 0 || info.sizeLow > Limit) {
                    Fail("error", "新下载的 MP3 超过 32 MB，请选择较小的版本。");
                    return;
                }
                candidates.Remove(path);
                Receive(path, info, fromSite);
                return;
            }
        } catch (Exception) {
            if (watcher != null) Fail("error", "未能接收歌曲，请确认下载完成后重试。");
        }
    }

    void Receive(string path, FileIdentity info, bool fromSite)
    {
        var current = watcher;
        string label = Regex.Replace(Path.GetFileName(path), @"[\p{Cc}\p{Cf}]", "");
        if (!fromSite) {
            string message = String.Format(
                "这是刚从下歌宝下载的歌曲吗？\n\n{0}\n{1:N0} 字节\n\n请核对文件名和来源。确认后才读取副本，原文件保留。\n回到编辑器点「使用」后才加入影片。",
                label, info.sizeLow);
            DialogResult decision;
            prompting = true;
            try {
                decision = MessageBox.Show(owner, message, "接收浏览器下载的歌曲",
                    MessageBoxButtons.YesNo, MessageBoxIcon.Question, MessageBoxDefaultButton.Button2);
            } finally { prompting = false; }
            if (watcher != current || Expired()) return;
            if (decision != DialogResult.Yes) {
                Fail("rejected", "已取消接收，没有更改配乐。");
                return;
            }
        }
        if ((File.GetAttributes(folder) & FileAttributes.ReparsePoint) != 0) throw new IOException();
        string key = Guid.NewGuid().ToString("N");
        using (var handle = Open(path, true)) {
            FileIdentity verified;
            if (handle.IsInvalid || !GetFileInformationByHandle(handle, out verified) ||
                !Eligible(verified) || !verified.Matches(info)) throw new IOException();
            Directory.CreateDirectory(inbox);
            using (var input = new FileStream(handle, FileAccess.Read))
            using (var output = new FileStream(Path.Combine(inbox, key + ".mp3"), FileMode.CreateNew,
                                               FileAccess.Write, FileShare.None)) {
                input.CopyTo(output);
                if (output.Length != verified.sizeLow) throw new IOException();
            }
        }
        Cancel();
        if (owner.WindowState == FormWindowState.Minimized) owner.WindowState = FormWindowState.Normal;
        owner.Activate();
        reply(new { type = "xiagebao-browser", status = "received", token = key,
                    name = Path.GetFileNameWithoutExtension(label), source = "" });
    }

    void Fail(string status, string reason)
    {
        Cancel();
        reply(new { type = "xiagebao-browser", status = status, error = reason });
    }

    internal void Cancel()
    {
        if (disposed) return;
        poll.Stop();
        clock.Stop();
        var old = watcher;
        watcher = null;
        if (old != null) old.Dispose();
        candidates.Clear();
        settling.Clear();
    }

    public void Dispose()
    {
        if (disposed) return;
        Cancel();
        poll.Dispose();
        disposed = true;
    }
}
