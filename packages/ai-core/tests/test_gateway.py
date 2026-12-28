"""What may leave the PC. The fake API server records every byte that is sent."""
import ast
import json
from pathlib import Path

import pytest

from ai_core import keys, sensitivity, verify
from ai_core.core import Core
from ai_core.errors import AIError

SECRETS = ["田中太郎", "090-1234-5678", "tanaka@example.co.jp", "東京都千代田区丸の内1-2-3", "1985年4月12日",
           "sk-abcdefghijklmnopqrstuvwx", "4111 1111 1111 1111"]
PERSONAL = ("氏名：田中太郎、電話 090-1234-5678、メール tanaka@example.co.jp、住所 東京都千代田区丸の内1-2-3、"
            "生年月日 1985年4月12日。APIキーは sk-abcdefghijklmnopqrstuvwx、カードは 4111 1111 1111 1111。")
SECRETS_EN = ["Karen Whitfield", "01632 960 145", "karen.whitfield@example.com", "14 Mill Lane, Ashcombe", "ZZ99 1AB", "14 March 1985", "QQ 12 34 56 C",
              "sk-abcdefghijklmnopqrstuvwx", "4111 1111 1111 1111"]
PERSONAL_EN = ("Name: Karen Whitfield, phone 01632 960 145, e-mail karen.whitfield@example.com, address 14 Mill Lane, Ashcombe ZZ99 1AB, date of birth 14 March 1985, "
               "National Insurance number QQ 12 34 56 C. The API key is sk-abcdefghijklmnopqrstuvwx and the card 4111 1111 1111 1111.")
PUBLIC_EN = "Please describe the public holidays in the United Kingdom in two sentences."
PUBLIC = "日本の祝日について、短く説明してください。"


def user(text):
    return [{"role": "user", "content": text}]


@pytest.fixture
def core(api, monkeypatch):
    c = Core("test")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", api.url)
    from ai_core import providers
    monkeypatch.setitem(providers.BASE_URLS, "openai", api.url + "/v1")
    monkeypatch.setitem(providers.BASE_URLS, "gemini", api.url + "/v1")
    for p in ("anthropic", "openai", "gemini", "compatible"):
        keys.save(p, "test-key-123456")
    c.settings.update({"engine": "auto", "provider": "openai", "provider_model": "fake-1", "provider_url": api.url + "/v1",
                       "external_max": "internal", "confirm_external": False})
    yield c
    c.close()


@pytest.mark.parametrize("provider", ["anthropic", "openai", "gemini", "compatible"])
def test_public_text_reaches_every_provider(core, api, provider):
    core.settings.update({"provider": provider})
    text, info = core.gateway.text(user(PUBLIC), "t")
    assert text == api.reply and info["destination"] == "external"
    assert PUBLIC in api.sent


@pytest.mark.parametrize("language", ["en", "ja"])
@pytest.mark.parametrize("engine", ["local", "auto", "none"])
@pytest.mark.parametrize("limit", ["public", "internal"])
@pytest.mark.parametrize("confirm", [True, False])
@pytest.mark.parametrize("provider", ["anthropic", "openai", "gemini", "compatible"])
def test_personal_data_never_leaves_under_any_setting(core, api, engine, limit, confirm, provider, language):
    core.settings.update({"engine": engine, "external_max": limit, "confirm_external": confirm, "provider": provider})
    personal, public, secrets, please = (PERSONAL_EN, PUBLIC_EN, SECRETS_EN, "Please correct this sentence: ") if language == "en" else (PERSONAL, PUBLIC, SECRETS, "次の文を直してください。")
    conversations = [user(personal), user(personal + " " + public),
                     [*user(personal), {"role": "assistant", "content": "OK."}, *user(public)],       # in the history
                     [{"role": "system", "content": "The contact is: " + personal}, *user(public)],   # in the system text
                     *[user(please + s) for s in secrets]]
    for messages in conversations:
        list(core.gateway.run(messages, "t", confirmed=True))
    for secret in secrets:
        assert secret not in api.sent


@pytest.mark.parametrize("text", [PERSONAL, PERSONAL_EN])
def test_guard_stops_text_that_masking_missed(core, api, monkeypatch, text):
    """Second line of defence: classification and masking both fail, the last check still stops it."""
    real, calls = sensitivity.classify, []

    def broken(*a, **k):
        calls.append(1)
        return {"level": "public", "reasons": []} if len(calls) == 1 else real(*a, **k)
    monkeypatch.setattr(sensitivity, "classify", broken)
    monkeypatch.setattr(sensitivity, "mask", lambda t: (t, 0))
    with pytest.raises(AIError) as e:
        core.gateway.text(user(text), "t")
    assert e.value.code == "egress_blocked" and not api.requests


