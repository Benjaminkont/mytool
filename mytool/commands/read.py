"""在终端阅读 Markdown；需要图形时生成本地浏览器预览。"""
import webbrowser
from base64 import b64encode
from hashlib import sha256
from html import escape
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.etree import ElementTree

from markdown_it import MarkdownIt
from rich.markdown import Markdown

from mytool.console import console

# 页面默认禁止联网。只有点击 Mermaid 按钮后，才在隔离的子页面内加载固定版本。
MERMAID_JS = 'https://cdn.jsdelivr.net/npm/mermaid@11.12.0/dist/mermaid.min.js'


def _svg(source: str) -> str | None:
    """把独立的 SVG 元素作为图片展示，而不是把文档里的 HTML 当成页面代码执行。"""
    try:
        root = ElementTree.fromstring(source.strip())
    except ElementTree.ParseError:
        return None
    if root.tag not in ('svg', '{http://www.w3.org/2000/svg}svg'):
        return None
    if root.tag == 'svg':
        root.set('xmlns', 'http://www.w3.org/2000/svg')
    data = b64encode(ElementTree.tostring(root, encoding='utf-8')).decode('ascii')
    return f'<img alt="SVG 图" src="data:image/svg+xml;base64,{data}">'


def _diagram(source: str) -> str:
    """每个图独立渲染；即使离线、加载失败或语法有误，也保留可阅读的源码。"""
    code = escape(source)
    # 子页面没有同源权限，不能读取外层文档。源码只进入文本节点，不拼进脚本。
    frame = f'''<meta charset="utf-8"><button>联网加载 Mermaid 并渲染此图</button>
<pre>{code}</pre><script>
const button=document.querySelector('button'), pre=document.querySelector('pre');
button.onclick=async()=>{{button.disabled=true;try{{
 await new Promise((ok,fail)=>{{let s=document.createElement('script');s.src='{MERMAID_JS}';
 s.onload=ok;s.onerror=fail;document.head.append(s)}});
 mermaid.initialize({{startOnLoad:false,securityLevel:'strict'}});
 const result=await mermaid.render('diagram',pre.textContent);
 pre.innerHTML=result.svg;button.remove();
}}catch{{button.textContent='渲染失败，下面保留源码；点击重试';button.disabled=false}}}};
</script>'''
    return f'<iframe title="Mermaid 图" sandbox="allow-scripts" referrerpolicy="no-referrer" srcdoc="{escape(frame, quote=True)}"></iframe>'


def _page(source: str, path: Path) -> str:
    """生成浏览器预览。相对图片路径从原文档目录解析，而不是从预览文件目录解析。"""
    md = MarkdownIt('commonmark', {'html': True}).enable('table')
    fence = md.renderer.rules['fence']

    def render_fence(tokens, idx, options, env):
        token = tokens[idx]
        language = token.info.strip().split()[:1]
        if language == ['mermaid']:
            return _diagram(token.content)
        if language == ['svg']:
            image = _svg(token.content)
            if image:
                return image
        return fence(tokens, idx, options, env)

    md.renderer.rules['fence'] = render_fence
    md.renderer.rules['html_block'] = lambda ts, i, *_: _svg(ts[i].content) or escape(ts[i].content)
    md.renderer.rules['html_inline'] = lambda ts, i, *_: escape(ts[i].content)
    # 单行 <svg>...</svg> 可能被解析成一整段行内标记，而非 html_block。
    tokens = md.parse(source)
    for token in tokens:
        if token.type == 'inline' and token.content.lstrip().startswith('<svg'):
            image = _svg(token.content)
            if image:
                token.type = 'svg_image'
                token.content = image
    md.renderer.rules['svg_image'] = lambda ts, i, *_: ts[i].content
    body = md.renderer.render(tokens, md.options, {})
    return f'''<!doctype html><html lang="zh"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src file: data:; style-src 'unsafe-inline'; script-src 'unsafe-inline' {MERMAID_JS}; frame-src 'self' about:; object-src 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer">
<base href="{escape(path.parent.as_uri().rstrip('/') + '/')}"><title>{escape(path.name)}</title>
<style>body{{max-width:54rem;margin:auto;padding:2rem;font:17px/1.65 system-ui}}pre,blockquote{{background:#f4f5f7;padding:1em;overflow:auto}}img{{max-width:100%}}iframe{{width:100%;height:26rem;border:1px solid #ccc}}table{{border-collapse:collapse}}td,th{{border:1px solid #bbb;padding:.4em}} </style>
<main>{body}</main></html>'''


def read(filename: str, *, browser: bool = False) -> None:
    """读取 UTF-8 文档。默认使用 Rich 排版，--browser 则打开可显示图形的本地 HTML。"""
    path = Path(filename).expanduser().resolve()
    try:
        source = path.read_text(encoding='utf-8-sig')
        if not browser:
            console.print(Markdown(source))
            return
        folder = Path.home() / '.cache' / 'mytool' / 'read'
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        # 按原文档路径复用预览；重新阅读时更新内容，避免每次打开都留一个副本。
        preview = folder / (sha256(str(path).encode()).hexdigest() + '.html')
        html = _page(source, path)
        with NamedTemporaryFile(dir=folder, mode='w', encoding='utf-8', delete=False) as file:
            tmp = Path(file.name)
            try:
                file.write(html)
                file.flush()
                tmp.replace(preview)
            finally:
                tmp.unlink(missing_ok=True)
        print(f'本地预览：{preview}')
        if not webbrowser.open(preview.as_uri()):
            print('未能启动浏览器，请手动打开上面的文件。')
    except UnicodeDecodeError as exc:
        raise RuntimeError(f'文件不是 UTF-8 文本：{path}') from exc
    except OSError as exc:
        raise RuntimeError(f'读取文档或保存预览失败：{exc}') from exc
