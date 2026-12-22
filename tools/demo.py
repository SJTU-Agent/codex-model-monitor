"""Bundle the actual panel and the UI test data as a completely offline HTML file."""
from pathlib import Path

root = Path(__file__).resolve().parents[1]
assets = root / 'runtime' / 'inside'
page = (assets / 'index.html').read_text()
styles = (assets / 'screen.css').read_text()
panel = (assets / 'checks.js').read_text() + '\n' + (assets / 'ui.js').read_text()
fixture = (root / 'tests' / 'example.cjs').read_text()
# Isolate storage and networking from the start, even on a browser's file: origin.
demo = """
(() => {
  const api = (() => {
    __FIXTURE__
    return {snapshot, coverage};
  })();
  const storage = { setItem() {}, removeItem() {}, getItem() { return null } };
  const localStorage = storage, sessionStorage = storage;
  const location = {hash:'', search:''};
  const fetch = async path => {
    const url = new URL(path, 'https://example.invalid');
    const q = url.searchParams;
    if (url.pathname==='/api/coverage') return {ok:true,json:api.coverage};
    if (url.pathname==='/api/changes') return {ok:true,json:async()=>({
      root:q.get('thread'),main:2,children:3,paired:3,skipped:0,findings:[]
    })};
    if (url.pathname==='/api/live') return {ok:true,json:async()=>api.snapshot(
        q.get('follow')==='1'?'':q.get('thread'), q.get('round'))};
    throw Error('Unexpected demo endpoint');
  };
  __PANEL__
})();
""".replace('__FIXTURE__', fixture).replace('__PANEL__', panel)
csp = """<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'none'; base-uri 'none'; form-action 'none'">"""
page = page.replace('<link rel="icon" href="mark.svg">', csp)
page = page.replace('<link rel="stylesheet" href="screen.css">', '<style>'+styles+'main{max-width:540px;margin:auto}</style>')
page = page.replace('<script src="checks.js" defer></script>', '').replace('<script src="ui.js" defer></script>', '').replace('</body>', '<script>'+demo+'</script></body>')
page = page.replace('<title>模型监控</title>', '<title>模型监控 · 离线演示</title>')
page = page.replace('<h1>模型监控</h1>', '<h1>模拟演示</h1>').replace('本机只读 · 无额外请求', '离线演示 · 模拟数据')
page = page.replace("'实时'", "'离线'")
path = root / 'build' / 'demo.html'
path.parent.mkdir(exist_ok=True)
path.write_text(page)
print('Offline demo written to build/demo.html')