@pytest.mark.parametrize("change", [{"external_lock": True}, {"engine": "local"}, {"engine": "none"}])
def test_switches_stop_everything(core, api, change):
    core.settings.update(change)
    with pytest.raises(AIError):
        core.gateway.text(user(PUBLIC), "t")
    assert not api.requests


def test_level_decides(core, api):
    core.settings.update({"external_max": "public", "extra_confidential": ["かもめ計画"]})
    plan = lambda text, **k: core.gateway.plan(user(text), **k)  # noqa: E731
    assert plan(PUBLIC)["destination"] == "external"
    assert plan("社内の会議の議事録を直して")["level"] == "internal"
    assert plan("社内の会議の議事録を直して")["destination"] == "none"
    assert plan("かもめ計画の予定")["level"] == "confidential"
    assert plan(PUBLIC, floor="confidential")["destination"] == "none"
    assert plan(PUBLIC, local_only=True)["destination"] == "none"
    assert not api.requests


def test_confirmation_shows_exactly_what_is_sent(core, api):
    core.settings.update({"confirm_external": True})
    events = list(core.gateway.run(user(PUBLIC), "t"))
    assert [e["type"] for e in events] == ["confirm"] and not api.requests
    list(core.gateway.run(user(PUBLIC), "t", confirmed=True))
    assert json.loads(api.requests[0]["raw"])["messages"] == events[0]["outgoing"]


@pytest.mark.parametrize("status,code", [(401, "key_invalid"), (403, "key_invalid"), (404, "api_model_unknown"), (429, "api_limit"), (400, "api_error")])
@pytest.mark.parametrize("provider", ["anthropic", "openai"])
def test_api_errors_become_messages(core, api, status, code, provider):
    core.settings.update({"provider": provider})
    api.status = status
    with pytest.raises(AIError) as e:
        core.gateway.text(user(PUBLIC), "t")
    assert e.value.code == code


def test_offline(core):
    core.settings.update({"provider": "compatible", "provider_url": "http://127.0.0.1:9/v1"})
    with pytest.raises(AIError) as e:
        core.gateway.text(user(PUBLIC), "t")
    assert e.value.code == "offline"


def test_bad_key_falls_back_to_the_local_model(core, api, model):
    core.runtime.start(model())
    api.status = 401
    events = list(core.gateway.run(user(PUBLIC), "t"))
    assert [e["type"] for e in events][:2] == ["route", "fallback"]
    assert events[1]["code"] == "key_invalid" and any(e["type"] == "delta" for e in events)
    assert [r["destination"] for r in core.store.audit_rows()] == ["local", "external"]


def test_http_address_is_refused_unless_local(core):
    core.settings.update({"provider": "compatible", "provider_url": "http://example.com/v1"})
    with pytest.raises(AIError) as e:
        core.gateway.text(user(PUBLIC), "t")
    assert e.value.code == "url_not_https"


def test_no_model_and_crash(core, model, monkeypatch):
    core.settings.update({"engine": "local"})
    with pytest.raises(AIError) as e:
        core.gateway.text(user(PUBLIC), "t")
    assert e.value.code == "no_model"
    monkeypatch.setenv("FAKE_LLAMA", "crash")
    with pytest.raises(AIError) as e:
        core.runtime.start(model())
    assert e.value.code == "model_crashed" and not core.runtime.running()


def test_too_long(core, model):
    core.settings.update({"engine": "local"})
    core.runtime.start(model())
    with pytest.raises(AIError) as e:
        core.gateway.text(user("あ" * 50000), "t")
    assert e.value.code == "too_long"


def test_audit_never_contains_the_text(core, api, home):
    core.gateway.text(user(PUBLIC), "t")
    list(core.gateway.run(user(PERSONAL), "t"))
    raw = (home / "ai-core.db").read_bytes()
    assert PUBLIC.encode() not in raw and "田中太郎".encode() not in raw
    rows = core.store.audit_rows()
    assert rows[1]["destination"] == "external" and rows[0]["destination"] == "none" and rows[0]["result"] == "confidential_no_model"


def test_only_the_gateway_can_call_a_provider():
    """A second way out would make every other test here worthless."""
    root = Path(__file__).resolve().parents[3]
    for path in [*root.glob("packages/*/*/*.py"), *root.glob("apps/*/*/*.py")]:
        if path.parent.name == "tests" or path.name == "providers.py":
            continue
        source = path.read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(source)):
            names = [a.name for a in node.names] if isinstance(node, (ast.Import, ast.ImportFrom)) else []
            assert not {"openai", "anthropic"} & {n.split(".")[0] for n in names}, path
            if "providers" in names:
                assert path.name in ("gateway.py", "server.py"), path
        if path.name == "server.py":
            assert "providers.stream" not in source


# ---------------------------------------------------------------- sentences and their source
SOFT = "新しいソフトを入れたい 注意\n無料のソフトでも申請が必要です。会社での利用が有料のものがあるためです。"


