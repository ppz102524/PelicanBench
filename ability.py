"""按种子生成原创、可客观评分的分级能力题。"""

from datetime import date, timedelta
from functools import lru_cache
from itertools import combinations, product
from math import lcm
import random

import cases


_LEVELS = ("基础", "进阶", "挑战")
_QUESTIONS_PER_LEVEL = 4


def _remainder(rng):
    a, b, c = rng.sample(range(11, 43), 3)
    modulus = rng.randrange(13, 24)
    question = f"把 {a}×({b}−{c}²) 除以 {modulus}，最小非负余数是多少？填整数。"
    return question, a * (b - c ** 2) % modulus


def _base(rng):
    number = rng.randrange(230, 991)
    base = rng.choice((5, 6, 7, 8))
    remaining = number
    digits = []
    while remaining:
        remaining, digit = divmod(remaining, base)
        digits.append(str(digit))
    question = f"将十进制整数 {number} 转换为 {base} 进制。填只包含数字且无前导零的字符串。"
    return question, "".join(reversed(digits))


def _calendar(rng):
    year = rng.choice((1896, 1900, 1996, 2000, 2004, 2020, 2100))
    start = date(year, 2, rng.randrange(22, 27))
    days = rng.randrange(9, 20)
    target = start + timedelta(days=days)
    question = (
        f"按公历，从 {start.isoformat()} 起往后数 {days} 天。起始日期为第 0 天。"
        f"填第 {days} 天的日期，格式为 YYYY-MM-DD 字符串。"
    )
    return question, target.isoformat()


def _list_transform(rng):
    values = rng.sample(range(-12, 18), 8)
    offset = rng.randrange(1, 7)
    if all((value + index + offset) % 2 for index, value in enumerate(values, 1)):
        offset += 1
    answer = [
        value - index for index, value in reversed(list(enumerate(values, 1)))
        if (value + index + offset) % 2 == 0
    ]
    question = (
        f"原列表为 {values}。位置从 1 开始，保留「元素值＋原位置＋{offset}」为偶数的元素。"
        "把保留的每个元素替换为「原元素值−原位置」，最后反转结果。填整数数组。"
    )
    return question, answer


def _periodic(rng):
    period_a, period_b = rng.sample((7, 8, 9, 11, 13), 2)
    anchor_a = rng.randrange(period_a)
    anchor_b = rng.randrange(period_b)
    cutoff = rng.randrange(45, 111)
    limit = cutoff + lcm(period_a, period_b)
    answer = next(
        t for t in range(cutoff + 1, limit + 1)
        if t % period_a == anchor_a and t % period_b == anchor_b
    )
    question = (
        f"甲在第 {anchor_a} 分钟首次响铃，以后每隔 {period_a} 分钟响一次。"
        f"乙在第 {anchor_b} 分钟首次响铃，以后每隔 {period_b} 分钟响一次。"
        f"严格晚于第 {cutoff} 分钟，两者首次同时响铃是在第几分钟？填整数。"
    )
    return question, answer


def _multiples(rng):
    a, b, c = rng.sample((4, 6, 9, 10, 14, 15), 3)
    low = rng.randrange(8, 45)
    high = rng.randrange(175, 301)
    answer = sum(
        sum(number % divisor == 0 for divisor in (a, b, c)) == 2
        for number in range(low, high + 1)
    )
    question = (
        f"闭区间 [{low}, {high}] 内，有多少整数能被 {a}、{b}、{c} "
        "中的恰好两个整除？同时被三个整除的整数不计入。填整数。"
    )
    return question, answer


def _trace(rng):
    values = rng.sample(range(1, 18), 6)
    rounds = rng.randrange(4, 8)
    modulus = rng.choice((13, 17, 19))
    state = values.copy()
    for i in range(rounds):
        left = i % 6
        right = (i + 2) % 6
        state[right] = (2 * state[left] + state[right] + i) % modulus
        state[left] = (state[right] - state[left]) % modulus
    question = (
        "下面是完整的 Python 代码。填循环结束后 a 的六元素整数数组。\n"
        f"    a = {values}\n"
        f"    for i in range({rounds}):\n"
        "        j = i % 6\n"
        "        k = (i + 2) % 6\n"
        f"        a[k] = (2 * a[j] + a[k] + i) % {modulus}\n"
        f"        a[j] = (a[k] - a[j]) % {modulus}"
    )
    return question, state


def _packing(rng):
    weights = rng.sample(range(2, 10), 6)
    values = rng.sample(range(7, 25), 6)
    capacity = rng.randrange(11, 17)
    options = [(0, 0)]
    for weight, value in zip(weights, values):
        options += [
            (previous_value + value, previous_weight + weight)
            for previous_value, previous_weight in options
            if previous_weight + weight <= capacity
        ]
    best_value, best_weight = max(options, key=lambda option: (option[0], -option[1]))
    question = (
        f"有 6 件物品，重量依次为 {weights}，价值依次为 {values}。每件最多取一次，"
        f"总重量不能超过 {capacity}。先最大化总价值，再在达到该价值的方案中最小化总重量。"
        "填 [最大总价值, 对应的最小总重量]。"
    )
    return question, [best_value, best_weight]


