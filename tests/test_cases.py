import itertools
import json
import re
import unittest
from collections import Counter

import cases


def encode(value):
    return json.dumps(value, ensure_ascii=False)


class CaseTests(unittest.TestCase):
    def test_variants_are_reproducible_distinct_and_gradable(self):
        for kind in ("logic", "rules", "context"):
            prompts = set()
            solutions = set()
            for variant in range(3):
                with self.subTest(kind=kind, variant=variant):
                    test = cases.make(kind, variant)
                    self.assertEqual(test, cases.make(kind, variant))
                    self.assertEqual(test["limit"], 4096)
                    prompts.add(test["prompt"])
                    solution = encode(test["expected"])
                    solutions.add(solution)
                    result = cases.grade(kind, test["expected"], solution)
                    self.assertTrue(result["format_ok"])
                    self.assertEqual(result["passed"], result["total"])
                    self.assertEqual(result["total"], len(result["checks"]))
            self.assertEqual(len(prompts), 3)
            self.assertEqual(len(solutions), 3)

    def test_logic_solutions_follow_the_constraints(self):
        for variant in range(3):
            test = cases.make("logic", variant)
            prompt, answers = test["prompt"], test["expected"]
            round_red, round_green, square_red, square_green = map(
                int, re.search(r"圆形糖（红色 (\d+) 颗、绿色 (\d+) 颗）和方形糖（红色 (\d+) 颗、绿色 (\d+) 颗）", prompt).groups()
            )
            for count in range(answers["摸糖"]):
                for round_count in range(count + 1):
                    square_count = count - round_count
                    red_only = round_count <= round_red and square_count <= square_red
                    green_only = round_count <= round_green and square_count <= square_green
                    self.assertTrue(red_only or green_only)
            self.assertEqual(answers["摸糖"], round_red + 1)
            people = re.search(r"口供：(.)、(.)、(.)、(.) 中", prompt).groups()
            a, b, c, d = people
            culprits = [
                person for person in people
                if sum((person in (c, d), person != d, person == b, person != a)) == 1
            ]
            self.assertEqual(culprits, [answers["口供"]])
            weights = int(re.search(r"有 (\d+) 个外观", prompt).group(1))
            self.assertLess(3 ** (answers["天平"] - 1), weights)
            self.assertLessEqual(weights, 3 ** answers["天平"])
            c, d, a, _, b, _, e, _, _ = re.search(
                r"排程：.*?。([A-E])紧挨在([A-E])之前，([A-E])与([A-E])之间恰有两项检测，"
                r"([A-E])早于([A-E])且不是第一项，([A-E])晚于([A-E])和([A-E])。", prompt
            ).groups()
            valid = []
            for order in itertools.permutations("ABCDE"):
                at = order.index
                if (at(c) + 1 == at(d) and abs(at(a) - at(d)) == 3 and
                    0 < at(b) < at(c) and at(e) > max(at(a), at(d))):
                    valid.append(list(order))
            self.assertEqual(valid, [answers["排程"]])
            offset_a, offset_b = map(int, re.findall(r"第 (\d+) 分钟首次发信号", prompt))
            moments = set(range(offset_a, 66, 7)) & set(range(offset_b, 66, 9))
            self.assertEqual({minute for minute in moments if minute > 30}, {answers["校时"]})

    def test_rules_include_filter_revision_boundaries_and_order(self):
        for variant in range(3):
            expected = cases.make("rules", variant)["expected"]
            self.assertEqual(list(expected), ["纳入数", "通过", "复测", "合计失重微克"])
            self.assertEqual(expected["纳入数"], 8)
            self.assertEqual(expected["合计失重微克"], 343 + 8 * variant)
            self.assertEqual(
                [(row["编号"], row["轮次"], row["失重微克"] - variant) for row in expected["通过"]],
                [("S02", 2, 40), ("S07", 1, 40), ("S09", 2, 40), ("S01", 2, 28), ("S05", 1, 28)],
            )
            self.assertEqual(
                [(row["编号"], row["轮次"], row["失重微克"] - variant) for row in expected["复测"]],
                [("S04", 1, 63), ("S06", 2, 63), ("S03", 1, 41)],
            )

    def test_registry_contains_a_chain_and_decoys(self):
        for variant in range(3):
            test = cases.make("context", variant)
            prompt = test["prompt"]
            registry = prompt.split("行号|索引|状态|关联索引|读数|批码\n")[1]
            self.assertIn(len(registry), range(6500, 8501))
            rows = [row.split("|") for row in registry.splitlines()]
            self.assertEqual([row[0] for row in rows], [f"{n:03}" for n in range(1, 343)])
            statuses = Counter((row[1], row[2]) for row in rows)
            official = {row[1]: row for row in rows if row[2] == "正"}
            start_key, review_key = re.findall(r"索引 (K\d{3}) 的正式记录", prompt)
            start = official[start_key]
            middle = official[start[3]]
            end = official[middle[3]]
            review = official[review_key]
            self.assertLess(int(start[0]), 20)
            self.assertIn(int(middle[0]), range(150, 200))
            self.assertGreater(int(end[0]), 320)
            for key in (start_key, middle[1], end[1], review_key):
                self.assertEqual([statuses[key, state] for state in "正草废"], [1, 1, 1])
            self.assertEqual(test["expected"], {
                "起点批码": start[5],
                "中继行号": middle[0],
                "中继读数": int(middle[4]),
                "终点索引": end[1],
                "终点批码": end[5],
                "链上读数合计": sum(int(row[4]) for row in (start, middle, end)),
                "复核读数": int(review[4]),
            })

    def test_fenced_json_and_reordered_fields_keep_content_score(self):
        expected = cases.make("rules")["expected"]
        reversed_fields = dict(reversed(list(expected.items())))
        reversed_row = json.loads(encode(expected))
        reversed_row["通过"][0] = dict(reversed(list(expected["通过"][0].items())))
        for answer in (
            encode(reversed_fields),
            encode(reversed_row),
            f"我的结果如下。\n```JSON\r\n{encode(expected)}\r\n```\n",
            encode({**expected, "添加字段": 1}),
        ):
            with self.subTest(answer=answer):
                result = cases.grade("rules", expected, answer)
                self.assertFalse(result["format_ok"])
                self.assertEqual(result["passed"], result["total"])

    def test_wrong_values_and_wrong_types(self):
        expected = cases.make("logic")["expected"]
        wrong_value = {**expected, "摸糖": expected["摸糖"] + 1}
        result = cases.grade("logic", expected, encode(wrong_value))
        self.assertTrue(result["format_ok"])
        self.assertEqual(result["passed"], 4)
        self.assertFalse(result["checks"][0]["ok"])
        for wrong_type in (True, float(expected["摸糖"]), str(expected["摸糖"])):
            result = cases.grade("logic", expected, encode({**expected, "摸糖": wrong_type}))
            self.assertFalse(result["format_ok"])
            self.assertEqual(result["passed"], 4)

    def test_wrong_rule_order_extra_rows_and_nested_fields(self):
        expected = cases.make("rules")["expected"]
        actual = json.loads(encode(expected))
        actual["通过"][0], actual["通过"][1] = actual["通过"][1], actual["通过"][0]
        actual["复测"].append(actual["复测"][0].copy())
        result = cases.grade("rules", expected, encode(actual))
        self.assertTrue(result["format_ok"])
        self.assertEqual(result["total"] - result["passed"], 3)
        actual = json.loads(encode(expected))
        actual["通过"][0]["草稿字段"] = 1
        result = cases.grade("rules", expected, encode(actual))
        self.assertFalse(result["format_ok"])
        self.assertEqual(result["passed"], result["total"])

    def test_failure_shapes_keep_checks_and_do_not_accept_ambiguous_json(self):
        expected = cases.make("logic")["expected"]
        for answer in ("", "无法作答", "[]", "null", '{"摸糖":7,"摸糖":7}', '{"摸糖":NaN}'):
            with self.subTest(answer=answer):
                result = cases.grade("logic", expected, answer)
                self.assertFalse(result["format_ok"])
                self.assertEqual(result["passed"], 0)
                self.assertEqual(result["total"], 5)


if __name__ == "__main__":
    unittest.main()
