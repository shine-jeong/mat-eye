"""MAT-EYE 판정 로직 자동 시험 (2026-12-16)
실행: python -X utf8 -m unittest discover -s tests -v   (mat-eye 폴더에서)
인터넷 · 서버 없이 돈다(계산 함수만 부른다)."""
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import server  # noqa: E402
import alert_digest  # noqa: E402


def ind(iid, change, unit="CNY/t", group="수지", value=100.0, **kw):
    d = {"id": iid, "short": iid, "unit": unit, "group": group, "value": value, "change": change, "sample": False}
    d.update(kw)
    return d


class KrwTest(unittest.TestCase):
    def test_cny_indicator_uses_cnykrw(self):
        by = {"cnykrw": ind("cnykrw", 2.0, unit="KRW", group="환율")}
        i = ind("pp", 5.0)
        server.apply_krw(i, by)
        self.assertAlmostEqual(i["krw"], 7.1)            # (1.05 × 1.02 − 1) × 100
        self.assertEqual(i["fx_id"], "cnykrw")

    def test_fx_indicator_itself_unchanged(self):
        i = ind("usdkrw", 1.3, unit="KRW", group="환율")
        server.apply_krw(i, {})
        self.assertEqual(i["krw"], 1.3)

    def test_missing_fx_falls_back_to_local(self):
        i = ind("copper", -4.0, unit="USD/t")
        server.apply_krw(i, {})
        self.assertEqual(i["krw"], -4.0)


class ClassifyTest(unittest.TestCase):
    def test_no_month_ago_is_nodata_not_normal(self):
        self.assertEqual(server.classify(ind("x", None)), "nodata")

    def test_sanity_uses_local_change(self):
        self.assertEqual(server.classify(ind("x", 50.0, krw=51.0)), "verify")

    def test_thresholds_use_krw(self):
        self.assertEqual(server.classify(ind("x", 2.5, krw=3.6)), "alert")
        self.assertEqual(server.classify(ind("x", 0.3, krw=1.3)), "watch")
        self.assertEqual(server.classify(ind("x", -4.0, krw=-3.1)), "down")
        self.assertEqual(server.classify(ind("x", 0.0, krw=0.5)), "normal")


class MonthAgoTest(unittest.TestCase):
    LOG = [{"id": "naphtha", "value": "700", "price_date": "2026-11-17"},
           {"id": "naphtha", "value": "710", "price_date": "2026-11-24"},
           {"id": "naphtha", "value": "690", "price_date": "2026-10-01"}]

    def test_picks_closest_to_30_days(self):
        self.assertEqual(server.month_ago_from_log("naphtha", "2026-12-16", self.LOG), (700.0, "2026-11-17"))

    def test_none_when_log_too_short(self):
        self.assertEqual(server.month_ago_from_log("naphtha", "2026-11-20", self.LOG), (None, ""))


class StaleTest(unittest.TestCase):
    def test_daily_value_old_after_10_days(self):
        r = server.stale_info("2026-12-03", "일 1회 · 수기", today=date(2026, 12, 16))
        self.assertEqual(r, {"age_days": 13, "old": True})

    def test_quarterly_limit(self):
        self.assertFalse(server.stale_info("2026-09-30", "분기", today=date(2026, 12, 16))["old"])


class PartsTest(unittest.TestCase):
    def judge(self, links, inds):
        with mock.patch.object(server, "load_json", return_value=[
                {"id": "p", "name": "부품", "chip": "", "materials": "", "indicators": links}]):
            return server.judge_parts(inds)[0]

    def mk(self, iid, krw, status):
        return {**ind(iid, krw), "krw": krw, "status": status}

    def test_all_missing_is_none(self):
        p = self.judge(["a", "b"], [self.mk("a", None, "nodata"), self.mk("b", None, "nodata")])
        self.assertEqual(p["status"], "none")
        self.assertEqual(p["action"]["kind"], "data")

    def test_mostly_missing_is_partial(self):
        p = self.judge(["a", "b", "c"], [self.mk("a", 0.2, "normal"), self.mk("b", None, "nodata"), self.mk("c", None, "nodata")])
        self.assertEqual(p["status"], "partial")
        self.assertEqual(p["cover"], "1/3")

    def test_alert_wins_and_mentions_offset(self):
        p = self.judge(["a", "b"], [self.mk("a", 4.0, "alert"), self.mk("b", -9.0, "down")])
        self.assertEqual(p["status"], "alert")
        self.assertFalse(p["nego"])                       # 경계면 인하 근거 칸에 넣지 않는다
        self.assertIn("상쇄", p["action"]["text"])

    def test_down_gives_nego(self):
        p = self.judge(["a"], [self.mk("a", -5.0, "down")])
        self.assertTrue(p["nego"])
        self.assertEqual(p["action"]["kind"], "nego")


class DigestTest(unittest.TestCase):
    SNAP = {"updated": "2026-12-16 10:00:00", "parts": [
        {"id": "motor", "name": "모터", "status": "alert", "nego": False, "reason": "NdPr +4.3%", "action": {"title": "인상 대비", "text": "…"}},
        {"id": "gear", "name": "기어", "status": "normal", "nego": False, "reason": "큰 상승 없음"}]}

    def test_first_run_reports_alerts_only(self):
        text, _ = alert_digest.digest(self.SNAP, {}, weekly=False)
        self.assertIn("모터", text)
        self.assertNotIn("기어", text)

    def test_no_change_no_text(self):
        _, now = alert_digest.digest(self.SNAP, {}, weekly=False)
        text, _ = alert_digest.digest(self.SNAP, now, weekly=False)
        self.assertEqual(text, "")


class VolumeTest(unittest.TestCase):
    def test_volume_is_info_and_no_fx(self):
        i = ind("kpa", 12.0, unit="t/월", group="수급", volume=True)
        server.apply_krw(i, {"cnykrw": ind("cnykrw", 5.0, unit="KRW", group="환율")})
        self.assertEqual(i["krw"], 12.0)
        self.assertEqual(server.classify(i), "info")

    def test_volume_not_counted_in_cover(self):
        with mock.patch.object(server, "load_json", return_value=[
                {"id": "p", "name": "포장", "chip": "", "materials": "", "indicators": ["a", "v"]}]):
            a = {**ind("a", -5.0), "krw": -5.0, "status": "down"}
            v = {**ind("v", 12.7, group="수급", volume=True), "krw": 12.7, "status": "info", "note": "2026-10"}
            p = server.judge_parts([a, v])[0]
        self.assertEqual(p["cover"], "1/1")
        self.assertIn("전년비 +12.7%", p["reason"])


if __name__ == "__main__":
    unittest.main()
