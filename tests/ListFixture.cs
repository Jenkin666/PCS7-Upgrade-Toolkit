using System;
using System.Windows.Forms;
using System.Drawing;
// Read-only integration fixture for the packaged UI Automation reader.
public sealed class ListFixture:Form {
    protected override bool ShowWithoutActivation {get {return true;}}
    [STAThread] static void Main(){
        var form=new ListFixture{Text="CFC - ToolkitListFixture",ShowInTaskbar=false,
            StartPosition=FormStartPosition.Manual,Location=new Point(-7000,-6000),Size=new Size(640,280)};
        var view=new ListView{View=View.Details,Dock=DockStyle.Fill};
        foreach(string col in new[]{"CPU","Chart","Comment","Block","Type"})view.Columns.Add(col,110);
        view.Items.Add(new ListViewItem(new[]{"CPU21","PUMP01","","RUN","CH_DI"}));
        view.Items.Add(new ListViewItem(new[]{"CPU21","PUMP02","sample","STOP","CH_DO"}));
        form.Controls.Add(view);
        form.Shown+=(s,e)=>{view.Items[0].Selected=true;};
        var timer=new Timer{Interval=9000};
        timer.Tick+=(s,e)=>{timer.Stop();form.Close();};
        timer.Start();
        Application.Run(form);
    }
}
