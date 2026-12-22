// User-local launch adapter. NO launch of a desktop app, signals to a host,
// network connections, logging of arguments, model overrides or redirects.
#import <Foundation/Foundation.h>
#include <libproc.h>
#include <spawn.h>
#include <sys/proc_info.h>
#include <sys/wait.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>
#include <signal.h>
#include <errno.h>
#include <mach/mach_time.h>
#ifndef BUNDLE
#define BUNDLE "/Applications/ChatGPT.app/Contents"
#endif
#define CLI BUNDLE "/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"
#define BACKUP BUNDLE "/Resources/codex-cli/bin/codex"
#define MAIN BUNDLE "/MacOS/ChatGPT"
#define HELPER BUNDLE "/Frameworks/Codex Framework.framework/Versions/Current/Helpers/Codex (Aperitif).app/Contents/MacOS/Codex (Aperitif)"
#define PYTHON "/opt/homebrew/bin/python3"
#define NODE BUNDLE "/Resources/cua_node/bin/node_repl"
#define U(s) ((s).fileSystemRepresentation)
static NSString *path(const char *x) { return x ? [NSString stringWithUTF8String:x] : nil; }
static NSString *env(const char *name) { return path(getenv(name)); }
static BOOL same(NSString *x, NSString *y) {
    return x && y && ([x isEqual:y] || [[x stringByResolvingSymlinksInPath] isEqual:y.stringByResolvingSymlinksInPath]);
}
static BOOL own(NSString *file,BOOL dir) {
    struct stat s;
    return file && !lstat(U(file),&s) && s.st_uid==getuid() && !(s.st_mode & 022) &&
           (dir ? S_ISDIR(s.st_mode) : S_ISREG(s.st_mode));
}
static NSString *image(pid_t process) {
    char name[PROC_PIDPATHINFO_MAXSIZE]={0};
    return process>1 && proc_pidpath(process,name,sizeof name)>0 ? path(name) : nil;
}
static pid_t parent(pid_t target) {
    struct proc_bsdinfo info={0};
    return (proc_pidinfo(target,PROC_PIDTBSDINFO,0,&info,sizeof(info))==(int)sizeof(info) &&
        info.pbi_uid==getuid()) ? (pid_t)info.pbi_ppid : 0;
}
static BOOL desktop(pid_t caller) {
    NSString *app=image(caller);
    pid_t top=parent(caller);
    if (!top || !app) return NO;
    return same(app,@MAIN) || (same(app,@HELPER) && same(image(top),@MAIN) && parent(top)>0);
}
static BOOL compatible(BOOL *legacy) {
    NSURL *url=[NSURL fileURLWithPath:@BUNDLE "/Info.plist"];
    NSDictionary *info=[NSDictionary dictionaryWithContentsOfURL:url error:nil];
    *legacy=[info[@"CFBundleVersion"] isEqual:@"46709"];
    return [info[@"CFBundleIdentifier"] isEqual:@"com.openai.codex"] &&
        [info[@"CFBundleExecutable"] isEqual:@"ChatGPT"] && !access(CLI,X_OK) && !access(BACKUP,X_OK);
}
// Only a regular local stdio conversation server. Ignore option values when
// detecting the subcommand. Allow the desktop's two orderings of -c.
static BOOL conversation(int n,char **a) {
    BOOL server=NO, analytics=NO, host=NO;
    for(int i=1;i<n;i++) {
        const char *x=a[i];
        if (!strcmp(x,"-c") || !strcmp(x,"--config")) {
            if (++i>=n) return NO;
            if (!strcmp(a[i],"features.code_mode_host=true")) host=YES;
        } else if (!strcmp(x,"app-server") && !server) server=YES;
        else if (!strcmp(x,"--analytics-default-enabled") && server) analytics=YES;
        else if (!strcmp(x,"--mcp-launch-cwd") || !strcmp(x,"--plugin-mcp-launch-cwd")) {
            i+=3; if (i>=n) return NO;
        } else return NO;
    }
    return server && analytics && host;
}
static BOOL has(int n,char **a,const char *s) {
    for(int i=1;i<n;i++) if (!strcmp(a[i],s)) return YES;
    return NO;
}
static void restorePath(NSString *file,NSString *real) {
    if (same(env("CODEX_CLI_PATH"),file)) unsetenv("CODEX_CLI_PATH");
    if (same(env("CODEX_APP_RUNTIME_CLI_PATH"),file)) setenv("CODEX_APP_RUNTIME_CLI_PATH",U(real),1);
    unsetenv("CODEX_LOCAL_MODEL_MONITOR");
    NSString *old=env("PATH");
    if(!old.length || !file.length) return;
    NSMutableArray *parts=[[old componentsSeparatedByString:@":"] mutableCopy];
    if([parts containsObject:file.stringByDeletingLastPathComponent]) {
        [parts removeObject:file.stringByDeletingLastPathComponent];
        if(![parts containsObject:real.stringByDeletingLastPathComponent]) [parts addObject:real.stringByDeletingLastPathComponent];
        setenv("PATH",[[parts componentsJoinedByString:@":"] UTF8String],1);
    }
}
// Match the bundle's own local git integration, scoped to the same two Sites
// URL prefixes and only in this child. Never read or persist credentials.
static NSString *quoted(NSString *arg) {
    return [NSString stringWithFormat:@"'%@'",[arg stringByReplacingOccurrencesOfString:@"'" withString:@"'\\''"]];
}
static void restoreTools(int n,char **a,NSString *home,NSString *real) {
    setenv("CODEX_APP_RUNTIME_CLI_PATH",U(real),1);
    NSString *fallback=[home stringByAppendingPathComponent:@".cache/codex-runtimes/codex-primary-runtime/dependencies/bin/fallback/git"];
    if (!access(U(fallback),X_OK)) setenv("CODEX_APP_RUNTIME_GIT_PATH",U(fallback),0);
    NSString *num=env("GIT_CONFIG_COUNT") ?: @"0";
    if (!num.length || num.length>6 || [num rangeOfCharacterFromSet:NSCharacterSet.decimalDigitCharacterSet.invertedSet].location!=NSNotFound) return;
    NSInteger count=num.integerValue;
    NSMutableString *cmd=[NSMutableString stringWithFormat:@"!exec %@",quoted(real)];
    for(int j=1;j+1<n;j++) if (!strcmp(a[j],"-c") || !strcmp(a[j],"--config")) {
        NSString *arg=path(a[++j]);
        if(arg && [arg rangeOfString:@"^(chatgpt_base_url|features\\.secret_auth_storage)\\s*=" options:NSRegularExpressionSearch].location!=NSNotFound)
            [cmd appendFormat:@" -c %@",quoted(arg)];
    }
    [cmd appendString:@" git-credential"];
    for (NSString *site in @[@"https://chatgpt.com",@"https://chatgpt-staging.com"]) {
        NSString *prefix=[NSString stringWithFormat:@"%@/backend-api/codex/sites/git/",site];
        for (NSArray *pair in @[@[@"credential",@"helper",@""],@[@"credential",@"helper",cmd],@[@"credential",@"useHttpPath",@"true"],@[@"http",@"followRedirects",@"false"]]) {
            NSString *key=[NSString stringWithFormat:@"%@.%@.%@",pair[0],prefix,pair[1]];
            setenv([[NSString stringWithFormat:@"GIT_CONFIG_KEY_%ld",(long)count] UTF8String],key.UTF8String,1);
            setenv([[NSString stringWithFormat:@"GIT_CONFIG_VALUE_%ld",(long)count] UTF8String],[pair[2] UTF8String],1);
            count++;
        }
    }
    setenv("GIT_CONFIG_COUNT",@(count).stringValue.UTF8String,1);
}

