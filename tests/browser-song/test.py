from pathlib import Path
import tempfile, subprocess, os
base=Path(__file__).resolve().parent
src=(base.parent.parent/'app'/'BrowserSongReceiver.cs').read_text(encoding='utf8')
assert src.count('folder = Downloads();')==1
src=src.replace('folder = Downloads();','folder = Test.Folder;')
assert src.count('using (Process.Start(')==1
src=src.replace('using (Process.Start(new ProcessStartInfo(SearchAddress(encodedQuery)) { UseShellExecute = true })) {}', 'Test.Url=SearchAddress(encodedQuery);')
assert 'Process.Start(' not in src
assert src.count('decision = MessageBox.Show(')==1
src=src.replace('decision = MessageBox.Show(', 'decision = Test.Decide(').replace('clock.Elapsed < TimeSpan.FromMinutes(5)','clock.ElapsedMilliseconds < Test.Timeout')
assert 'MessageBox.Show(' not in src
csc=Path(os.environ['WINDIR'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
with tempfile.TemporaryDirectory(prefix='test-receiver-',dir=base) as temp:
 d=Path(temp)
 (d/'Receiver.cs').write_text(src,'utf8')
 subprocess.run([csc,'/nologo','/target:exe','/platform:x64','/codepage:65001','/r:System.Windows.Forms.dll','/r:System.Drawing.dll','/r:System.Web.Extensions.dll','/out:Check.exe','Receiver.cs',base/'Test.cs'],cwd=d,check=True)
 subprocess.run([d/'Check.exe'],cwd=d,timeout=50,check=True)