@pytest.mark.parametrize("question,answer,source,ok", [
    ("去年の12月に一泊で出張したんですが 日当っていくらでしたっけ", "去年の12月の一泊出張の日当は、1日2,000円でした[1]。", "国内出張の日当は、1日2,000円とする。\n2 日帰り出張の日当は、1日1,000円とする。", True),
    ("今年の1月の出張は 戻ってから何日以内に精算する決まりでしたか", "今年の1月の出張は、戻ってから10日以内に精算する決まりでした[1]。", "旅費は、出張が終わった日から10日以内に、領収書を付けて精算する。", True),
    ("会社の車を借りたい", "会社の車は借りられません[1]。", "経費は、翌月の5日までに申請する。", False),
    ("朝出てその日の夜に帰る出張でもお金つきますか", "朝出てその日の夜に帰る出張でも、宿泊費は発生しないためお金はつきません[1]。", "宿泊費は、1泊12,000円を上限として実費を支給する。", False),
    ("日帰りの出張でもお金つきますか", "日帰りの出張でもお金はつきません[1]。", "タクシーは、深夜に利用できる。所属長が承認する。", False),
    ("私物のスマホに資料を入れてもいい？", "私物のスマホに資料を入れてはいけません[1]。", "私物の端末やスマホに、会社の資料を保存してはならない。私物の利用は認めない。", True),
    ("週末にノートPC家に持って帰りたいんですけど", "持ち出しはできません[1]。", "パソコンを社外に持ち出すときは、所属長の承認を受け、持ち出し台帳に記入します。", False),
    ("免許を取って半年の人は運転できる？", "社用車は運転できません[1]。", "社用車を運転できるのは、免許を取ってから1年以上の社員とする。", True),
    ("名刺がなくなりそう どこに頼めば作ってもらえますか", "名刺は作ってもらえません[1]。", "使わなくなった名刺は、細かく切って捨てる。", False), ("在宅は何日まで？", "週3日までです[1]。", "在宅勤務は、週3日までとする。", True),
    ("一週間休んでるけど診断書って出さないとダメ", "一週間休む場合は、医師の診断書は提出しなくてよいです[1]。", "病気で続けて4日以上休むときは、医師の診断書を提出する。", False),
    ("3日休んだら診断書は必要？", "3日休む場合は、診断書は必要ありません[1]。", "続けて4日以上休むときは、診断書を提出する。3日までは、診断書は不要とする。", True)])
def test_words_of_the_question_and_invented_exemptions(question, answer, source, ok):
    """Repeating the question is neither support nor invention. 「しなくてよい」 has to be written in the source."""
    assert verify.check_answer(answer, [source], question)["ok"] == ok


@pytest.mark.parametrize("answer,bad", [
    ("無料のソフトでも申請が必要です [1]。", 0), ("会社の車は借れません [1]。", 1), ("無料のソフトでも申請が必要です [1]。駐車場は受付で予約します [1]。", 1),
    ("1. 無料のソフトは申請します [1]\n2. 上長の印鑑と身分証を持参します [1]", 1), ("Free software needs a request [1].", 0), ("免费软件也需要申请[1]。", 0)])
def test_sentences_need_support(answer, bad):
    from ai_core import verify
    result = verify.check_answer(answer, [SOFT])
    assert len(result["unsupported"]) == bad and result["ok"] == (not bad)


@pytest.mark.parametrize("text,found", [
    ("見つかりませんでした [1]", False), ("見つかりませんでした[1]。", False), ("Not found [1].", False), ("没有找到[1]。", False), ("無料のソフトでも申請が必要です [1]。", True)])
def test_the_agreed_words_for_not_found_count_even_with_a_number(text, found):
    from ai_core import answer

    class Gateway:
        def run(self, messages, feature, **kwargs):
            assert "[1]" in messages[-1]["content"] and "[2]" not in messages[-1]["content"]      # only numbers that exist are offered
            yield {"type": "delta", "text": text}
    hits = [{"doc_id": 1, "doc": "新しいソフトを入れたい", "heading": "注意", "text": SOFT, "level": "internal"}]
    assert (list(answer.stream(Gateway(), hits, "無料のソフトは？", "ask"))[-1]["type"] == "checked") is found


def test_an_answer_that_is_all_invented_is_not_shown():
    from ai_core import answer

    class Gateway:
        def run(self, messages, feature, **kwargs):
            assert kwargs["temperature"] == 0       # the same question must get the same answer
            yield {"type": "delta", "text": "会社の車は借れません [1]。"}
    hits = [{"doc_id": 1, "doc": "新しいソフトを入れたい", "heading": "注意", "text": SOFT, "level": "internal"}]
    events = list(answer.stream(Gateway(), hits, "会社の車を借りたい", "ask"))
    assert events[-1]["type"] == "not_found" and events[-1]["dropped"]
