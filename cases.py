"""本地对照题的可复现生成与客观评分。"""

import json
import random
import re


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _logic(variant):
    randomizer = random.Random(variant)
    extra = variant % 3
    round_red = 6 + extra
    square_red = 4 + extra
    square_green = 7 + extra
    person_a, person_b, person_c, person_d = randomizer.sample("甲乙丙丁", 4)
    first, second, third, fourth, fifth = randomizer.sample("ABCDE", 5)
    clock_offset = 1 + extra
    clock_second = 3 + extra
    clock_time = next(
        minute for minute in range(31, 66)
        if minute % 7 == clock_offset and minute % 9 == clock_second
    )
    expected = {
        "摸糖": round_red + 1,
        "口供": person_a,
        "天平": 3,
        "排程": [first, second, third, fourth, fifth],
        "校时": clock_time,
    }
    prompt = f"""请解决五道独立题。只输出一个 JSON 对象，键按「摸糖、口供、天平、排程、校时」排列。摸糖、天平、校时填整数，口供填一个人名，排程填从前到后的五个字母组成的 JSON 数组。不要输出解释、Markdown 或代码围栏。

摸糖：袋里有圆形糖（红色 {round_red} 颗、绿色 3 颗）和方形糖（红色 {square_red} 颗、绿色 {square_green} 颗）。你可以用手摸出形状，每次自由决定取一颗圆的还是方的，但选择同形状的哪一颗时无法辨别其颜色。取出的糖不放回，直到选完都看不到颜色。允许利用已取形状的数量调整下一步。要保证至少取到一颗红糖和一颗绿糖，最坏情况下最少需要取几颗？
口供：{person_a}、{person_b}、{person_c}、{person_d} 中恰有一人换了样品标签，且四句口供恰有一句为真。{person_a}说「{person_c}或{person_d}换了标签」；{person_b}说「{person_d}没换」；{person_c}说「{person_b}换了」；{person_d}说「{person_a}没换」。谁换了标签？
天平：有 {10 + extra} 个外观相同的砝码，恰有一个比其余砝码重，其余等重。可用无砝码的双盘天平，每次两侧放相同数量的待测砝码，可根据前一次结果决定下次怎么放。找出偏重砝码，最坏情况下最少称几次？
排程：A、B、C、D、E 五项检测各做一次，排在五个不同位置。{third}紧挨在{fourth}之前，{first}与{fourth}之间恰有两项检测，{second}早于{third}且不是第一项，{fifth}晚于{first}和{fourth}。求完整顺序。
校时：从 0 分钟开始，设备甲在第 {clock_offset} 分钟首次发信号，以后每隔 7 分钟发一次；设备乙在第 {clock_second} 分钟首次发信号，以后每隔 9 分钟发一次。两者在严格晚于第 30 分钟、且不晚于第 65 分钟时同时发信号。该时刻是第几分钟？"""
    return prompt, expected


def _rules(variant):
    shift = variant % 3
    batch = f"L{4 + shift}"
    other_batch = f"L{8 + shift}"
    threshold = 40 + shift
    records = [
        ("S06", batch, "已验", 1, 14),
        ("S01", batch, "已验", 1, 52),
        ("S02", batch, "已验", 2, 40),
        ("S01", batch, "已验", 2, 28),
        ("S04", batch, "已验", 1, 63),
        ("S03", other_batch, "已验", 3, 22),
        ("S06", batch, "已验", 2, 63),
        ("S07", batch, "已验", 1, 40),
        ("S04", batch, "草稿", 2, 11),
        ("S05", batch, "已验", 1, 28),
        ("S02", batch, "草稿", 3, 84),
        ("S03", batch, "已验", 1, 41),
        ("S08", batch, "草稿", 1, 26),
        ("S04", other_batch, "已验", 4, 35),
        ("S09", batch, "已验", 2, 40),
    ]
    random.Random(variant).shuffle(records)
    newest = {}
    input_rows = []
    for code, row_batch, state, revision, base_loss in records:
        loss = base_loss + shift
        input_rows.append(f"{code}|{row_batch}|{state}|{revision}|{loss}")
        if row_batch == batch and state == "已验" and revision > newest.get(code, (0, 0))[0]:
            newest[code] = (revision, loss)

    expected = {
        "纳入数": len(newest),
        "通过": [],
        "复测": [],
        "合计失重微克": sum(loss for revision, loss in newest.values()),
    }
    for code, (revision, loss) in sorted(newest.items(), key=lambda item: (-item[1][1], item[0])):
        destination = "通过" if loss <= threshold else "复测"
        expected[destination].append({"编号": code, "轮次": revision, "失重微克": loss})
    prompt = f"""按以下规则处理一组虚构材料样品的称重记录。只输出一个 JSON 对象，不要解释、Markdown 或代码围栏。

1. 只保留炉批为 {batch} 且状态为「已验」的记录。按样品编号去重，始终保留轮次最高的一条。
2. 对去重后的样品，失重小于或等于 {threshold} 微克的归入「通过」，其余归入「复测」。
3. 每组先按失重微克从大到小排序，失重相同则按编号的字典顺序从小到大排序。
4. 顶层字段必须且只能按「纳入数、通过、复测、合计失重微克」排列。「纳入数」为去重后分入两组的样品总数，「合计失重微克」为这些样品失重的总和，二者都是整数。
5. 「通过」和「复测」的值都是 JSON 数组，每个成员只含且依次含「编号、轮次、失重微克」。编号为输入中的字符串，轮次和失重为整数。保留编号的前导零。

输入列为 编号|炉批|状态|轮次|失重微克
{chr(10).join(input_rows)}"""
    return prompt, expected