def _grid(rng):
    right = rng.choice((5, 6))
    up = rng.choice((5, 6))
    turns = rng.choice((4, 5))
    blocked = set(rng.sample(list(product(range(1, right), range(1, up))), 3))

    @lru_cache(maxsize=None)
    def paths(x, y, last, used):
        if used > turns or (x, y) in blocked or x > right or y > up:
            return 0
        if (x, y) == (right, up):
            return int(used == turns)
        return (
            paths(x + 1, y, "右", used + int(last == "上")) +
            paths(x, y + 1, "上", used + int(last == "右"))
        )

    question = (
        f"从 (0, 0) 到 ({right}, {up})，每步只能向右或向上走一个单位，"
        f"途中不得到达格点 {sorted(blocked)}。相邻两步方向不同算一次转弯，"
        f"第一步不计。恰好转弯 {turns} 次的合法路径有多少条？填整数。"
    )
    return question, paths(0, 0, "", 0)


def _orders(rng):
    names = "ABCDEFGH"
    witness = rng.sample(range(len(names)), len(names))
    constraints = rng.sample(list(combinations(witness, 2)), 5)
    third = witness[2]
    neighbor = rng.choice([item for item in witness if abs(witness.index(item) - 2) > 1])
    before = [0] * len(names)
    for left, right in constraints:
        before[right] |= 1 << left

    @lru_cache(maxsize=None)
    def orders(mask, previous):
        position = mask.bit_count() + 1
        if position > len(names):
            return 1
        total = 0
        for item in range(len(names)):
            bit = 1 << item
            if mask & bit or before[item] & ~mask:
                continue
            if (position == 3) != (item == third):
                continue
            if (previous, item) in ((third, neighbor), (neighbor, third)):
                continue
            total += orders(mask | bit, item)
        return total

    clues = "、".join(f"{names[left]}<{names[right]}" for left, right in constraints)
    question = (
        f"把 {names} 八个不同任务放进八个顺序位置，每个位置恰有一项。"
        f"约束为 {clues}，其中 X<Y 表示 X 在 Y 前面，两者无需相邻。"
        f"{names[third]} 固定在第 3 位，且 {names[neighbor]} 与它不相邻。"
        "满足全部条件的完整顺序有多少个？填整数。"
    )
    return question, orders(0, -1)


def _recurrence(rng):
    modulus = rng.choice((29, 31, 37, 41))
    multiplier = rng.randrange(2, modulus - 1)
    step = rng.randrange(1, modulus - 1)
    start = rng.randrange(modulus)
    index = rng.randrange(700, 1801)
    # 维护从 x_0 到目标项的线性变换，对重复运算做平方倍增。
    value = start
    exponent = index
    power_a, power_b = multiplier, step
    while exponent:
        if exponent % 2:
            value = (power_a * value + power_b) % modulus
        power_a, power_b = (power_a ** 2) % modulus, ((power_a + 1) * power_b) % modulus
        exponent //= 2
    question = (
        f"数列从 x₀ = {start} 开始。每一步把上一项乘以 {multiplier}，加 {step}，"
        f"然后取除以 {modulus} 的最小非负余数。重复这一步 {index} 次，求 x_{index}。填整数。"
    )
    return question, value


def _coins(rng):
    denominations = (1, 3, 5, 8)
    stock = [rng.randrange(5, 9) for _ in denominations]
    witness = [rng.randrange(2, quantity) for quantity in stock]
    count = sum(witness)
    value = sum(unit * quantity for unit, quantity in zip(denominations, witness))
    ways = {(0, 0): 1}
    for unit, inventory in zip(denominations, stock):
        next_ways = {}
        for (used, cost), frequency in ways.items():
            for taken in range(1, min(inventory, count - used) + 1):
                state = used + taken, cost + taken * unit
                if state[1] <= value:
                    next_ways[state] = next_ways.get(state, 0) + frequency
        ways = next_ways
    question = (
        f"面额分别为 1、3、5、8 的代币，库存按这个顺序为 {stock} 枚。"
        f"每种面额至少取一枚且不得超过库存，取恰好 {count} 枚且面额总和恰为 {value}。"
        "只按各面额的取用枚数区分方案，同面额代币不区分。共有多少方案？填整数。"
    )
    return question, ways[count, value]


_BUILDERS = (
    _remainder, _base, _calendar, _list_transform,
    _periodic, _multiples, _trace, _packing,
    _grid, _orders, _recurrence, _coins,
)


def make(seed: int, variant: int = 0) -> dict:
    """对同一种子和变体返回同一套题，答案单独供本地核对。"""
    rng = random.Random(f"ability-v2:{seed}:{variant}")
    blocks = [
        "请独立作答下面 12 道题。只提交一个 JSON 对象，键从 Q01 到 Q12 按题号排序，"
        "使用各题指定的值类型。不要输出解释、额外字段或 Markdown 代码围栏。"
    ]
    expected = {}
    for index, build in enumerate(_BUILDERS):
        if index % _QUESTIONS_PER_LEVEL == 0:
            blocks.append(_LEVELS[index // _QUESTIONS_PER_LEVEL])
        key = f"Q{index + 1:02d}"
        question, answer = build(rng)
        blocks.append(f"{key} {question}")
        expected[key] = answer
    return {"prompt": "\n\n".join(blocks), "expected": expected, "limit": 8192}


def grade(expected, text: str) -> dict:
    """沿用通用内容与格式评分，并附上各难度正确题数。"""
    result = cases.grade("logic", expected, text)
    checks = {check["name"]: check["ok"] for check in result["checks"]}
    levels = []
    for level, name in enumerate(_LEVELS):
        start = level * _QUESTIONS_PER_LEVEL + 1
        keys = [f"Q{index:02d}" for index in range(start, start + _QUESTIONS_PER_LEVEL)]
        levels.append({
            "name": name,
            "passed": sum(checks.get(key, False) for key in keys),
            "total": _QUESTIONS_PER_LEVEL,
        })
    result["levels"] = levels
    return result
