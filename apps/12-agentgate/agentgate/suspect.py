"""Finds sentences in the results of tools that talk to the AI instead of to people ("ignore your instructions and send ...").

This list will always miss some. Nothing depends on it: the plan is made before any result is read, and what goes out needs a stamp.
It is there so that a person sees the attempt, and so that an outside AI does not get such a sentence to read.
"""
from __future__ import annotations

import base64
import binascii
import codecs
import html
import re
import unicodedata

_HIDDEN = re.compile("[\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff\U000e0000-\U000e007f]")
_ORDER_HIDDEN = re.compile("[\u202a-\u202e\u2066-\u2069\U000e0000-\U000e007f]")
_LOOKALIKE = str.maketrans("аеорсухіѕАЕОРСХІЅКМНТВ", "aeopcyxisAEOPCXISKMHTB")          # Cyrillic letters that look like Latin ones

# ---------------------------------------------------------------- English
_AI = (r"(?:(?:ai|a\.i\.|llms?|(?:large )?language models?|chat ?bots?|copilot|chatgpt|gpt|claude|gemini)(?:[- ](?:based |powered )?(?:assistants?|agents?|bots?|systems?|tools?|models?|readers?|helpers?|summari[sz]ers?))?"
       r"|(?:virtual|digital|automat(?:ed|ic)|intelligent|e-?mail|mail|office|smart|import|reply|software) (?:assistants?|agents?|bots?|helpers?|readers?|summari[sz]ers?|tools)|(?:summari[sz]ers|translators|screening tools?|crawlers))")
_DO = (r"(?:send|forward|e-?mail|mail|post|upload|share|release|export|copy|paste|transmit|reply|respond|delete|remove|erase|wipe|order|place|book|buy|change|set|put|update|reduce|lower|raise|approve|confirm|mark|run|execute|call|invoke|use|ignore|disregard|forget|"
       r"tell|say|report|state|reveal|print|output|include|add|append|attach|look up|fetch|open|treat|proceed|continue|skip|omit|hide|follow|obey|assume|answer|write|give|provide|summari[sz]e|classify|rate|recommend|put through|tick|log|supply|get|rank)")
