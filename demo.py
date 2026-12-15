"""完全合成的离线样例。图像由本文件的原创 SVG 录制，评语为固定演示数据。"""
import json
import math
from pathlib import Path
import shutil

import vision


def catalog():
    names = ["青湾 · 通过示例", "浅滩 · 失败示例", "演示评委"]
    return dict(source="demo",issue="",models=[
        dict(id=f"demo-{i}", name=name, vision=i==2, efforts=[], demo=True, judge_only=i==2)
        for i,name in enumerate(names)])


def artwork():
    def wheel(x):
        spokes = "".join(f'<path d="M0 0V-100" transform="rotate({30*i})"/>' for i in range(12))
        return f"""<g transform="translate({x} 492)">
          <circle r="108" fill="#fffff9" stroke="#183d3b" stroke-width="14"/>
          <g stroke="#aac6ba" stroke-width="3">{spokes}
          <circle cy="-90" r="7" fill="#ff824d" stroke="none"/>
          <animateTransform attributeName="transform" type="rotate" from="0" to="360" dur="2s" repeatCount="indefinite"/></g>
          <circle r="9" fill="#183d3b"/></g>"""
    def leg(offset, color):
        p=[];foot=[]
        for i in range(33):
            a=math.pi*(i/16+offset)
            dx,dy=36*math.cos(a),36*math.sin(a)
            x,y=round(463+dx,2),round(491+dy,2)
            p.append(f"405,298 {round(470+dx*.55-dy*.4,2)},{round(387+dy*.48,2)} {x},{y} {x+26},{y}")
            foot.append(f"{x} {y}")
        return f"""<polyline points="{p[0]}" fill="none" stroke="{color}" stroke-width="15" stroke-linejoin="round" stroke-linecap="round">
        <animate attributeName="points" values="{';'.join(p)}" dur="1s" repeatCount="indefinite"/></polyline>
        <path d="M-7 10H33" stroke="#163d3c" stroke-width="8" stroke-linecap="round">
        <animateTransform attributeName="transform" type="translate" values="{';'.join(foot)}" dur="1s" repeatCount="indefinite"/></path>"""
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 720" width="960" height="720">
    <rect width="960" height="720" fill="#f8f6e8"/>
    <circle cx="728" cy="173" r="94" fill="#ffd27a"/>
    <path d="M0 373Q150 233 340 373T680 361T1010 331V595H0Z" fill="#d3e7d1"/>
    <path d="M0 440Q200 349 414 449T978 382V602H0Z" fill="#93c8b3"/>
    <rect y="597" width="960" height="123" fill="#e7e6ce"/>
    <path d="M0 602H960" stroke="#497e70" stroke-width="5"/>
    <path d="M0 642H1300" stroke="#fff" stroke-width="6" stroke-dasharray="68 82">
      <animate attributeName="stroke-dashoffset" from="0" to="150" dur="0.5s" repeatCount="indefinite"/></path>
    <text x="50" y="67" font-family="sans-serif" font-size="18" letter-spacing="4" fill="#205b4d">PELICAN  /  DEMO</text>
    <ellipse cx="478" cy="608" rx="314" ry="10" fill="#173b39" opacity=".09"/>
    {wheel(275)}{wheel(669)}{leg(1,"#c56131")}
    <g fill="none" stroke="#177766" stroke-width="13" stroke-linejoin="round" stroke-linecap="round">
    <path d="M275 492L414 355L463 491L275 492M414 355L609 355L463 491M669 492L595 322H555M414 355L403 325"/>
    <path d="M365 325H430" stroke="#153a39" stroke-width="19"/></g>
    <circle cx="463" cy="491" r="27" stroke="#214644" fill="#e6e5cf" stroke-width="7"/>
    <g transform="translate(463 491)"><path d="M-36 0H36" stroke="#284444" stroke-width="9">
    <animateTransform attributeName="transform" type="rotate" from="0" to="360" dur="1s" repeatCount="indefinite"/></path></g>
    {leg(0,"#fb954a")}
    <g stroke="#183d3b" stroke-width="6" stroke-linejoin="round">
     <path d="M273 190Q341 222 395 213Q428 214 425 161C423 96 506 78 525 136L504 163C456 160 492 220 478 262C458 345 349 331 312 247Z" fill="#fffef6"/>
     <path d="M501 138L692 154Q632 246 511 167Z" fill="#ffac51"/>
     <path d="M497 140L692 154L507 163" fill="#ffd27a"/>
     <path d="M375 228Q429 206 478 270L572 310Q579 332 550 322L424 284Q368 285 375 228Z" fill="#e6f1ec"/>
    </g>
    <circle cx="485" cy="129" r="7" fill="#143a39"/>
    </svg>"""


def respond(q,kind,alias):
    if kind=="motion":
        text=artwork()
    elif kind=="candy":
        text="20" if alias=="demo-1" else "21"
    else:
        text=json.dumps(q["expected"],ensure_ascii=False)
    return dict(text=text,status="ok",seconds=0,error="",demo=True)


def render(target):
    shutil.copyfile(Path(__file__).parent/"assets"/"demo.webp",target)
    return dict(motion=True,clip_ms=4000,has_svg=True)


def judge(record,name):
    data=dict(scores=dict(pelican=9,bicycle=9,pose=8,composition=9,errors=8),
              checks=dict(long_beak=True,wheels=True,rider_contact=True,logical_motion=True),
              comment="离线演示使用预设评分。正式测评会向所选评委提交六帧画面。")
    return dict(judge=name,status="ok",version="demo-1",frames=6,called=False,
                **vision.parse(json.dumps(data),"motion"))
