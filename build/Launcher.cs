using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
internal static class Launcher {
    [DllImport("user32.dll",CharSet=CharSet.Unicode)]
    static extern int MessageBox(IntPtr owner,string text,string caption,uint flags);
    [STAThread] static int Main(string[] args) {
        try {
            string root=AppDomain.CurrentDomain.BaseDirectory;
            string options="-B -X utf8 server.py";
            if(args.Length==1 && args[0]=="--self-test") options+=" --self-test";
            var config=new ProcessStartInfo(Path.Combine(root,@"runtime\pythonw.exe"),options) {
                WorkingDirectory=root,UseShellExecute=false,CreateNoWindow=true,
                RedirectStandardError=true,StandardErrorEncoding=System.Text.Encoding.UTF8
            };
            using (var child=Process.Start(config)){
                string error=child.StandardError.ReadToEnd();
                child.WaitForExit();
                if(child.ExitCode!=0) throw new Exception(error.Length>0 ? error : "退出码 "+child.ExitCode);
            }
            return 0;
        } catch(Exception e) {
            if(args.Length==0) MessageBox(IntPtr.Zero,"请先完整解压软件。\n"+e.Message,"PCS 7 Upgrade Toolkit",16);
            return 1;
        }
    }
}
