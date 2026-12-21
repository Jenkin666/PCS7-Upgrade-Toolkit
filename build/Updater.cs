// Bootstraps a side-by-side update on installations that predate the Settings page updater.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Windows.Forms;

static class USBUpdate {
    const string Title = "PCS 7 Upgrade Toolkit · @BASE@ → @TARGET@";
    const string PatchHash = "@PATCH_HASH@";
    const string RuntimeHash = "@RUNTIME_HASH@";
    static string Hash(string file){
        using(var input=File.OpenRead(file))
        using(var sha=SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(input)).Replace("-","").ToLowerInvariant();
    }
    static string SelectFolder(){
        using(var dlg=new OpenFileDialog()){
            dlg.Title="请选择工程电脑上 v@BASE@ 目录内的 PCS7_Upgrade.exe";
            dlg.Filter="PCS 7 Upgrade Toolkit|PCS7_Upgrade.exe";
            dlg.FileName="PCS7_Upgrade.exe";
            dlg.CheckFileExists=true;
            if(dlg.ShowDialog()!=DialogResult.OK)return null;
            return Path.GetDirectoryName(dlg.FileName);
        }
    }
    [STAThread] static int Main(string[] args) {
        bool batch=args.Length==2 && args[0]=="--install";
        try {
            if(args.Length!=0 && !batch) return 2;
            string patch=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"update.zip");
            if(!File.Exists(patch)||Hash(patch)!=PatchHash)
                throw new Exception("请完整解压补丁。update.zip 缺失或与更新助手不匹配。");
            string root=batch?Path.GetFullPath(args[1]):SelectFolder();
            if(String.IsNullOrEmpty(root))return 0;
            string python=Path.Combine(root,@"runtime\python.exe");
            string launcher=Path.Combine(root,"PCS7_Upgrade.exe");
            if(!File.Exists(launcher)||!File.Exists(python)||Hash(python)!=RuntimeHash)
                throw new Exception("所选目录不是完整的 v@BASE@ 安装目录。");
            foreach(var p in Process.GetProcessesByName("PCS7_Upgrade")){
                using(p){
                    try {
                        if(String.Equals(p.MainModule.FileName,launcher,StringComparison.OrdinalIgnoreCase))
                            throw new IOException("请先在旧版网页右上角选择「退出」，等待旧程序关闭后再试。");
                    } catch(InvalidOperationException) { if(!p.HasExited)throw; }
                }
            }
            if(!batch && MessageBox.Show("原目录\n"+root+"\n\n将在旁边新建 v@TARGET@，复制设置和标定。旧版及运行记录原样保留。\n\n请确认任务已结束、旧版已退出，继续升级？",
                Title,MessageBoxButtons.OKCancel,MessageBoxIcon.Information)!=DialogResult.OK)return 0;
            string script;
            using(var stream=Assembly.GetExecutingAssembly().GetManifestResourceStream("upgrade.py"))
            using(var sr=new StreamReader(stream,Encoding.UTF8)){script=sr.ReadToEnd();}
            var info=new ProcessStartInfo(python,"-I -B -X utf8 - \""+patch+"\" "+PatchHash){
                WorkingDirectory=root,UseShellExecute=false,CreateNoWindow=true,
                RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true,
                StandardOutputEncoding=Encoding.UTF8,StandardErrorEncoding=Encoding.UTF8
            };
            string output;
            using(var child=Process.Start(info)){
                var bytes=new UTF8Encoding(false).GetBytes(script);
                child.StandardInput.BaseStream.Write(bytes,0,bytes.Length);
                child.StandardInput.Close();
                output=child.StandardOutput.ReadToEnd().Trim();
                string error=child.StandardError.ReadToEnd();
                child.WaitForExit();
                if(child.ExitCode!=0)throw new Exception(error.Trim());
            }
            if(!batch)MessageBox.Show("升级成功。请从以下新目录启动 PCS7_Upgrade.exe\n\n"+output+
                "\n\n先进行「核对高亮行」测试。如需回退，退出新版后打开原目录即可。",Title);
            else Console.WriteLine(output);
            return 0;
        } catch(Exception e){
            if(!batch)MessageBox.Show(e.Message,Title,MessageBoxButtons.OK,MessageBoxIcon.Error);
            else Console.Error.WriteLine(e.Message);
            return 1;
        }
    }
}
