"""Sales and costs of a made-up Japanese company, for the questions in japanese_questions.json: the program reads Japanese tables and questions as well."""
import random
from datetime import date, timedelta

from ai_core.periods import add_months, fiscal_year

PRODUCTS = [("業務用洗剤 5L", "洗剤", 3200, .62), ("除菌スプレー 1L", "洗剤", 980, .58), ("ペーパータオル 40束", "紙製品", 4600, .71), ("トイレットペーパー 96巻", "紙製品", 5200, .74),
            ("ニトリル手袋 100枚", "手袋・マスク", 1450, .60), ("不織布マスク 50枚", "手袋・マスク", 680, .52), ("ごみ袋 45L 100枚", "袋・容器", 1980, .66), ("フードパック 200個", "袋・容器", 2750, .64),
            ("床用ワックス 18L", "洗剤", 9800, .68), ("モップ替糸 10本", "清掃用具", 4300, .63)]
BRANCHES = {"東京支店": (1.55, ["伊藤 美咲", "木村 拓海", "清水 香織"]), "大阪支店": (1.2, ["松本 亮", "岡田 由美"]), "名古屋支店": (.8, ["藤田 誠", "近藤 彩"]), "福岡支店": (.6, ["原田 直人", "三浦 愛"])}
CUSTOMERS = {"東京支店": ["港南ビルサービス", "青葉病院", "さくら給食センター", "東都ホテル", "みらい保育園", "城北清掃", "銀河フーズ", "丸の内ケータリング", "多摩介護ホーム", "日の出学園"],
             "大阪支店": ["なにわ清掃サービス", "淀川食品", "北浜ホテル", "天満クリニック", "住吉弁当", "堺スポーツクラブ", "浪速学院"],
             "名古屋支店": ["中部メンテナンス", "金山ホテル", "東海給食", "熱田病院", "名駅ベーカリー", "尾張ビル管理"], "福岡支店": ["博多ビル美装", "天神ホテル", "筑紫食堂", "百道クリニック", "博多フードサービス"]}
LOST, NEW = "なにわ清掃サービス", "博多フードサービス"
SEASON = [.94, .92, 1.10, 1.0, .97, 1.02, 1.05, .93, 1.0, 1.02, 1.04, 1.18]


def _column(name: str, kind: str) -> dict:
    return {"name": name, "kind": kind}


def tables(today: date) -> list[dict]:
    rnd = random.Random(20261222)
    first = date(fiscal_year(today, 4) - 1, 4, 1)
    last = add_months(today.replace(day=1), -1)         # the last full month
    rows, slip, d, months = [], 10000, first, 0
    while d <= today:
        if d.weekday() < 5:
            months = (d.year - first.year) * 12 + d.month - first.month
            level = (1 + .006 * months) * SEASON[d.month - 1]
            for branch, (size, staff) in BRANCHES.items():
                for _ in range(max(1, round(rnd.gauss(4.0 * size * level, 1.1)))):
                    pool = [c for c in CUSTOMERS[branch] if not (c == LOST and d >= last) and not (c == NEW and d < last)]
                    weights = [3.2 if c == LOST else 2.0 if c == NEW else 1 for c in pool]
                    customer = rnd.choices(pool, weights)[0]
                    name, group, price, cost = PRODUCTS[rnd.choices([0, 8], [3, 1])[0]] if customer == LOST else rnd.choice(PRODUCTS)
                    amount = max(1, round(rnd.lognormvariate(1.9, .55) * (1.6 if customer == LOST else 1)))
                    slip += 1
                    rows.append([d.isoformat(), f"S{slip}", branch, rnd.choice(staff), customer, group, name, amount, price, amount * price, round(amount * price * cost)])
        d += timedelta(days=1)
    month = [i for i, r in enumerate(rows) if r[0][:7] == last.isoformat()[:7]]
    typo = next(i for i in month if rows[i][2] == "名古屋支店" and rows[i][6].startswith("ペーパータオル") and 5 <= rows[i][7] <= 20)
    r = rows[typo]
    r[7] *= 10
    r[9], r[10] = r[7] * r[8], round(r[7] * r[8] * .71)
    for i in month[40:220:45]:
        rows[i][3] = None
    for i in sorted(month[60:200:60], reverse=True):
        rows.insert(i + 1, list(rows[i]))
    sales = {"name": "売上明細", "currency": "JPY", "columns": [_column(n, k) for n, k in (("日付", "date"), ("伝票番号", "text"), ("支店", "text"), ("担当者", "text"), ("顧客", "text"), ("商品分類", "text"),
             ("商品", "text"), ("数量", "number"), ("単価", "number"), ("金額", "number"), ("原価", "number"))], "rows": rows}

    costs, d = [], first
    base = {"人件費": 2_850_000, "家賃": 620_000, "配送費": 480_000, "広告宣伝費": 210_000, "水道光熱費": 95_000}
    while d <= today:
        end = add_months(d, 1) - timedelta(days=1)
        for i, (branch, (size, _)) in enumerate(BRANCHES.items()):
            for item, money in base.items():
                noise = 1 if item == "家賃" else rnd.gauss(1, .05)
                extra = 1.45 if item == "配送費" and d == last else 1.0
                if end <= today:
                    costs.append([end.isoformat(), branch, item, round(money * (.5 + size / 2) * noise * extra, -2)])
        d = add_months(d, 1)
    return [sales, {"name": "経費明細", "currency": "JPY", "columns": [_column("計上日", "date"), _column("部門", "text"), _column("費目", "text"), _column("金額", "number")], "rows": [[a, b, c, int(e)] for a, b, c, e in costs]}]
