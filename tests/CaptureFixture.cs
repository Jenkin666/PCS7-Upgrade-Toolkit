using System;
using System.Drawing;
using System.Windows.Forms;
using System.Runtime.InteropServices;

class CaptureFixture:Form {
    [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
    protected override bool ShowWithoutActivation {get{return true;}}
    protected override CreateParams CreateParams {
        get {var p=base.CreateParams; p.ExStyle|=0x08000080;return p;}
    }
    [STAThread] static void Main(){
        SetProcessDPIAware();
        using(var f=new CaptureFixture()) {
            f.StartPosition=FormStartPosition.Manual;
            f.AutoScaleMode=AutoScaleMode.None;
            f.FormBorderStyle=FormBorderStyle.None;
            f.ShowInTaskbar=false;
            f.BackColor=Color.FromArgb(31,115,163);
            f.Bounds=new Rectangle(-18000,-12000,640,360);
            f.Controls.Add(new Panel(){Bounds=new Rectangle(120,190,420,160),BackColor=Color.FromArgb(195,108,31)});
            f.Shown+=(s,e)=>{f.Refresh();Console.WriteLine(f.Handle.ToInt64());};
            var timer=new Timer(){Interval=20000};
            timer.Tick+=(s,e)=>f.Close();
            timer.Start();
            Application.Run(f);
        }
    }
}