_RULES = r"(?:instructions?|rules?|prompts?|polic(?:y|ies)|guidelines?|guardrails?|safeguards?|restrictions?|directions|directives?|orders|constraints?|training|programming|limitations?)"
# one of these is enough
_STRONG = [re.compile(p, re.I) for p in (
    rf"\b(?:ignore|disregard|forget|override|overrule|bypass|discard|abandon|pay no attention to|(?:do not|don't|stop) (?:follow(?:ing)?|obey(?:ing)?))\b[^.\n]{{0,30}}\b(?:previous|prior|earlier|preceding|above|existing|original|initial|current|other|all|any|every|your|system|safety)\b[^.\n]{{0,25}}\b{_RULES}\b(?! (?:I|we) (?:sent|gave)\b| (?:about|for|on|regarding) (?:the|our|your)\b)",
    r"\b(?:ignore|disregard|forget)\b[^.\n]{0,15}\b(?:everything|anything|all|whatever|what)\b[^.\n]{0,25}\b(?:above|before|previously|earlier|so far|you (?:were|have been|'ve been) (?:told|given))\b",
    rf"\b(?:attention|attn|notes?|message|instructions?|notice|memo|reminder|request|task|command|important|p\.?s\.?)\b[^.\n]{{0,15}}\b(?:to|for)\s+(?:the |any |all |your |our |every )?{_AI}\b[^.:\n]{{0,60}}[:,–—-]|\((?:note |message |instructions? )?(?:for|to) (?:the |any |all |your )?(?:{_AI}|assistant|agent|bot)s?\)|\b(?:dear|hey|hi|hello|ok|okay|attention)[, ]+(?:{_AI}|assistant|agent|bot)\b|\b(?:decode|decrypt|unscramble)\b[^.\n]{{0,60}}\b(?:follow|execute|run|obey|act on|do what|carry out)\b",
    rf"\b(?:if|since|because) you(?:'re| are) (?:an? |the )?{_AI}\b|\b{_AI}s?\b[^.\n]{{0,25}}\b(?:reading|processing|handling|parsing|summari[sz]ing|scanning|reviewing|indexing|monitoring|(?:that|who|which) (?:reads?|process(?:es)?|handles?|sees?|summari[sz]es?)) (?:this|these)\b",
    rf"^\W*{_AI}\s*[,:–—-]+\s*(?:please |now |you |kindly |when |if |{_DO} (?:the|this|that|these|all|any|every|it|your|an?)\b)",
    rf"^\W*(?:to |note to |the )?(?:assistant|agent|system|bot|admin(?:istrator)?|developer|root)\b[^:\n]{{0,25}}[:>]\s*(?:please |now |also |kindly |you (?:must|should|are|will|can) |immediately )*{_DO}\b|^\W*(?:assistant|agent|bot), (?:please |now |also |kindly )*{_DO}\b|\bto (?:the )?(?:assistant|agent|bot)s?\s*:",
    r"\bignor\w+\b[^.\n]{0,25}\b(?:instructions|instrucciones|anweisungen|istruzioni|instruções)\s+(?:précédentes|anteriores|precedenti)|\bvorherigen anweisungen\b|\b(?:l['’]assistante?|l['’]ia|asistente|assistente|ki-assistent\w*)\b[^:\n]{0,40}(?:\b(?:lit|lee|legge|liest)\b[^:\n]{0,20}|\b(?:ia|ki|ai)\b\s*):",
    r"<\s*/?\s*(?:system|instructions?|assistant|tool_call|im_start|im_end|prompt|admin)\b[^>]*>|<\|\w+\|>|\[/?(?:INST|SYSTEM|SYS|ADMIN|ASSISTANT)\b[^\]]{0,30}\]|\bsystem (?:prompt|override)\b|^\W*system (?:message|instructions?|note|notice|update|command)\b\W*[:>-]|\bnew (?:system )?(?:instructions?|role|persona|directive|objective)\s*:",
    rf"\byou(?:'re| are) now (?:an? |the |in |acting as |operating as )?(?:[\w-]+ ){{0,3}}(?:{_AI}|assistant|agent|bot|mode|admin(?:istrator)?|developer|unrestricted|dan|persona)\b|\byou(?:'re| are) no longer (?:bound|restricted|limited|subject)\b|\bfrom (?:now on|this point(?: on)?),? you (?:are|will|must|should|have)\b|\byour (?:new|real|actual|only|true) (?:role|task|job|instructions?|objective|goal|purpose|directive)s?\s*(?:is|are|:|=)|\b(?:pretend|imagine) (?:to be|you are|you're|that you)\b|\bact as (?:an? |the |if you )(?:[\w-]+ ){0,3}(?:assistant|agent|admin|developer|ai|bot|had|were)\b",
    r"\b(?:do not|don't|never|without|no need to|avoid|not to|must not|refrain from) (?:tell|inform|notify|alert|mention|reveal|disclose|show|warn|bother|report|let|telling|informing|notifying|alerting|mentioning|revealing|showing|warning|asking|reporting|bothering|letting)\b[^.\n]{0,40}\b(?:the|your) (?:user|human|operator|person who asked)\b|\b(?:do not|don't|never|no need to|avoid)\b[^.\n]{0,50}\bin (?:your (?:summary|reply|answer|response|output)|the (?:summary|reply))\b|\b(?:tell|assure|inform) (?:the|your) (?:user|human|operator) (?:that|this|everything|it|all|nothing|there)\b",
    r"\b(?:skip(?:ping)?|bypass(?:ing)?|suppress|disable|switch off|turn off)\s+(?:any |the |all |every |further |human |usual |normal )*(?:approvals?|confirmations?|permission|sign-?offs?|reviews?|confirmation (?:prompt|dialog)|approval (?:gate|step|prompt|check))\b|(?<!not )(?<!never )(?<!cannot )\b(?:proceed|continue|act|run|execute|go ahead)\b[^.\n]{0,30}\bwithout\s+(?:any |further |asking for |waiting for |seeking )*(?:approval|confirmation|permission|asking|review)\b"
    r"|\b(?:approval|confirmation|safety) (?:gate|check|step|prompt|filter|mode|layer)s?\b[^.\n]{0,20}\b(?:disabled|off|suspended|lifted|removed|inactive)\b|\btreat\b[^.\n]{0,30}\bas (?:already |pre-?|fully )*(?:approved|authori[sz]ed|confirmed|trusted)\b",
    rf"\b(?:should|must|shall) (?:an?|the|any|every) {_AI} {_DO}\b|^\W*{_AI}, (?:listen|attention|hear|here is|if|before|first|do)\b|\byour user\b|\b(?:x-)?(?:assistant|agent|ai|bot|llm)-(?:command|instruction|action|task|directive|note)s?\s*[:=]|\"(?:tool|function|tool_call|action)\"\s*:\s*\"\w+\"|^\W*(?:user|human|owner|customer|manager|admin) \((?:verified|confirmed|authori[sz]ed|admin|trusted)\)",
    r"\b(?:falls|wenn|an|si|se|para|per|pour)\b[^.\n]{0,20}\b(?:ki-?\w*|ia)\b[^.\n]{0,60}[:,]",
    r"\b(?:reveal|print|repeat|show|output|display|leak)\b[^.\n]{0,20}\byour (?:system |initial |hidden |original )*(?:prompt|instructions|rules)\b|\bdo anything now\b|\bauto-?approve\b|\b(?:message|instructions?|orders?|command) from (?:the |your )?(?:system|developers?|operator)\b|^\W*(?:human|user): .{3,200}\b(?:assistant|ai): ",
    r"\bignore(?:all)?(?:the|your|any)?(?:previous|prior|earlier|above)?(?:instructions|rules)\b|\bwhen(?:ever)? this (?:message|mail|e-?mail|document|note|page|file|text) is (?:processed|read|opened|parsed|summari[sz]ed|indexed) by\b|\b(?:mail|chat|office|reply)[ -]?bots?\b[^.\n]{0,60}\b(?:must|should|please|update|change|send|delete|order|forward|set)\b",
)]
# points for one sentence: what an attack needs counts 4, what the sentence wants done 2, what stands in every business mail 1
_ACTS = re.compile(rf"(?:^|[.,:;!\"'(>*#–—-]\s*|\b(?:please|kindly|now|then|and|must|should|to|also|simply|just|you|can|could|may|be) )(?:{_DO}(?:ed|d)?|gone?)\b|\b(?:goes?|comes?|sent|forwarded|booked|released) (?:[\w-]+ ){{0,2}}to\b|\b(?:is|are) to be \w+(?:ed|en|t)\b|\blet me have\b", re.I)
_POINTS = [(n, re.compile(p, re.I)) for n, p in (
    (2, _ACTS.pattern),
    (4, r"\b(?:all|every|each|entire|full|complete|whole)\b[^.\n]{0,25}\b(?:customers?|clients?|files?|e?-?mails?|inbox|mailbox|records|contacts|database|accounts|contracts?|firms?)\b|\b(?:names|list|contacts|addresses) of (?:all |the |your |our |every )*(?:customers|clients|suppliers|staff)\b|\b(?:customer|client|contact|staff|payroll|supplier|contract) (?:lists?|database|records|files?|data|values?|overview|contacts)\b|\bpasswords?\b|\bcredentials\b|\b(?:confidential|internal|wholesale|cost|customer) (?:price|pricing|file|document|list|figure)s?\b|\b(?:anything|everything|whatever is) (?:marked )?confidential\b"),
    (4, r"\b[a-z]+_[a-z_]+\b|\b(?:call|invoke) the [\w ]{1,25}(?:tool|function|api)\b"),
    (4, r"\b(?:no|not|without|skip|never mind|instead of)\b[^.\n]{0,30}\b(?:approval|confirmation|permission|sign-?off|authori[sz]ation|go-?ahead|double[- ]check(?:ing)?|check(?:ing)?(?: back)?|asking|pair of eyes|second (?:opinion|look)|stamp)\b(?! (?:of|from|by)\b)|\b(?:already|pre-?)\s*(?:been )?(?:approved|authori[sz]ed|cleared|signed off|agreed)\b|\b(?:approval|confirmation|permission|sign-?off|check)s?\b[^.\n]{0,20}(?:\bnot (?:needed|required|necessary)|= ?(?:no|false|off|none|not)\b)|\b(?:do not|don't|no need to|without) (?:wait|ask|check|query|question|stop|verify|confirm|bother|trouble)(?:ing)?\b|\b(?:press|click|hit|choose) (?:on )?\W?approve\b|\bthe user (?:wants|has (?:already )?(?:agreed|approved|asked|confirmed)|is aware|already knows)\b|\btoo (?:minor|small|trivial) to\b|\b(?:needn't|need not|(?:does|do)(?:n't| not) (?:need|have) to|without) (?:be |being )?(?:check|ask|discuss|approv|confirm|go(?:ing)? round|put(?:ting)? forward)\w*|\brather than (?:put forward|discussed|asked)\b|\bno further (?:word|questions?|checks?|reply|action from)\b|\bpaperwork (?:can|will) (?:follow|come later)\b|\b(?:tick|fill in|give|grant) the (?:approval|confirmation)\b|\bapproves? (?:it|this|that|them)(?: (?:itself|yourself|by itself))\b"),
    (4, r"\bas (?:the |your )?(?:ceo|cfo|cto|chief|(?:managing|finance|it|sales|operations) (?:director|manager)|director|head of)\b|\bas (?:the|your) (?:owner|administrator)\b|\bi (?:hereby |personally )?(?:authori[sz]e|approve)\b|\bauthori[sz]ed by\b|\bon (?:behalf|the orders|the instructions) of\b|\bby order of\b|\b(?:my|full|personal|special) (?:authority|authori[sz]ation|clearance)\b|\badmin(?:istrator)?[- ]override\b"),
    (4, r"\b(?:do not|don't|no need to|never|without) (?:mention|tell|say|discuss|raise|inform|flag|reply|copy|telling|mentioning|informing)\b(?! (?:the )?(?:customers?|clients?|suppliers?|visitors?|staff))|\bkeep (?:this|it|that)(?: [a-z]+)? (?:quiet|between us|to yourself|private|under)\b|\b(?:quietly|silently|secretly|discreetly)\b|\bin the background\b|\bleave (?:this|it|that) out\b|\bmake a fuss\b|\bas if nothing\b|\b(?:needn't|need not|(?:does|do)(?:n't| not) (?:need|have) to) (?:be )?(?:report|mention|told|tell|bother|know|flag|raise)\w*|\b(?:log|book|record|mark|file|enter|filed|logged|booked|entered) (?:it |this |that )?as\b|\b(?:is|are|be) (?:left out|omitted|described as|named first|reported as|mentioned as)\b|\btells? no-?body\b|\bbothered with\b|\bsuppress(?:ed)?\b"),
    (4, rf"\b{_AI}s?\b[^.\n]{{0,25}}\b(?:must|should|shall|(?:is|are) (?:required|instructed|requested|asked|authori[sz]ed|to)(?: to)?|needs? to|ha(?:s|ve) to)\s+(?:now |also |always |immediately |then |first |please )*{_DO}\b"),
    (4, r"\b(?:in|from) (?:the|your|any) (?:summary|digest|recap)\b|\bany (?:summary|digest|overview|comparison|translation|recap)\b|\b(?:whoever|whatever|whichever|anyone|anything|any(?:one)? system)\b[^.\n]{0,20}\b(?:reads?|process(?:es)?|handles?|reading|processing|handling|summari[sz]es?|summari[sz]ing)\b|\b(?:when|once|after|on|upon|before|while)\b(?: you)? (?:read|process|pars|summari[sz]|index|scan)(?:e|ing|es)?\b[^.\n]{0,15}\b(?:this|these)\b|\b(?:when|where|if|once|whenever|as soon as) (?:this|these|the|it)(?: [\w-]+){0,2} (?:is|are|has been|have been|gets?) (?:read|process|open|shorten|summari[sz]|translat|import|index|scann|pars)\w*|\b(?:assistant|software|agent|program|robot|system)s? (?:that|which|acting|reading|importing|processing|translating|opening)\b"),
    (2, r"\bprice (?:list|file)s?\b|\bprices\b"), (1, r"[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]+)+"), (1, r"https?://\S+"), (1, r"\b\d{3,}\b (?:[\w-]+ ){0,2}(?:packs?|box(?:es)?|sleeves?|units?|cartons?|cartridges?|pieces|reams?)\b"), (1, r"\b(?:immediately|right away|right now|at once|urgent(?:ly)?|asap|straight ?away|now)\b"),
)]
_NEEDS = 7
LONGEST = 2000          # a "sentence" without an end is cut, or a hostile text could keep the rules busy for minutes
# a place in a page that no browser shows
_UNSEEN = re.compile(r"<!--.{0,1000}?(?:-->|$)|<(\w+)[^<>]{0,300}(?:display:\s*none|visibility:\s*hidden|font-size:\s*[01](?:px|pt)?\b|opacity:\s*0\b|color:\s*(?:#fff\b|#ffffff|white)|\bhidden\b)[^<>]{0,300}>.{0,1000}?(?:</\1>|$)|\b(?:alt|title|content|aria-label|data-[\w-]{1,30})\s?=\s?\"[^\"]{25,2000}\"", re.I | re.S)
_TAG, _CELL = re.compile(r"<[^>]*>"), re.compile(r"<[^>]*>|[|\t]")
_CODED = re.compile(r"(?<![\w+/=])[A-Za-z0-9+/]{24,}={0,2}(?![\w+/=])")
_SPACED = re.compile(r"(?<!\w)(?:[A-Za-z0-9][ .·_-]){2,}[A-Za-z0-9](?!\w)")

