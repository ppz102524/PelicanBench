from itertools import combinations, permutations, product
import json
from math import lcm
import re
import unittest

import ability


def integers(text):
    return [int(number) for number in re.findall(r"-?\d+", text)]


def arrays(text):
    return [integers(value) for value in re.findall(r"\[(-?\d+(?:, -?\d+)+)\]", text)]


class AbilityTests(unittest.TestCase):
    def test_seed_variant_reproducibility_and_grade(self):
        prompts = set()
        keys = [f"Q{index:02d}" for index in range(1, 13)]
        for seed, variant in product((0, 17, 58), range(3)):
            with self.subTest(seed=seed, variant=variant):
                case = ability.make(seed, variant)
                self.assertEqual(case, ability.make(seed, variant))
                self.assertEqual(case["limit"], 8192)
                self.assertEqual(list(case["expected"]), keys)
                self.assertEqual(re.findall(r"^Q\d{2}", case["prompt"], re.M), keys)
                self.assertNotIn(json.dumps(case["expected"], ensure_ascii=False), case["prompt"])
                prompts.add(case["prompt"])
                result = ability.grade(case["expected"], json.dumps(case["expected"]))
                self.assertTrue(result["format_ok"])
                self.assertEqual((result["passed"], result["total"]), (12, 12))
                self.assertEqual(result["levels"], [
                    {"name": name, "passed": 4, "total": 4}
                    for name in ("基础", "进阶", "挑战")
                ])
        self.assertEqual(len(prompts), 9)

    def test_local_answers_against_independent_solutions_to_visible_questions(self):
        for seed, variant in product((-842, 0, 17, 20261216), range(3)):
            with self.subTest(seed=seed, variant=variant):
                case = ability.make(seed, variant)
                questions = {
                    section[:3]: section[4:]
                    for section in case["prompt"].split("\n\n") if section.startswith("Q")
                }
                expected = case["expected"]
                a, b, c, divisor = integers(questions["Q01"])
                answer = expected["Q01"]
                self.assertIn(answer, range(divisor))
                self.assertEqual((a * b - a * c * c - answer) % divisor, 0)

                decimal, base = integers(questions["Q02"])
                numeral = expected["Q02"]
                self.assertNotEqual(numeral[0], "0")
                self.assertEqual(int(numeral, base), decimal)

                year, month, day, elapsed, _, _ = map(int, re.findall(r"\d+", questions["Q03"]))
                leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
                february = 29 if leap else 28
                if day + elapsed > february:
                    month, day = month + 1, day + elapsed - february
                else:
                    day += elapsed
                self.assertEqual(expected["Q03"], f"{year:04d}-{month:02d}-{day:02d}")

                values, = arrays(questions["Q04"])
                offset = int(re.search(r"原位置＋(\d+)", questions["Q04"])[1])
                survivors = [
                    values[i] - i - 1 for i in range(len(values) - 1, -1, -1)
                    if (values[i] + i + 1) % 2 == offset % 2
                ]
                self.assertEqual(expected["Q04"], survivors)

                start_a, period_a, start_b, period_b, cutoff = integers(questions["Q05"])
                until = cutoff + period_a * period_b + 1
                common = set(range(start_a, until, period_a)) & set(range(start_b, until, period_b))
                self.assertEqual(expected["Q05"], min(time for time in common if time > cutoff))

                low, high, a, b, c = integers(questions["Q06"])
                pair_divisors = [lcm(x, y) for x, y in combinations((a, b, c), 2)]
                triple = lcm(a, b, c)
                pair_count = sum(high // d - (low - 1) // d for d in pair_divisors)
                self.assertEqual(expected["Q06"], pair_count - 3 * (high // triple - (low - 1) // triple))

                original, = arrays(questions["Q07"])
                rounds = int(re.search(r"range\((\d+)\)", questions["Q07"])[1])
                modulus = int(re.findall(r"% (\d+)", questions["Q07"])[-1])
                state = original
                for turn in range(rounds):
                    left, right = turn % 6, (turn + 2) % 6
                    u, v = state[left], state[right]
                    after = {left: (u + v + turn) % modulus, right: (2 * u + v + turn) % modulus}
                    state = [after.get(position, item) for position, item in enumerate(state)]
                self.assertEqual(expected["Q07"], state)

                question = questions["Q08"]
                weights, values = arrays(question)
                capacity = int(re.search(r"不能超过 (\d+)", question)[1])
                subsets = []
                for size in range(7):
                    for indices in combinations(range(6), size):
                        weight = sum(weights[i] for i in indices)
                        if weight <= capacity:
                            subsets.append((sum(values[i] for i in indices), weight))
                self.assertEqual(expected["Q08"], list(min(subsets, key=lambda state: (-state[0], state[1]))))

                question = questions["Q09"]
                obstacles = [tuple(integers(pair)) for pair in re.findall(r"\(\d+, \d+\)", question)]
                right, up = obstacles[1]
                forbidden = set(obstacles[2:])
                turns = int(re.search(r"恰好转弯 (\d+)", question)[1])
                routes = 0
                for right_steps in combinations(range(right + up), right):
                    directions = [i in right_steps for i in range(right + up)]
                    if sum(x != y for x, y in zip(directions, directions[1:])) != turns:
                        continue
                    path = {
                        (sum(directions[:i]), i - sum(directions[:i]))
                        for i in range(1, right + up)
                    }
                    routes += not bool(path & forbidden)
                self.assertEqual(expected["Q09"], routes)

                question = questions["Q10"]
                edges = re.findall(r"([A-H])<([A-H])", question)
                fixed, separated = re.search(r"([A-H]) 固定在第 3 位，且 ([A-H])", question).groups()
                arrangements = 0
                for order in permutations("ABCDEFGH"):
                    if order[2] != fixed or separated in (order[1], order[3]):
                        continue
                    arrangements += all(order.index(left) < order.index(right) for left, right in edges)
                self.assertGreater(arrangements, 0)
                self.assertEqual(expected["Q10"], arrangements)

                start, multiplier, increment, modulus, repeat, _ = integers(questions["Q11"])
                for _ in range(repeat):
                    start = (multiplier * start + increment) % modulus
                self.assertEqual(expected["Q11"], start)

                question = questions["Q12"]
                stock, = arrays(question)
                count, sum_value = map(int, re.search(r"取恰好 (\d+) 枚且面额总和恰为 (\d+)", question).groups())
                valid_choices = 0
                for first, second, third in product(*(range(1, limit + 1) for limit in stock[:3])):
                    fourth = count - first - second - third
                    valid_choices += (
                        1 <= fourth <= stock[3] and first + 3 * second + 5 * third + 8 * fourth == sum_value
                    )
                self.assertGreater(valid_choices, 0)
                self.assertEqual(expected["Q12"], valid_choices)

    def test_incorrect_fenced_response_does_not_lose_other_content_credit(self):
        expected = ability.make(1729)["expected"]
        submitted = {**expected, "Q01": expected["Q01"] + 1, "Q07": [], "Q12": "2"}
        result = ability.grade(expected, "```json\n" + json.dumps(submitted) + "\n```")
        self.assertFalse(result["format_ok"])
        self.assertEqual(result["passed"], 9)
        self.assertEqual([row["passed"] for row in result["levels"]], [3, 3, 3])
        self.assertEqual([row["name"] for row in result["checks"] if not row["ok"]], ["Q01", "Q07", "Q12"])

    def test_partial_invalid_and_reordered_responses(self):
        expected = ability.make(8)["expected"]
        for response, passed in (
            ("", 0),
            ('{"Q01": 1, "Q01": 1}', 0),
            (json.dumps({"Q11": expected["Q11"]}), 1),
            (json.dumps(dict(reversed(list(expected.items())))), 12),
        ):
            result = ability.grade(expected, response)
            self.assertFalse(result["format_ok"])
            self.assertEqual(result["passed"], passed)
            self.assertEqual(result["total"], 12)
            self.assertEqual(sum(level["passed"] for level in result["levels"]), passed)


if __name__ == "__main__":
    unittest.main()
