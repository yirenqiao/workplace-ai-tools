import pytest

from ai_core import pii


@pytest.mark.parametrize("text", [
    "田中太郎", "田中 太郎が来ます", "佐藤花子の件", "石田健太郎に確認", "林 美香", "山田ハナ", "中村さくら", "鈴木一", "高橋様", "姓名：李明",
    "東京都千代田区丸の内1-2-3", "神奈川県横浜市西区みなとみらい2-3-1", "千代田区霞が関1-2", "大阪市北区梅田3丁目1番",
    "1985年4月12日", "1990/01/02", "昭和60年4月12日", "090-1234-5678", "09012345678", "090 1234 5678", "+81 90-1234-5678",
    "13812345678", "03-1234-5678", "taro@example.com", "〒100-0001", "１２３４－５６７８－９０１２"])
def test_found_without_a_label(text):
    assert pii.find_spans(text), text
    assert pii.find_spans(pii.mask(text).masked_text) == []


@pytest.mark.parametrize("text", [
    "山口県の工場", "松本大学を見学", "自己紹介を書く", "電子化を進める", "川崎市の倉庫", "会議の日程を調整", "不動産仲介の契約", "大丈夫です",
    "2010年4月1日施行の規程", "平成22年4月1日制定", "2026年12月18日まで", "1泊10,000円", "300部を1,500円で", "内線210", "10-12時の会議",
    "型番 AB-1234-5678", "合計29,240円", "第一四半期の売上", "担当者に確認する", "営業部長の承認", "和菓子を3個", "中山道を歩く",
    "原因を調べる", "東京駅に集合", "森林の管理", "取引先名簿", "総務部の内線", "出張旅費規程", "2-3日以内に市場へ"])
def test_ordinary_business_text_is_left_alone(text):
    assert pii.find_spans(text) == [], text


@pytest.mark.parametrize("text,secret", [
    ("パスワードはsakura2024です", True), ("パスワード：Abcd1234", True), ("パスワードはひらけごまです", True), ("password is hunter22", True), ("密码是abc12345", True),
    ("新しいパスワードは12文字以上にします。", False), ("パスワードは付箋に書かない", False), ("パスワードは他の人に教えないでください", False), ("パスワードは90日ごとに変えます", False)])
def test_password_rules_are_no_passwords(text, secret):
    from ai_core import sensitivity
    assert bool(sensitivity.secrets_in(text)) == secret
