"""PelicanBench CLI entry point."""
import argparse
import getpass
import json
import os
from pathlib import Path
import sys
import tempfile
import webbrowser


def configure():
    from providers import CONFIG
    import custom_api
    print("1  离线演示    2  本机 Magpie    3  OpenAI 兼容 Chat Completions    4  Anthropic Messages")
    choice=input("选择连接方式 [1]  ").strip() or "1"
    if choice not in ("1","2","3","4"):
        raise ValueError("未识别的选项。")
    config={"mode":{"1":"demo","2":"magpie","3":"custom","4":"custom"}[choice]}
    if config["mode"]=="custom":
        config["protocol"]="openai" if choice=="3" else "anthropic"
        config["base_url"]=input("接口根地址，含版本路径，如 https://example.org/v1。请勿填入密钥  ").strip()
        models=[]
        while True:
            model=input("模型 ID（留空结束）  ").strip()
            if not model:break
            vision=input("该型号支持图片输入吗？[y/N]  ").strip().lower()=="y"
            models.append({"id":model,"name":model,"vision":vision})
        config["models"]=models
        if choice=="3" and input("改用 max_completion_tokens 字段吗？[y/N]  ").strip().lower()=="y":
            config["token_field"]="max_completion_tokens"
        custom_api.catalog(config)
        if not any(x["vision"] for x in models) or len(models)<2:
            print("未配置独立的看图评委。可以先测客观题，绘图将只做技术检查。")
    if CONFIG.exists() and input("已存在本机连接设置，确认替换吗？[y/N]  ").strip().lower()!="y":
        print("原配置已保留。")
        return
    with tempfile.NamedTemporaryFile("w",encoding="utf8",dir=CONFIG.parent,prefix=".local-",suffix=".tmp",delete=False) as f:
        json.dump(config,f,ensure_ascii=False,indent=2)
    os.replace(f.name,CONFIG)
    print("配置保存在 pelican.local.json。运行 python start.py 启动。")


def main():
    cli=argparse.ArgumentParser(description="PelicanBench · 模型对照测试")
    cli.add_argument("--configure",action="store_true",help="设置模型连接，不保存密钥")
    cli.add_argument("--check",action="store_true",help="检查依赖与配置，不访问模型 API")
    cli.add_argument("--no-browser",action="store_true",help="输出本机地址，不自动打开浏览器")
    cli.add_argument("--demo",action="store_true",help="本次使用离线演示，忽略本机配置")
    args=cli.parse_args()
    if sys.version_info<(3,11):raise ValueError("请使用 Python 3.11 或以上版本。")
    if args.demo:os.environ["PELICAN_OFFLINE_DEMO"]="1"
    try:
        import PIL
        import preview,providers,custom_api
    except ModuleNotFoundError as err:
        raise ValueError("依赖不完整，请在项目目录执行 python -m pip install -r requirements.txt") from err
    if args.configure:
        configure()
        return
    if args.check:
        print(f"Python {sys.version.split()[0]}  ·  Pillow {PIL.__version__}  ·  {providers.LABEL}")
        if providers.MODE=="invalid":raise ValueError("pelican.local.json 无效。")
        if providers.MODE=="custom":custom_api.catalog(providers.SETTINGS)
        try:
            _,_,chrome=preview.runtime()
            print("已找到 Node.js 和 Playwright。"+("已发现系统浏览器。" if chrome else "请确保已执行 npx playwright install chromium。"))
        except ValueError as err:
            print("真实绘图需要额外组件。",err)
        return
    if providers.MODE=="custom" and not os.environ.get("PELICAN_API_KEY") and custom_api.requires_key(providers.SETTINGS):
        if sys.stdin.isatty():
            os.environ["PELICAN_API_KEY"]=getpass.getpass("本次运行的 API Key（隐藏输入，不写入文件）  ").strip()
        else:print("缺少 PELICAN_API_KEY，请在终端运行 python start.py。")
    import bench
    bench.serve(open_browser=not args.no_browser)


if __name__=="__main__":
    try:main()
    except (OSError,ValueError,EOFError) as exc:
        print(f"启动失败。{exc}",file=sys.stderr)
        raise SystemExit(1)
    except KeyboardInterrupt:pass
