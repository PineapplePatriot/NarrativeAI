"""🏆 The monthly leaderboard and its prizes (mainapp/tomatoes.py settle)."""
from datetime import datetime, timezone as dt_tz
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase

from mainapp import tomato_machine as M, tomatoes
from mainapp.models import TomatoMonth, TomatoScore

DEC_1 = datetime(2026, 12, 1, 0, 5, tzinfo=dt_tz.utc)
NOV_30 = datetime(2026, 11, 30, 23, 0, tzinfo=dt_tz.utc)


class MonthlyBoardTests(TestCase):
    def setUp(self):
        tomatoes._settled.clear()
        U = get_user_model()
        self.users = [U.objects.create_user(username=f"p{i}", password="pw12345!") for i in range(5)]
        for i, (u, n) in enumerate(zip(self.users, (900, 700, 500, 300, 100))):
            TomatoScore.objects.create(user=u, wild=n + 5000, month="2026-11", month_wild=n, on_board=i != 3)

    def bonus(self, u):
        return M._state(TomatoScore.objects.get(user=u))["bonus"]

    def test_the_top_three_get_10_5_3_once(self):
        winners = tomatoes.settle(DEC_1)
        self.assertEqual([(w["name"], w["pulls"]) for w in winners], [("p0", 10), ("p1", 5), ("p2", 3)])
        self.assertEqual([self.bonus(u) for u in self.users], [10, 5, 3, 0, 0])
        tomatoes._settled.clear()
        self.assertEqual(tomatoes.settle(DEC_1), [])  # once
        self.assertEqual(self.bonus(self.users[0]), 10)
        self.assertEqual(TomatoMonth.objects.get(month="2026-11").winners[0]["name"], "p0")

    def test_not_on_the_board_no_prize(self):
        TomatoScore.objects.filter(user=self.users[1]).update(on_board=False)
        tomatoes.settle(DEC_1)
        self.assertEqual([self.bonus(u) for u in self.users], [10, 0, 5, 0, 3])  # p3 isn't on the board either

    def test_nothing_before_the_month_is_over(self):
        self.assertEqual(tomatoes.settle(NOV_30), [])  # October: nobody
        self.assertEqual(self.bonus(self.users[0]), 0)

    def test_a_new_month_starts_from_zero_but_the_total_stays(self):
        with mock.patch("django.utils.timezone.now", return_value=DEC_1):
            score = tomatoes.add_wild(self.users[4], 50)
            self.assertEqual((score.month, score.month_wild, score.wild), ("2026-12", 50, 5150))
            self.assertEqual(self.bonus(self.users[0]), 10)  # November was settled before December counted
            b = tomatoes.board(self.users[4])
        self.assertEqual(b["month"], "2026-12")
        self.assertEqual([r["name"] for r in b["top"]], ["p4"])
        self.assertEqual(b["me"]["wild"], 50)
        self.assertEqual(b["me"]["total"], 5150)
        self.assertEqual([w["name"] for w in b["last_month"]["winners"]], ["p0", "p1", "p2"])
        spins_before = M.spins_left(TomatoScore.objects.get(user=self.users[4]))
        self.assertGreater(spins_before, 0)  # spins still come from the all-time count
