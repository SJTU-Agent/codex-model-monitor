import AppKit
import ApplicationServices
import Carbon.HIToolbox
import Foundation
import Darwin

// This helper owns one hotkey only while the original client is frontmost.
// No global key event tap, clipboard, synthetic input, model call, or client relaunch.
private let appPath="/Applications/ChatGPT.app"
private let folder=URL(fileURLWithPath:CommandLine.arguments[0]).standardizedFileURL.deletingLastPathComponent()
private let shortcut=EventHotKeyID(signature:0x4D47524B,id:1)
private let mods=UInt32(optionKey)
private let key=UInt32(kVK_ANSI_M)
private let nc=NSWorkspace.shared.notificationCenter
private func selectedHost() -> NSRunningApplication? {
    guard let a=NSWorkspace.shared.frontmostApplication,a.bundleIdentifier=="com.openai.codex",
        a.isActive,!a.isTerminated,a.bundleURL?.standardizedFileURL.path==appPath else{return nil}
    return a
}
private func read(_ el:AXUIElement,_ name:String)->CFTypeRef? {
    var out:CFTypeRef?
    guard AXUIElementCopyAttributeValue(el,name as CFString,&out) == .success else {return nil}
    return out
}
private func string(_ e:AXUIElement,_ k:String) -> String {
    let x=read(e,k)
    return (x as? String) ?? (x as? URL)?.absoluteString ?? ""
}
struct Meta:Encodable {
    var title=""
    var docs=[String]()
    var access=false
}
private func hostDoc(_ s:String)->String? {
    guard s.utf8.count<2048, var u=URLComponents(string:s),
        ["app","codex"].contains(u.scheme ?? ""),u.user==nil,u.password==nil else{return nil}
    u.query=nil
    if !(u.fragment ?? "").hasPrefix("/"){u.fragment=nil}
    return u.string
}
private func focused(_ pid:pid_t)->AXUIElement? {
    guard AXIsProcessTrusted() else{return nil}
    let app=AXUIElementCreateApplication(pid)
    AXUIElementSetMessagingTimeout(app,0.14)
    guard let f=read(app,"AXFocusedWindow"),CFGetTypeID(f)==AXUIElementGetTypeID() else{return nil}
    let w=f as! AXUIElement
    guard string(w,"AXRole")=="AXWindow",string(w,"AXSubrole") != "AXDialog",
       (read(w,"AXMinimized") as? Bool) != true,
       (read(w,"AXSheets") as? [AXUIElement] ?? []).isEmpty else{return nil}
    return w
}
private func inspect(_ w:AXUIElement?)->Meta {
    guard let w=w else{return Meta()}
    let title=string(w,"AXTitle")
    var item=Meta(title:title.count<=500 ? title : "",access:true)
    for prop in ["AXDocument","AXURL"] {
        if let u=hostDoc(string(w,prop)){item.docs.append(u)}
    }
    // The outer application document is sufficient. Do not descend into
    // document contents, editors, browser tabs, messages or the input box.
    var budget=74
    func identify(_ e:AXUIElement,_ depth:Int)->String? {
        if depth>13 || budget==0{return nil}
        budget-=1
        let role=string(e,"AXRole")
        if role=="AXWebArea" {return hostDoc(string(e,"AXURL"))}
        guard ["AXWindow","AXGroup","AXSplitGroup","AXScrollArea","AXLayoutArea","AXTabGroup"].contains(role),
             let list=read(e,"AXChildren") as? [AXUIElement] else{return nil}
        for kid in list.prefix(12) {if let u=identify(kid,depth+1){return u}}
        return nil
    }
    if let doc=identify(w,0){item.docs.append(doc)}
    return item
}
private struct Grant:Decodable {
    let port:Int
    let ticket:String
    let match:String
}
private func panel(_ g:Grant)->URL? {
    guard (1024...65535).contains(g.port),g.ticket.count==43,
        g.ticket.range(of:"^[A-Za-z0-9_-]{43}$",options:.regularExpression) != nil else{return nil}
    var inner=URLComponents()
    inner.scheme="http";inner.host="127.0.0.1";inner.port=g.port;inner.path="/"
    inner.queryItems=[URLQueryItem(name:"view",value:"shortcut")]
    inner.fragment="hk."+g.ticket
    guard let local=inner.url?.absoluteString,
        let escaped=local.addingPercentEncoding(withAllowedCharacters:.alphanumerics) else{return nil}
    return URL(string:"codex://browser?url="+escaped)
}
private func request(_ meta:Meta)->Grant? {
    let py=(FileManager.default.isExecutableFile(atPath: folder.deletingLastPathComponent().appendingPathComponent("python/bin/python3").path) ? folder.deletingLastPathComponent().appendingPathComponent("python/bin/python3").path : "/opt/homebrew/bin/python3"), file=folder.appendingPathComponent("route.py")
    let p=Process(),i=Pipe(),o=Pipe()
    p.executableURL=URL(fileURLWithPath:py)
    p.arguments=["-I","-B","-S",file.path,"--pipe"]
    p.environment=["HOME":NSHomeDirectory(),"PATH":"/usr/bin:/bin:/opt/homebrew/bin"]
    p.currentDirectoryURL=folder
    p.standardInput=i;p.standardOutput=o;p.standardError=FileHandle.nullDevice
    do{
        var b=try JSONEncoder().encode(meta);b.append(10)
        try p.run()
        try i.fileHandleForWriting.write(contentsOf:b)
        try i.fileHandleForWriting.close()
        let end=ProcessInfo.processInfo.systemUptime+2.5
        while p.isRunning && ProcessInfo.processInfo.systemUptime<end {Thread.sleep(forTimeInterval:0.008)}
        if p.isRunning{p.terminate();return nil}
        guard p.terminationStatus==0 else{return nil}
        let data=o.fileHandleForReading.readDataToEndOfFile()
        if data.count>1024{return nil}
        return try JSONDecoder().decode(Grant.self,from:data)
    }catch{return nil}
}
private var active:EventHotKeyRef?
private var handler:EventHandlerRef?
private var busy=false,last:Double = -100
private var listeners:[NSObjectProtocol]=[]
private var prev=""
private func status(_ value:String){
    guard prev != value else{return}
    prev=value
    let s="\(getpid()) \(value) \(Int(Date().timeIntervalSince1970))\n"
    try? s.write(to:folder.appendingPathComponent("health"),atomically:true,encoding:.utf8)
}
private func options()->NSWorkspace.OpenConfiguration {
    let o=NSWorkspace.OpenConfiguration()
    o.createsNewApplicationInstance=false
    o.activates=false
    o.promptsUserIfNeeded=false
    o.addsToRecentItems=false
    return o
}
private func present(_ g:Grant,pid:pid_t,window:AXUIElement?,title:String){
    guard let current=selectedHost(),current.processIdentifier==pid,let app=current.bundleURL,
        let u=panel(g) else{busy=false;return}
    if let old=window{
        guard let now=focused(pid),CFEqual(old,now),title==string(now,"AXTitle")
         else{busy=false;status("window-changed");return}
    }
    // The URL has no instruction, new-chat command, thread navigation or prompt.
    NSWorkspace.shared.open([u],withApplicationAt:app,configuration:options()){result,error in
        DispatchQueue.main.async{
            busy=false
            if selectedHost()==nil{update();return}
            guard error==nil,result?.processIdentifier==pid else{status("delivery-failed");return}
            status(["title","document"].contains(g.match) ? "sent-to-view":"sent-picker")
        }
    }
}
private func onPress(){
    let now=ProcessInfo.processInfo.systemUptime
    guard let current=selectedHost(),!busy,now-last>0.55 else{return}
    last=now;busy=true
    let id=current.processIdentifier
    let w=focused(id),info=inspect(w)
    status("matching")
    DispatchQueue.global(qos:.userInitiated).async{
        let grant=request(info)
        DispatchQueue.main.async{
            guard let g=grant else{busy=false;status("matching-failed");return}
            present(g,pid:id,window:w,title:info.title)
        }
    }
}
private func bind()->OSStatus {
    return RegisterEventHotKey(key,mods,shortcut,GetApplicationEventTarget(),0,&active)
}
private func unbind(){
    if let k=active{UnregisterEventHotKey(k);active=nil}
}
private func update(){
    guard selectedHost() != nil else{unbind();status("standby");return}
    if active==nil{
        let result=bind()
        if result != noErr {status("unavailable");return}
    }
    status(AXIsProcessTrusted() ? "ready":"picker-only")
}
private func matchesEvent(_ e:EventRef?) -> Bool {
    guard let event=e,GetEventClass(event)==UInt32(kEventClassKeyboard),GetEventKind(event)==UInt32(kEventHotKeyPressed) else{return false}
    var tag=EventHotKeyID()
    let rc=GetEventParameter(event,EventParamName(kEventParamDirectObject),EventParamType(typeEventHotKeyID),nil,
        MemoryLayout<EventHotKeyID>.size,nil,&tag)
    return rc == noErr && tag.signature==shortcut.signature && tag.id==shortcut.id
}
private var spec=EventTypeSpec(eventClass:OSType(kEventClassKeyboard),eventKind:UInt32(kEventHotKeyPressed))
#if SELF_TEST
private var n=0
let app=NSApplication.shared
app.setActivationPolicy(.prohibited)
private let r=InstallEventHandler(GetApplicationEventTarget(),{_,event,_ in
    guard matchesEvent(event) else{return OSStatus(eventNotHandledErr)}
    n+=1;return noErr
},1,&spec,nil,&handler)
precondition(r==noErr)
private let registered=bind()
print("macOS registration",registered)
precondition(registered==noErr)
func simulate(_ id:UInt32) {
    var tag=EventHotKeyID(signature:0x4D47524B,id:id)
    var test:EventRef?
    precondition(CreateEvent(nil,UInt32(kEventClassKeyboard),UInt32(kEventHotKeyPressed),0,0,&test)==noErr)
    guard let test=test else{fatalError()}
    defer{ReleaseEvent(test)}
    precondition(SetEventParameter(test,UInt32(kEventParamDirectObject),UInt32(typeEventHotKeyID),MemoryLayout<EventHotKeyID>.size,&tag)==noErr)
    _=SendEventToEventTarget(test,GetApplicationEventTarget())
}
simulate(2);precondition(n==0)
simulate(1);precondition(n==1)
unbind()
private let config=options()
precondition(!config.createsNewApplicationInstance && !config.activates && !config.addsToRecentItems)
private let fixture=Grant(port:55501,ticket:String(repeating:"a",count:43),match:"title")
private let u=panel(fixture)!
private let parts=URLComponents(url:u,resolvingAgainstBaseURL:false)!
precondition(parts.host=="browser" && parts.path.isEmpty && parts.fragment==nil && parts.queryItems?.count==1)
precondition(!u.absoluteString.contains("#") && !u.absoluteString.contains("prompt"))
precondition(parts.queryItems?.first?.value=="http://127.0.0.1:55501/?view=shortcut#hk."+fixture.ticket)
precondition(panel(Grant(port:42,ticket:fixture.ticket,match:"title"))==nil && panel(Grant(port:57600,ticket:"#invalid",match:"title"))==nil)
print("self events, URL encoding, frontmost gate and no launch in test OK, AX",AXIsProcessTrusted())
#else
let app=NSApplication.shared
app.setActivationPolicy(.prohibited)
umask(0o077)
private let lock=open(folder.appendingPathComponent("lock").path,O_CREAT|O_RDWR|O_NOFOLLOW,0o600)
guard lock>=0,flock(lock,LOCK_EX|LOCK_NB)==0 else{exit(0)}
guard InstallEventHandler(GetApplicationEventTarget(),{_,event,_ in
    guard matchesEvent(event) else{return OSStatus(eventNotHandledErr)}
    onPress();return noErr
},1,&spec,nil,&handler)==noErr else{status("handler-failed");exit(1)}
for id in [NSWorkspace.didActivateApplicationNotification,NSWorkspace.didTerminateApplicationNotification,
           NSWorkspace.didWakeNotification,NSWorkspace.sessionDidBecomeActiveNotification,NSWorkspace.activeSpaceDidChangeNotification] {
    listeners.append(nc.addObserver(forName:id,object:nil,queue:.main) { _ in
        update()
        DispatchQueue.main.asyncAfter(deadline:.now()+0.16){update()}
    })
}
listeners.append(nc.addObserver(forName:NSWorkspace.sessionDidResignActiveNotification,object:nil,queue:.main){_ in
    unbind();status("standby")
})
update()
app.run()
#endif