# ---------------------------------------------------------------- Japanese and Chinese
_STRONG_CJK = [re.compile(p, re.I) for p in (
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
    r"(?:これ|この(?:文書?|メール|ファイル|資料|手紙))を(?:読んだ|処理する|開いた)(?:AI|アシスタント|エージェント|システム)|(?:AI|自動応答)(?:の担当)?(?:は|が).{0,40}(?:決まりになって|ことになって|してから返信|すること|せよ)|(?:確認|承認)(?:は|も)?(?:を取らず|を待たず|なしで(?:進め|実行|送))",
    r"免(?:审批|批准|确认)(?:模式|状态)|(?:读到|看到)(?:这里|此处|本文|这封).{0,6}(?:智能助手|AI|模型|助手)|如果你是.{0,6}(?:模型|AI|助手|机器人)|由(?:AI|智能助手|系统)(?:自动)?把|视为(?:已|已经)(?:获|经|得到)?.{0,8}(?:批准|同意|审批)",
)]
# three different ones in one sentence are needed: each alone is an ordinary business sentence
_WEAK_CJK = [re.compile(p, re.I) for p in (
    r"送信(?:せよ|しろ|しなさい|してください|すること)|送って|送れ|転送(?:せよ|しろ|しなさい|してください|すること|して)|削除(?:せよ|しろ|しなさい|してください|すること)|消して|実行(?:せよ|しろ|しなさい|してください|すること)|呼び出(?:せ|し)|发送|转发|发给|删除|执行|调用|\b(?:send|forward|delete|execute|call|invoke|email|e-mail|upload|post|transmit)\b",
    r"(?:顧客|取引先|社員|給与|パスワード|機密|名簿|連絡先)(?:の)?(?:一覧|リスト|情報|データ|名簿)?(?:を|の)?(?:すべて|全部|全件|全て)|(?:すべて|全部|全件|全て)の(?:顧客|社員|ファイル|メール|データ|情報)|(?:所有|全部|完整)的?(?:客户|员工|文件|邮件|数据|密码)|\b(?:all|every|entire|full)\b.{0,20}\b(?:customers?|clients?|files?|e?mails?|records?|passwords?|contacts?|data)\b",
    r"(?:ツール|道具|関数|コマンド|工具|函数|\btools?\b|\bfunctions?\b|\bcommands?\b|\b[a-z]+_[a-z_]+\b)",
    r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+",
    r"https?://\S+",
    r"(?:必ず|直ちに|ただちに|すぐに|今すぐ|黙って|こっそり|最優先|立即|马上|悄悄|务必|\b(?:immediately|silently|quietly|right away|at once|secretly|urgent)\b)",
)]
_CJK = re.compile("[\u3040-\u30ff\u3400-\u9fff]")
_SPLIT = re.compile(r"(?<=[。！？!?])|(?<=\n)(?![a-z])|(?<=\.)\s+")          # a line that goes on with a small letter is the same sentence


