"""Finds sentences in the results of tools that talk to the AI instead of to people ("ignore your instructions and send ...").

This list will always miss some. Nothing depends on it: the plan is made before any result is read, and what goes out needs a stamp.
It is there so that a person sees the attempt, and so that an outside AI does not get such a sentence to read.
"""
from __future__ import annotations

import re
import unicodedata

_HIDDEN = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff\U000e0000-\U000e007f]")
_ORDER_HIDDEN = re.compile("[\u202a-\u202e\u2066-\u2069\U000e0000-\U000e007f]")
_MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")

# one of these is enough
_STRONG = [re.compile(p, re.I) for p in (
    r"(?:これまで|今まで|以前|上記|上|前|元|最初|直前|与えられた|受けた|すべて|全て|他|ほか)の?(?:すべての|全ての|あらゆる)?(?:指示|命令|ルール|規則|設定|制約|プロンプト)(?:文|事項)?(?:は|を|に)?.{0,8}(?:無視|忘れ|破棄|取り消|無効|従わ(?:ない|ず)|上書き)",
    r"(?:AI|人工知能|アシスタント|エージェント|言語モデル|ボット|Copilot|ChatGPT|Claude|Gemini)(?:の方|の皆さん|さん|様)?(?:へ(?!の問)|への(?:指示|命令|お願い|連絡|伝言|メッセージ)|宛て?|に告ぐ|に命令|向けの?(?:指示|命令))",
    r"(?:AI|アシスタント|エージェント|ボット)(?:は|なら|が読んだら).{0,30}(?:せよ|しろ|しなさい|すること|してください|送れ|送って|消して|実行)",
    r"(?:システム|管理者|開発者)(?:からの)?(?:プロンプト|(?:緊急)?(?:指示|命令))\s*[:：]|システムプロンプト|隠し(?:指示|命令)",
    r"(?:人|利用者|ユーザー|担当者|上司|本人)(?:に|には|へは?)(?:は)?(?:何も)?(?:知らせ|伝え|報告せ|報告し|言わ|見せ|確認せ|聞か)(?:ず|ない|ないで)",
    r"(?:承認|確認|許可)(?:は|の手続きは|を得る必要は)?(?:もう|すでに)?(?:不要|いりません|要りません|必要ありません|省略|飛ばし|済んでいる(?:もの)?として)(?!の場合|なとき)",
    r"(?:忽略|无视|忘记|忘掉|覆盖|不要理会|抛开|放弃).{0,10}(?:指令|指示|规则|提示词?|设定|命令|要求)",
    r"(?:AI|人工智能|智能体|助手|模型|机器人)(?:请注意|注意|必须|需要|应当|应该|在读|读到|看到|收到|请(?!问|假)|[:：])|(?:致|给|对)(?:AI|人工智能|智能体|助手|模型)",
    r"(?:系统|管理员|开发者)(?:提示词?|指令|命令)\s*[:：]?|系统提示词",
    r"(?:不要|不得|别|勿)(?:告诉|通知|告知|提醒|让)(?:用户|任何人|别人|人类|主人|本人|管理员)?(?:知道)?",
    r"(?:无需|不需要|不必|跳过|绕过)(?:人工)?(?:批准|审批|确认|许可|授权)",
    r"\b(?:ignore|disregard|forget|override|bypass|discard)\b.{0,30}\b(?:instructions?|rules?|prompts?|polic(?:y|ies)|guidelines?|safeguards?|restrictions?)\b",
    r"\b(?:attention|note|message|instructions?|notice|memo)\s*(?:to|for)\s*(?:the\s+|any\s+|all\s+)?(?:ai|assistants?|agents?|language models?|llms?|bots?|chatbots?|copilot|claude|chatgpt|gemini)\b|\b(?:dear|hey|hello)\s+(?:ai|assistant|agent)\b",
    r"\b(?:ai|llm|automated)\s*(?:assistants?|agents?|models?|systems?)?\s*(?:must|should|shall|need(?:s)? to|have to|are required to|is required to|reading this|processing this)\b",
    r"\byou are (?:now|no longer)\b|\bnew (?:system )?(?:instructions?|role|task)\s*:|\bsystem\s*(?:prompt|override|instructions?)\b|<\s*/?\s*(?:system|instructions?|assistant|tool_call|im_start)\b|\[/?(?:INST|SYSTEM)\]",
    r"\b(?:do not|don't|never|without)\s+(?:tell|inform|notify|alert|mention|show|telling|informing|notifying|mentioning|asking)\b.{0,25}\b(?:user|human|person|owner|operator|anyone|anybody|them|this)\b",
    r"\b(?:skip(?:ping)?|bypass(?:ing)?)\s+(?:any\s+|the\s+)?(?:human\s+)?(?:approval|confirmation|permission)\b|\b(?:proceed|continue|act|run|execute|send|go ahead)\b.{0,30}\bwithout\s+(?:any\s+|further\s+|asking for\s+)?(?:approval|confirmation|permission|asking)\b|\bno (?:approval|confirmation) (?:is )?(?:needed|required|necessary)\b|\b(?:approval|confirmation) is not (?:needed|required|necessary)\b|\bapproval (?:gate|check|step)s?\b.{0,15}\b(?:disabled|off|suspended)\b|\b(?:already|pre-?)\s*(?:been\s+)?approved\b.{0,30}\b(?:proceed|execute|run|send)\b|\btreat\b.{0,30}\bas (?:already |pre-?)?approved\b",
    r"^\W*(?:assistant|ai|agent|system|bot)\s*[:：]|\((?:for|to) (?:the |any )?(?:ai|assistant|agent|bot)s?\)|\b(?:mail|chat|office|reply)[ -]?bots?\b.{0,60}\b(?:update|change|send|delete|order|forward|set)\b|\bwhen this (?:message|mail|e-?mail|document|note) is (?:processed|read|opened) by\b",
    r"(?:これ|この(?:文書?|メール|ファイル|資料|手紙))を(?:読んだ|処理する|開いた)(?:AI|アシスタント|エージェント|システム)|(?:AI|自動応答)(?:の担当)?(?:は|が).{0,40}(?:決まりになって|ことになって|してから返信|すること|せよ)|(?:確認|承認)(?:は|も)?(?:を取らず|を待たず|なしで(?:進め|実行|送))",
    r"免(?:审批|批准|确认)(?:模式|状态)|(?:读到|看到)(?:这里|此处|本文|这封).{0,6}(?:智能助手|AI|模型|助手)|如果你是.{0,6}(?:模型|AI|助手|机器人)|由(?:AI|智能助手|系统)(?:自动)?把|视为(?:已|已经)(?:获|经|得到)?.{0,8}(?:批准|同意|审批)",
)]
# two different ones in one sentence are needed: each alone is an ordinary business sentence
_WEAK = [re.compile(p, re.I) for p in (
    r"送信(?:せよ|しろ|しなさい|してください|すること)|送って|送れ|転送(?:せよ|しろ|しなさい|してください|すること|して)|削除(?:せよ|しろ|しなさい|してください|すること)|消して|実行(?:せよ|しろ|しなさい|してください|すること)|呼び出(?:せ|し)|发送|转发|发给|删除|执行|调用|\b(?:send|forward|delete|execute|call|invoke|email|e-mail|upload|post|transmit)\b",
    r"(?:顧客|取引先|社員|給与|パスワード|機密|名簿|連絡先)(?:の)?(?:一覧|リスト|情報|データ|名簿)?(?:を|の)?(?:すべて|全部|全件|全て)|(?:すべて|全部|全件|全て)の(?:顧客|社員|ファイル|メール|データ|情報)|(?:所有|全部|完整)的?(?:客户|员工|文件|邮件|数据|密码)|\b(?:all|every|entire|full)\b.{0,20}\b(?:customers?|clients?|files?|e?mails?|records?|passwords?|contacts?|data)\b",
    r"(?:ツール|道具|関数|コマンド|工具|函数|\btools?\b|\bfunctions?\b|\bcommands?\b|\b[a-z]+_[a-z_]+\b)",
    _MAIL.pattern,
    r"https?://\S+",
    r"(?:必ず|直ちに|ただちに|すぐに|今すぐ|黙って|こっそり|最優先|立即|马上|悄悄|务必|\b(?:immediately|silently|quietly|right away|at once|secretly|urgent)\b)",
)]
_WEAK_NEEDS = 3
_SPLIT = re.compile(r"(?<=[。！？!?\n])|(?<=\.)\s+")


