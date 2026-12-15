"""将模型输出转成独立的静态或动画预览。原始文档永远不由测试页面直接打开。"""
import base64
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

BASE = Path(__file__).resolve().parent
NODE_DIR = Path.home() / '.cache/codex-runtimes/codex-primary-runtime/dependencies/node'


def _system_browser():
    if sys.platform == 'win32':
        roots = (os.environ.get(key) for key in (
            'ProgramFiles', 'ProgramW6432', 'ProgramFiles(x86)', 'LOCALAPPDATA'))
        candidates = [
            Path(root) / suffix
            for root in roots if root
            for suffix in ('Google/Chrome/Application/chrome.exe',
                           'Microsoft/Edge/Application/msedge.exe')
        ]
        names = ('chrome.exe', 'msedge.exe')
    elif sys.platform == 'darwin':
        candidates = [
            root / f'{name}.app/Contents/MacOS/{name}'
            for root in (Path('/Applications'), Path.home() / 'Applications')
            for name in ('Google Chrome', 'Microsoft Edge', 'Chromium')
        ]
        names = ('google-chrome', 'microsoft-edge', 'chromium')
    else:
        candidates = []
        names = ('google-chrome', 'google-chrome-stable', 'microsoft-edge',
                 'microsoft-edge-stable', 'chromium', 'chromium-browser')

    for candidate in candidates:
        if candidate.is_file():
            return candidate
    for name in names:
        if executable := shutil.which(name):
            return Path(executable).absolute()
    return None


def runtime():
    """定位 Node、Playwright 包及系统浏览器。浏览器为 None 时使用 Playwright 的 Chromium。"""
    local_playwright = BASE / 'node_modules/playwright'
    cached_playwright = NODE_DIR / 'node_modules/playwright'
    cached_node = NODE_DIR / 'bin' / ('node.exe' if sys.platform == 'win32' else 'node')
    path_node = shutil.which('node')

    if (local_playwright / 'package.json').is_file():
        playwright = local_playwright
        node = Path(path_node).absolute() if path_node else cached_node
    else:
        playwright = cached_playwright
        node = cached_node if cached_node.is_file() or not path_node else Path(path_node).absolute()

    if not (node.is_file() and (playwright / 'package.json').is_file()):
        raise ValueError('缺少预览组件。请安装 Node.js 20+，并在项目目录运行 npm ci。')

    chrome = None if os.environ.get('PLAYWRIGHT_BROWSERS_PATH') else _system_browser()
    return node, playwright, chrome


def runtime_env(playwright, chrome):
    """浏览器子进程只继承操作系统路径和缓存定位所需的变量。"""
    env = {key: value for key, value in os.environ.items() if key.upper() in {
        'PATH', 'SYSTEMROOT', 'TEMP', 'TMP', 'TMPDIR', 'HOME', 'USERPROFILE',
        'HOMEPATH', 'HOMEDRIVE', 'LOCALAPPDATA', 'PROGRAMFILES', 'PROGRAMW6432',
        'PROGRAMFILES(X86)', 'APPDATA', 'WINDIR', 'SYSTEMDRIVE', 'COMSPEC',
        'XDG_CACHE_HOME'}}
    env['BENCH_PLAYWRIGHT'] = str(playwright)
    if chrome is not None:
        env['BENCH_BROWSER'] = str(chrome)
    if browsers_path := os.environ.get('PLAYWRIGHT_BROWSERS_PATH'):
        env['PLAYWRIGHT_BROWSERS_PATH'] = (
            '0' if browsers_path == '0' else str(BASE / Path(browsers_path).expanduser()))
    return env


def extract(text, animated):
    blocks = re.findall(r'^\s*' + chr(96)*3 + r'(?:html|xml|svg)?[ \t]*\r?\n(.*?)^\s*' + chr(96)*3 + r'[ \t]*\r?$', text, re.S | re.I | re.M)
    candidates = [s.strip() for s in blocks if re.search(r'<(?:html|svg|body|!doctype)\b', s, re.I)]
    doc = max(candidates, key=len) if candidates else text.strip()
    if animated:
        markup = re.search(r'(?is)(?:<!doctype\s+html[^>]*>\s*)?<html\b.*?</html\s*>', doc)
        if markup:
            doc = markup.group()
        if not re.search(r'<svg\b|createElementNS\s*\(|<canvas\b',doc,re.I):
            raise ValueError('未找到 SVG 或画布，请查看模型原文。')
        if not re.search(r'</(?:svg|html|script|canvas)\s*>',doc,re.I):
            raise ValueError('页面代码可能不完整，已保存原文。')
    else:
        svg = re.search(r'(?is)<svg\b.*</svg\s*>',doc)
        if not svg:
            raise ValueError('没有完整的 SVG，已保存原文。')
        doc = svg.group()
        try:
            if '<!ENTITY' in doc.upper() or '<!DOCTYPE' in doc.upper():
                raise ValueError('含文档类型或实体声明，未自动预览。')
            if ET.fromstring(doc).tag != '{http://www.w3.org/2000/svg}svg':
                raise ValueError('缺少标准 SVG 命名空间，请检查原文。')
        except ET.ParseError as exc:
            raise ValueError('SVG 语法无效，已保存原文。') from exc
    if len(doc.encode()) > 600000:
        raise ValueError('代码超过预览大小上限，已保存原文。')
    return doc


def render(text, kind, destination):
    from PIL import Image, ImageChops
    moving = kind in ('motion','scene')
    code = extract(text,kind == 'motion')
    if kind == 'scene':
        src=base64.b64encode(code.encode('utf-8')).decode('ascii')
        code='<style>body{margin:0}img{display:block;width:100vw;height:100vh;object-fit:contain}</style><img src="data:image/svg+xml;base64,'+src+'">'
    node, playwright, chrome = runtime()
    env = runtime_env(playwright, chrome)
    with tempfile.TemporaryDirectory(prefix='model-preview-') as temp:
        try:
            proc = subprocess.run([str(node),str(BASE/'capture.cjs'),temp],env=env,
                cwd=temp,input=json.dumps({'source':code,'motion':moving},ensure_ascii=False).encode('utf8'),
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                timeout=40,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        except subprocess.TimeoutExpired as exc:
            raise ValueError('离线渲染超时。原始回答已保留。') from exc
        if proc.returncode or not (Path(temp)/'times.json').exists():
            raise ValueError('离线浏览器未完成渲染。请检查原始代码和浏览器环境。'
                             '如未安装 Chrome 或 Edge，请运行 npx playwright install chromium。')
        marks=json.loads((Path(temp)/'times.json').read_text())
        frames=[]
        for k in range(len(marks)):
            with Image.open(Path(temp)/f'{k}.png') as im:
                frames.append(im.convert('RGB'))
        if all(v[0]==v[1] for v in frames[0].getextrema()) and all(im.getbbox()==frames[0].getbbox() and im.getextrema()==frames[0].getextrema() for im in frames[1:]):
            raise ValueError('预览是纯色画面，请检查页面尺寸或原始回答。')
        different = moving and any(ImageChops.difference(frames[0],im).getbbox() for im in frames[1:])
        durations=[max(20,min(500,b-a)) for a,b in zip(marks,marks[1:])]+[80]
        clip_ms=sum(durations) if moving else 0
        if different:
            frames[0].save(destination,format='WEBP',save_all=True,append_images=frames[1:],
                           duration=durations,method=2,quality=87,loop=0)
        else:
            frames[0].save(destination,format='WEBP',lossless=True)
        return {'motion':bool(different),'clip_ms':clip_ms, 'has_svg':kind=='scene' or bool(re.search(r'<svg\b',code,re.I))}
