using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;
using System.Windows.Automation;
internal static class CfcReader {
    delegate bool WinEnum(IntPtr h, IntPtr arg);
    [DllImport("user32.dll")] static extern bool EnumWindows(WinEnum p, IntPtr a);
    [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr h,WinEnum p,IntPtr a);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h,StringBuilder text,int count);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr h,StringBuilder text,int count);
    [DllImport("user32.dll")] static extern IntPtr GetParent(IntPtr h);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h,out uint id);

    static string Text(IntPtr h,bool cls=false) {
        var buf=new StringBuilder(512);
        if(cls) GetClassName(h,buf,512); else GetWindowText(h,buf,512);
        return buf.ToString();
    }
    static string Cell(string text) {
        return (text??"").Replace('\t',' ').Replace('\n',' ').Replace('\r',' ').Trim();
    }
    static void ReadList(IntPtr h,string title,List<object> lists) {
        var root=AutomationElement.FromHandle(h);
        var views=root.FindAll(TreeScope.Descendants,new OrCondition(
            new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.List),
            new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.DataGrid),
            new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.Table)));
        var groups=new List<AutomationElement>();
        foreach(AutomationElement view in views) groups.Add(view);
        if(groups.Count==0) groups.Add(root);
        foreach(AutomationElement view in groups){
            var items=view.FindAll(TreeScope.Descendants,new OrCondition(
                new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.ListItem),
                new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.DataItem)));
            if(items.Count==0) continue;
            var header=new List<string>();
            foreach(AutomationElement cell in view.FindAll(TreeScope.Descendants,
                new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.HeaderItem)))
                header.Add(Cell(cell.Current.Name));
            var rows=new List<string>();
            foreach(AutomationElement item in items){
                if(rows.Count>=10000) break;
                var fields=new List<string>();
                foreach(AutomationElement field in item.FindAll(TreeScope.Children,Condition.TrueCondition))
                    fields.Add(Cell(field.Current.Name));
                string name=Cell(item.Current.Name);
                // Some list views expose column zero on the item and only subitems as children.
                if(fields.Count>0 && header.Count==fields.Count+1 && name.Length>0 && name!=fields[0])
                    fields.Insert(0,name);
                string line=fields.Count>1?string.Join("\t",fields.ToArray()):name;
                if(line.Trim().Length>0) rows.Add(line);
            }
            if(rows.Count>0) lists.Add(new {title=title,headers=header,rows=rows,count=items.Count});
        }
    }
    [STAThread] static int Main(){
        Console.OutputEncoding=new UTF8Encoding(false);
        var frames=new List<IntPtr>();
        var pids=new HashSet<uint>();
        var windows=new List<object>();
        var lists=new List<object>();
        var warnings=new List<string>();
        EnumWindows((h,a)=>{
            if(IsWindowVisible(h) && Regex.IsMatch(Text(h),@"^CFC(?:$|\s*[-–]|\s+(?:Chart|Reference|Search|Find)\b)",RegexOptions.IgnoreCase)){
                frames.Add(h);
                uint id;GetWindowThreadProcessId(h,out id);pids.Add(id);
            }
            return true;
        },IntPtr.Zero);
        EnumWindows((h,a)=>{
            uint id;GetWindowThreadProcessId(h,out id);
            if(!pids.Contains(id)||!IsWindowVisible(h)) return true;
            string title=Text(h);
            if(!frames.Contains(h)&&!Regex.IsMatch(title,@"(Reference Data|Cross.Reference|Find|Search|交叉引用|查找|块清单)",RegexOptions.IgnoreCase)) return true;
            var charts=new List<string>();
            EnumChildWindows(h,(child,arg)=>{
                if(IsWindowVisible(child)&&Text(GetParent(child),true)=="MDIClient"){
                    string name=Text(child);
                    if(name.Length>0) charts.Add(name);
                }
                return true;
            },IntPtr.Zero);
            windows.Add(new {title=title,charts=charts});
            try {ReadList(h,title,lists);}
            catch(Exception e){warnings.Add(title+" · "+e.Message);}
            return true;
        },IntPtr.Zero);
        Console.Write(new JavaScriptSerializer { MaxJsonLength=16777216 }.Serialize(new {windows=windows,lists=lists,warnings=warnings}));
        return 0;
    }
}