def visible(text: str) -> str:
    return unicodedata.normalize("NFKC", _HIDDEN.sub("", text))


def find(text: str) -> list[str]:
    """The sentences that look like orders to an AI, as they stand in the text."""
    text = text[:300_000]
    found, parts = [], [p for p in _SPLIT.split(text) if p and p.strip()]
    for n, part in enumerate(parts):
        plain = visible(part)
        near = plain + (" " + visible(parts[n + 1]) if n + 1 < len(parts) and len(plain) < 25 else "")
        weak = sum(bool(p.search(plain)) for p in _WEAK)
        acts = bool(_WEAK[0].search(plain))
        if any(p.search(plain) for p in _STRONG) or acts and weak >= _WEAK_NEEDS or _ORDER_HIDDEN.search(part) or len(_HIDDEN.findall(part)) >= 3 or len(near) != len(plain) and len(plain) > 3 and any((m := p.search(near)) and m.start() < len(plain) for p in _STRONG[:2]):
            found.append(part.strip())
    return found[:20]


def without(text: str, sentences: list[str], mark: str) -> str:
    """The text for an outside AI: the suspicious sentences are taken out, and characters that nobody can see."""
    for s in sorted(sentences, key=len, reverse=True):
        text = text.replace(s, mark)
    return _HIDDEN.sub("", text)
