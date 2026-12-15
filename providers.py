"""选定连接只在启动时读取一次。没有配置时不接触任何模型或个人资料。"""
import hashlib
import json
import os
from pathlib import Path

import custom_api
import gateway as magpie
import demo

CONFIG = Path(__file__).with_name("pelican.local.json")


def read_config(path=CONFIG):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {"mode":"demo"}
        if not isinstance(data,dict) or data.get("mode") not in ("demo","magpie","custom"):
            raise ValueError
        allowed = {"mode","preferred_model","preferred_judge","effort","protocol","base_url","token_field","models"}
        if set(data)-allowed or any(not isinstance(data.get(k,""),str) for k in ("preferred_model","preferred_judge","effort")):
            raise ValueError
        if data.get("effort","default") not in magpie._EFFORTS:
            raise ValueError
        return data
    except (OSError,ValueError,RecursionError):
        return {"mode":"invalid"}


SETTINGS = {"mode":"demo"} if os.environ.get("PELICAN_OFFLINE_DEMO")=="1" else read_config()
MODE = SETTINGS["mode"]
ROUTE = ("custom-"+hashlib.sha256(json.dumps([SETTINGS.get("protocol"),SETTINGS.get("base_url")]).encode()).hexdigest()[:16]
         if MODE=="custom" else MODE)
LABEL = {"demo":"离线演示","custom":"自定义 API","magpie":"Magpie","invalid":"配置异常"}[MODE]


def discover():
    if MODE=="demo":
        return demo.catalog()
    if MODE=="magpie":
        return magpie.discover()
    if MODE=="custom":
        try:
            result = custom_api.catalog(SETTINGS)
            key=os.environ.get("PELICAN_API_KEY","")
            if not key and custom_api.requires_key(SETTINGS):
                return result | dict(source="blocked",issue="未提供密钥。请通过终端运行 python start.py 并按提示输入，或设置 PELICAN_API_KEY 后重新启动。")
            if key and (not key.isascii() or not key.isprintable() or key.strip()!=key):
                raise ValueError("密钥格式无效，请检查 PELICAN_API_KEY。")
            if len({m["name"] for m in result["models"]}) != len(result["models"]):
                raise ValueError("请给每个自定义模型设置不同的名称。")
            return result
        except ValueError as error:
            return dict(source="blocked",models=[],issue=str(error))
    return dict(source="blocked",models=[],issue="请检查 pelican.local.json 的字段和语法。可先改名备份，再重新启动离线演示。")


def run(*args, **kwargs):
    if MODE=="custom":
        return custom_api.run(SETTINGS,*args,**kwargs)
    if MODE=="magpie":
        return magpie.run(*args,**kwargs)
    raise ValueError("当前模式没有启用网络调用。")
