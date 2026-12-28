# 現場AIラボ（workplace-ai-tools）

[中文](README.zh.md) ／ [English](README.md)

会社の「毎日ちょっと困っていること」を、社内のパソコンだけで動くAIで減らすソフトを作っています。

![LocalMind の画面。出典付きの答え](apps/01-localmind/docs/img/ja/answer.png)

| # | 作品 | 減らしたい困りごと | 状態 |
|---|---|---|---|
| 1 | [**LocalMind** 社内LLM基盤](apps/01-localmind/) | AIを使いたいが、資料を社外に出せない | 公開済み |
| 2 | [**HelpDesk AI** 社内問い合わせ](apps/02-helpdesk/) | 同じ質問が何度も来て、担当者に偏る | 公開済み |
| 3 | [**ShiruBase** 社内文書検索](apps/03-shirubase/) | 規程が見つからない、どれが正しいか分からない | 公開済み |
| 4 | [**InsightDesk AI** 聞けばグラフ](apps/04-insightdesk/) | Excelの集計と月報に時間がかかる | 公開済み |
| 5 | [**MacroRescue** Excelマクロ救出](apps/05-macrorescue/) | 作った人が辞めて、マクロを直せない | 公開済み |
| 6 | [**KamiZero** 紙・PDFのデータ化](apps/06-kamizero/) | 請求書や注文書を手で入力している | 公開済み |
| 7 | [**HoshiCheck** SCS★3 自己点検](apps/07-hoshicheck/) | 取引先からセキュリティ評価を求められた | 公開済み |
| 8 | [**LogSentinel AI** 攻撃の見張り](apps/08-logsentinel/) | ログを見る人がいない | 公開済み |
| 9 | [**VulnDojo** 脆弱性診断の練習場](apps/09-vulndojo/) | 自社システムの弱い所が分からない | 公開済み |
| 10 | [**FlowForge AI** ことばで自動化](apps/10-flowforge/) | 毎日の手作業がなくならない | 公開済み |
| 11 | [**PulseWatch AI** 障害の相談役](apps/11-pulsewatch/) | システムの停止に、利用者が先に気づく | 公開済み |
| 12 | [**AgentGate** AIエージェントの関所](apps/12-agentgate/) | AIに操作を任せるのが不安 | 公開済み |
| 13 | [**StrataDB** AIの記憶庫](apps/13-stratadb/) | AIを使うほどAPI代が増える | 公開済み |
| 14 | [**DataStory** 数字を伝えるWeb記事](apps/14-datastory/) | 数字だけでは読んでもらえない | 公開済み |

## すべての作品に共通すること

- **最初の設定では、文章を社外に送りません。** 商用APIは、選んだ人だけが使えます。機密の資料と、個人情報を見つけた文章は、どの設定でも送りません。
- **AIがなくても使えます。** モデルがない、ネットが切れた、APIが止まった。どの場合も理由を画面に出して、AIなしの機能に切り替えます。
- **数字はプログラムが計算します。** AIの答えには出典を付け、答えの中の数字が資料にあるかを照合します。
- **日本語・中国語・英語を切り替えられます。** 言語ファイルを1つ足すと、ほかの言語も使えます。

この部分は共通部品の [`packages/ai-core`](packages/ai-core/) と [`packages/ui`](packages/ui/) にまとめています。

## 動かす

Windows では [Releases](https://github.com/yirenqiao/workplace-ai-tools/releases) から作品の zip をダウンロードして展開し、`Start_（作品名）.bat` をダブルクリックします。

ソースから動かすとき（Python 3.11 以上）：

```bash
git clone https://github.com/yirenqiao/workplace-ai-tools
cd workplace-ai-tools
python -m venv .venv
.venv/bin/pip install -e packages/ai-core -e apps/01-localmind -e apps/02-helpdesk -e apps/03-shirubase -e apps/04-insightdesk -e apps/05-macrorescue -e apps/06-kamizero -e apps/07-hoshicheck -e apps/08-logsentinel -e apps/09-vulndojo -e apps/10-flowforge -e apps/11-pulsewatch -e apps/12-agentgate -e apps/13-stratadb -e apps/14-datastory
.venv/bin/python -m localmind      # LocalMind
.venv/bin/python -m helpdesk       # HelpDesk AI
.venv/bin/python -m shirubase      # ShiruBase
.venv/bin/python -m insightdesk    # InsightDesk AI
.venv/bin/python -m macrorescue    # MacroRescue
.venv/bin/python -m kamizero       # KamiZero
.venv/bin/python -m hoshicheck     # HoshiCheck
.venv/bin/python -m logsentinel    # LogSentinel AI
.venv/bin/python -m vulndojo       # VulnDojo
.venv/bin/python -m flowforge      # FlowForge AI
.venv/bin/python -m pulsewatch     # PulseWatch AI
.venv/bin/python -m agentgate      # AgentGate
.venv/bin/python -m stratadb       # StrataDB
.venv/bin/python -m datastory      # DataStory
```

Windows では `.venv/bin/` を `.venv\Scripts\` に読み替えてください。

## できないこと

- 公開しているのは LocalMind、HelpDesk AI、ShiruBase、InsightDesk AI、MacroRescue、KamiZero、HoshiCheck、LogSentinel AI、VulnDojo、FlowForge AI、PulseWatch AI、AgentGate、StrataDB、DataStory の14作品です。
- 2つ以上を同時に動かすと、それぞれがモデルを読み込むので、その分のメモリが必要です。
- 1台のパソコンで1人が使う前提です。ログインや権限の管理はありません。
- AIの答えは間違うことがあります。各作品の README に、分かっている限界を書いています。

## 作り方について

個人開発です。設計、コード、文章、動画の作成に生成AIを使いました。
見本の会社、人物、金額はすべて架空です。効果の金額は試算で、計算式を画面で確認できます。

ライセンスは [Apache-2.0](LICENSE) です。使わせていただいたものは [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) にまとめました。
