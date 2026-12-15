"""离线浏览器集成测试。预览只写入临时目录，使用本机回环地址作外部图片占位。"""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import tempfile, threading, sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import preview,vision

hits=[]
class LocalAsset(BaseHTTPRequestHandler):
    def do_GET(self):
        hits.append(self.path)
        self.send_response(204)
        self.end_headers()

with tempfile.TemporaryDirectory() as tmp,ThreadingHTTPServer(('127.0.0.1',0),LocalAsset) as server:
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        target=Path(tmp)/'scene.webp'
        svg=('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 300">'
             '<circle cx="120" cy="120" r="40" fill="#123456"><animate attributeName="cx" '
             'values="120;270;120" dur="2s" repeatCount="indefinite"/></circle>'
             '<text x="312" y="270">123456</text></svg>')
        meta=preview.render(svg,'scene',target)
        audit=vision.audit(svg,'scene',target,{'code':'123456'})
        assert meta['motion'] and meta['has_svg'] and audit['valid'],(meta,audit)
        assert len(vision.frames(target,'scene'))==6
        print('SVG motion preview passed',audit['frames'],'frames',flush=True)
        html=f'<html><body>{svg}<img src="http://127.0.0.1:{server.server_port}/fixture.png"></body></html>'
        assert vision.audit(html,'motion',None)['score']==0
        # Verify the browser isolation independently of the earlier source check.
        meta=preview.render(html,'motion',Path(tmp)/'isolated.webp')
        assert meta['motion'] and not hits,(meta,hits)
        print('external asset requests',len(hits),flush=True)
    finally:server.shutdown()