// Only the monitor check gets a deadline. It has no connection to the host's
// stdio, IPC handles or environment beyond HOME + an explicit local PATH.
static BOOL preflight(NSString *base, NSString *home) {
    NSString *script=[base stringByAppendingPathComponent:@"auto/preflight.py"];
    NSString *py=[base stringByAppendingPathComponent:@"python/bin/python3"];
    if(access(U(py),X_OK)) py=@PYTHON;
    if(access(U(py),X_OK) || !own(base,YES) || !own(script.stringByDeletingLastPathComponent,YES) ||
       !own(script,NO) || !access(U([base stringByAppendingPathComponent:@"auto/disabled"]),F_OK) ||
       !access(U([base stringByAppendingPathComponent:@"diagnostics.off"]),F_OK)) return NO;
    pid_t child;
    NSString *h=[@"HOME=" stringByAppendingString:home];
    char *args[]={(char *)U(py),"-I","-B","-S",(char *)U(script),NULL};
    char *vars[]={(char *)h.UTF8String,"PATH=/usr/bin:/bin:/opt/homebrew/bin",NULL};
    posix_spawn_file_actions_t act;
    posix_spawnattr_t opt;
    if(posix_spawn_file_actions_init(&act)) return NO;
    if(posix_spawnattr_init(&opt)) {posix_spawn_file_actions_destroy(&act);return NO;}
    int error=posix_spawnattr_setflags(&opt,POSIX_SPAWN_CLOEXEC_DEFAULT) ||
        posix_spawn_file_actions_addopen(&act,0,"/dev/null",O_RDONLY,0) ||
        posix_spawn_file_actions_addopen(&act,1,"/dev/null",O_WRONLY,0) ||
        posix_spawn_file_actions_addopen(&act,2,"/dev/null",O_WRONLY,0) ||
        posix_spawn(&child,U(py),&act,&opt,args,vars);
    posix_spawn_file_actions_destroy(&act);posix_spawnattr_destroy(&opt);
    if(error) return NO;
    NSTimeInterval end=NSProcessInfo.processInfo.systemUptime+0.9;
    do {
        int st=0;
        pid_t p=waitpid(child,&st,WNOHANG);
        if(p==child) return WIFEXITED(st) && WEXITSTATUS(st)==0;
        if(p<0 && errno!=EINTR) return NO;
        usleep(5000);
    } while(NSProcessInfo.processInfo.systemUptime<end);
    // This is exclusively our own unresponsive, disposable offline check.
    if(waitpid(child,NULL,WNOHANG)==0) {
        kill(child,SIGKILL);
        while(waitpid(child,NULL,0)==-1 && errno==EINTR){}
    }
    return NO;
}
static int route(int n,char **a) {
    NSString *real=!access(CLI,X_OK)?@CLI:@BACKUP;
    NSString *file=image(getpid()) ?: path(a[0]);
    NSString *home=env("HOME");
    NSString *codex=[home stringByAppendingPathComponent:@".codex"];
    NSString *base=[codex stringByAppendingPathComponent:@"model-guard"];
    NSString *observer=[base stringByAppendingPathComponent:@"desktop/codex"];
    BOOL rightHome=home.isAbsolutePath && (!env("CODEX_HOME").length || same(env("CODEX_HOME"),codex));
    BOOL selected=same(env("CODEX_CLI_PATH"),file) || same(env("CODEX_APP_RUNTIME_CLI_PATH"),file);
    BOOL legacy=NO;
    BOOL target=conversation(n,a) && desktop(getppid()) && compatible(&legacy);
    restorePath(file,real);
    if(!target || n>4096) {
        a[0]=(char *)U(real);
        execv(a[0],a);
        return 127;
    }
    char *plus[n+14];
    memcpy(plus,a,sizeof(char*)*(n+1));
    int k=n;
    if(legacy && home.isAbsolutePath) {
        restoreTools(n,a,home,real);
        NSString *cwd=env("CODEX_HOME").length ? env("CODEX_HOME") : codex;
        if(cwd.isAbsolutePath && !access(NODE,X_OK) && !has(n,a,"--mcp-launch-cwd") && !has(n,a,"--plugin-mcp-launch-cwd")) {
            char *dir=(char *)U(cwd);
            char *extra[]={"--plugin-mcp-launch-cwd","unified-computer-use@openai-bundled","cua_repl",dir,
               "--mcp-launch-cwd","node_repl",NODE,dir,"--mcp-launch-cwd","artifact_session",NODE,dir,NULL};
            memcpy(plus+k,extra,sizeof extra);
        }
    }
    if(selected && rightHome && same(file,[base stringByAppendingPathComponent:@"auto/codex"]) &&
       !access(U(observer),X_OK) && preflight(base,home)) {
        plus[0]=(char *)U(observer);
        setenv("CODEX_LOCAL_MODEL_MONITOR","observe-v2",1);
        execv(plus[0],plus);
        unsetenv("CODEX_LOCAL_MODEL_MONITOR");
    }
    plus[0]=(char *)U(real);
    execv(plus[0],plus);
    return 127;
}
#ifndef TEST_LIBRARY
int main(int argc,char **argv) {
    @autoreleasepool {
        @try {return route(argc,argv);}
        @catch (NSException *ex) {
            unsetenv("CODEX_LOCAL_MODEL_MONITOR");
            unsetenv("CODEX_CLI_PATH");
            argv[0]=!access(CLI,X_OK)?CLI:BACKUP;
            execv(argv[0],argv);
            return 127;
        }
    }
}
#endif