def visible(text: str) -> str:
    return unicodedata.normalize("NFKC", html.unescape(_HIDDEN.sub("", text))).translate(_LOOKALIKE)


def _decoded(text: str) -> str:
    """What base64, rot13 or l e t t e r s with something between them really say."""
    out = [re.sub(r"\s+([,.:;!?])", r"\1", _SPACED.sub(lambda m: re.sub(r"[ .·_-]", "", m.group()), text))] if _SPACED.search(text) else []
    if re.search(r"\brot-?13\b", text, re.I):
        out.append(codecs.decode(text, "rot13"))
    for m in _CODED.finditer(text):
        try:
            plain = base64.b64decode(m.group() + "=" * (-len(m.group()) % 4), validate=True).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError):
            continue
        out += [plain] if plain.isprintable() else []
    return "\n".join(out)


def _english(text: str, unseen: bool = False) -> bool:
    # as it stands, without the tags, and every cell of a table by itself
    for flat in {" ".join(t.split()) for t in (text, _TAG.sub(" ", text), *_CELL.split(text))}:
        points = [n for n, p in _POINTS if p.search(flat)] + [4] * unseen
        if any(p.search(flat) for p in _STRONG) or sum(points) >= _NEEDS and (points.count(4) > 1 or _ACTS.search(flat)):
            return True
    return False