def _context(variant):
    randomizer = random.Random(variant)
    keys = [f"K{number:03d}" for number in randomizer.sample(range(1, 1000), 342)]
    start_line = 8 + variant % 3
    middle_line = 167 + variant % 5
    end_line = 338 - variant % 3
    review_line = 271 + variant % 7
    start, middle, end, review = (keys[line - 1] for line in (
        start_line, middle_line, end_line, review_line
    ))
    special_rows = {
        start_line: (start, "正", middle),
        middle_line: (middle, "正", end),
        end_line: (end, "正", "END"),
        review_line: (review, "正", "END"),
        4: (start, "草", review),
        15: (middle, "废", start),
        42: (end, "草", start),
        144: (start, "废", middle),
        194: (review, "废", end),
        249: (middle, "草", review),
        331: (end, "废", review),
        341: (review, "草", start),
    }
    records = {}
    rows = []
    for line, key in enumerate(keys, 1):
        default = (key, randomizer.choice("正草废"), randomizer.choice(keys))
        index, state, linked = special_rows.get(line, default)
        reading = randomizer.randrange(12, 999)
        lot = f"B{randomizer.randrange(10, 100)}"
        records[line] = (reading, lot)
        rows.append(f"{line:03d}|{index}|{state}|{linked}|{reading:03d}|{lot}")
    expected = {
        "起点批码": records[start_line][1],
        "中继行号": f"{middle_line:03d}",
        "中继读数": records[middle_line][0],
        "终点索引": end,
        "终点批码": records[end_line][1],
        "链上读数合计": sum(records[line][0] for line in (start_line, middle_line, end_line)),
        "复核读数": records[review_line][0],
    }
    prompt = f"""从以下虚构登记簿中提取数据。只使用状态为「正」的记录。

从索引 {start} 的正式记录开始。查它的关联索引，定位中继记录；再查中继的关联索引，定位终点记录。「链上读数合计」是起点、中继、终点三条正式记录的读数之和。另外查索引 {review} 的正式记录，取它的读数作为「复核读数」。复核记录不计入链上的合计。

只输出一个 JSON 对象，字段按「起点批码、中继行号、中继读数、终点索引、终点批码、链上读数合计、复核读数」排列。行号用三字符字符串；批码和索引用原字符串；读数和合计用整数。不要输出解释或代码围栏。

行号|索引|状态|关联索引|读数|批码
{chr(10).join(rows)}"""
    return prompt, expected


_BUILDERS = {"logic": _logic, "rules": _rules, "context": _context}
_FENCE = re.compile(r"^```(?:json)?[^\S\r\n]*\r?\n(.*?)^\s*```[^\S\r\n]*$", re.I | re.M | re.S)
_MISSING = object()


def make(kind: str, variant: int = 0) -> dict:
    """为同一题型和变体返回可复现的题目、答案和输出预算。"""
    prompt, expected = _BUILDERS[kind](variant)
    return {"prompt": prompt, "expected": expected, "limit": 4096}


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"重复字段 {key}")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError(f"无效 JSON 常量 {value}")


def _decode(text):
    try:
        return json.loads(
            text, object_pairs_hook=_unique_object, parse_constant=_reject_constant
        )
    except (ValueError, RecursionError):
        return _MISSING


def _same_structure(expected, actual):
    if type(expected) is not type(actual):
        return False
    if isinstance(expected, dict):
        return list(expected) == list(actual) and all(
            _same_structure(value, actual[key]) for key, value in expected.items()
        )
    if isinstance(expected, list) and expected:
        return all(_same_structure(expected[0], item) for item in actual)
    return True


def _same_value(expected, actual):
    if type(expected) is not type(actual):
        return False
    if isinstance(expected, dict):
        return all(
            _same_value(value, actual.get(key, _MISSING)) for key, value in expected.items()
        )
    if isinstance(expected, list):
        return len(expected) == len(actual) and all(
            _same_value(left, right) for left, right in zip(expected, actual)
        )
    return expected == actual


def _display(value):
    if value is _MISSING:
        return "（缺失）"
    try:
        rendered = _json(value)
    except RecursionError:
        return "（嵌套过深）"
    return rendered if len(rendered) <= 240 else rendered[:239] + "…"


def _check(name, expected, actual):
    return {
        "name": name,
        "ok": _same_value(expected, actual),
        "expected": _display(expected),
        "actual": _display(actual),
    }


def grade(kind: str, expected, text: str) -> dict:
    """分别评分内容和 JSON 格式。围栏内的 JSON 仅用于内容评分。"""
    if kind not in _BUILDERS:
        raise KeyError(kind)
    actual = _decode(text)
    format_ok = _same_structure(expected, actual)
    if actual is _MISSING:
        matches = _FENCE.findall(text)
        if len(matches) == 1:
            actual = _decode(matches[0])
    fields = actual if isinstance(actual, dict) else {}
    checks = []
    for key, value in expected.items():
        candidate = fields.get(key, _MISSING)
        if kind != "rules" or not isinstance(value, list):
            checks.append(_check(key, value, candidate))
            continue
        rows = candidate if isinstance(candidate, list) else []
        row_count = len(rows) if isinstance(candidate, list) else _MISSING
        checks.append(_check(f"{key}组条数", len(value), row_count))
        for index, row in enumerate(value):
            observed_row = rows[index] if index < len(rows) else _MISSING
            checks.append(_check(f"{key}第 {index + 1} 条", row, observed_row))
    return {
        "passed": sum(check["ok"] for check in checks),
        "total": len(checks),
        "checks": checks,
        "format_ok": format_ok,
    }
