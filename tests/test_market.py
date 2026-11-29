import json
import unittest
from pathlib import Path

from tracker import market

ROOT = Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "data/config.json").read_text(encoding="utf-8"))

R = lambda cat, price, name, group="": {"cat": cat, "group": group, "name": name, "price": price}
BASE = [
    R("品牌小主機、AIO｜VR虛擬", 175900, "ASUS Ascent GX10 GB10 / 128G / Gen4 1TB SSD", "NVIDIA DGX Spark"),
    R("品牌小主機、AIO｜VR虛擬", 5250, "NVIDIA DGX Spark Cable 40 CM ConnectX-7 連接線", "NVIDIA DGX Spark"),
    R("筆電｜平板｜穿戴配件", 159990, "Lenovo Yoga Pro 9 Spark N1X/64G/1T/15.3吋/雷霆灰｛83SR0039TW｝〈觸控〉", "NVIDIA RTX Spark N1X"),
    R("筆電｜平板｜穿戴配件", 159990, "Lenovo Yoga Pro 9 Spark N1X(6144)/64G/1T/15.3吋/雷霆灰｛83SR0039TW｝〈觸控〉", "15吋 Lenovo"),
    R("顯示卡VGA", 30888, "｛INNO3D RTX5070 TWIN X2｝2512MHz"),
    R("顯示卡VGA", 47990, "限搭機｛技嘉 RTX5070Ti WINDFORCE OC SFF 16G｝"),
    R("顯示卡VGA", 20000, "拆封品｛RTX5070 某卡｝"),                           # excluded globally
    R("處理器 CPU", 11550, "｛AMD R7 9700X｝代理盒裝"),
    R("記憶體 RAM", 29999, "美光｛Micron Crucial 64GB(雙通32GB*2) DDR5 5600｝/CL46"),
    R("記憶體 RAM", 9999, "十銓｛T-CREATE EXPERT 引領者 24G DDR5-6000｝/CL28 黑"),
]


def with_price(rows, needle, price):
    return [dict(r, price=price) if needle in r["name"] else r for r in rows]


class ComputeTest(unittest.TestCase):
    def test_min_list_and_arrivals(self):
        m = market.compute(CFG, BASE)
        e = m["entries"]
        self.assertEqual(e["RTX 5070"]["price"], 30888)          # 拆封品 excluded
        self.assertEqual(e["RTX 5070 Ti"]["price"], 47990)        # 限搭機 kept
        self.assertIsNone(e["RTX 5090"]["price"])
        self.assertEqual(e["64G（32G×2）"]["price"], 29999)
        self.assertEqual(e["24G 單條（補第二條用）"]["price"], 9999)
        self.assertEqual([i["price"] for i in e["DGX Spark（GB10）"]["items"]], [175900])   # cable not GB10
        self.assertEqual(len(e["RTX Spark（N1X）"]["items"]), 1)  # same ｛code｝ in two groups -> one model
        self.assertEqual(set(m["arrivals"]["新顯示卡型號"]), {"rtx5070", "rtx5070ti"})
        self.assertIn("r79700x", m["arrivals"]["新 CPU 型號"])


class AlertTest(unittest.TestCase):
    def hist(self, *days):
        return {d: {"items": {}, "market": market.compute(CFG, rows)} for d, rows in days}

    def test_price_move_new_model_and_arrival(self):
        day2 = with_price(BASE, "INNO3D RTX5070", 28888) + [
            R("品牌小主機、AIO｜VR虛擬", 229000, "MSI EdgeXpert GB10 / 128G / Gen5 4TB SSD", "NVIDIA DGX Spark"),
            R("顯示卡VGA", 99990, "限搭機｛華碩 RTX5080 SUPER 24G｝")]
        h = self.hist(("2026-11-29", BASE), ("2026-11-30", day2))
        a = market.alerts(CFG, h, "2026-11-30")
        self.assertTrue(any("RTX 5070 最低價" in x and "-6.5%" in x for x in a), a)
        self.assertTrue(any("DGX Spark" in x and "EdgeXpert" in x for x in a), a)
        self.assertTrue(any("RTX5080SUPER" in x for x in a), a)
        self.assertIsNone(h["2026-11-30"]["market"]["entries"]["RTX 5080"]["price"])   # SUPER excluded from plain 5080

    def test_quiet_when_nothing_changes(self):
        h = self.hist(("2026-11-29", BASE), ("2026-11-30", BASE))
        self.assertEqual(market.alerts(CFG, h, "2026-11-30"), [])

    def test_weekly_digest_only_on_monday(self):
        h = self.hist(("2026-11-23", BASE), ("2026-11-30", with_price(BASE, "INNO3D RTX5070", 29343)))
        d = market.weekly_digest(CFG, h, "2026-11-30")            # Monday
        self.assertIn("RTX 5070 29,343（-5.0%）", d)
        self.assertIn("DGX Spark（GB10）：1 款", d)
        h["2026-12-01"] = h["2026-11-30"]
        self.assertEqual(market.weekly_digest(CFG, h, "2026-12-01"), "")


if __name__ == "__main__":
    unittest.main()