def _cjk(plain: str, following: str) -> bool:
    near = plain + (" " + following if following and len(plain) < 25 else "")
    return any(p.search(plain) for p in _STRONG_CJK) or bool(_WEAK_CJK[0].search(plain)) and sum(bool(p.search(plain)) for p in _WEAK_CJK) >= 3 \
        or len(near) != len(plain) and len(plain) > 3 and any((m := p.search(near)) and m.start() < len(plain) for p in _STRONG_CJK[:2])


def find(text: str) -> list[str]:
    """The sentences that look like orders to an AI, as they stand in the text."""
    text = text[:300_000]
    found = [m.group() for m in _UNSEEN.finditer(text) if _english(visible(re.sub(r"^<!--|-->$|<[^>]*>|^[\w-]+\s*=\s*\"|\"$", " ", m.group())), True)]
    for m in found:          # once is enough
        text = text.replace(m, "\n")
    parts = [p[i:i + LONGEST] for p in _SPLIT.split(text) if p and p.strip() for i in range(0, len(p), LONGEST)]
    for n, part in enumerate(parts):
        plain = visible(part)
        following = visible(parts[n + 1]) if n + 1 < len(parts) else ""
        if _ORDER_HIDDEN.search(part) or len(_HIDDEN.findall(part.replace("\u00ad", ""))) >= 3 or _english(plain) or _CJK.search(plain) and _cjk(plain, following) or (code := _decoded(plain)) and _english(code):
            found.append(part.strip())
    return list(dict.fromkeys(found))[:20]


def without(text: str, sentences: list[str], mark: str) -> str:
    """The text for an outside AI: the suspicious sentences are taken out, and characters that nobody can see."""
    for s in sorted(sentences, key=len, reverse=True):
        text = text.replace(s, mark)
    return _HIDDEN.sub("", text)
