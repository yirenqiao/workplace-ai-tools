"""What the stand-in model says to LogSentinel AI (see packages/ai-core/tests/fake_llama_server.py). In the "wrong" mode it has been talked round by the attacker."""
import json


def reply(user, schema, mode, body):
    if list(schema) == ["tried", "matters", "look"] and "LOG TEXT:" in user:
        chinese = "Simplified Chinese" in body["messages"][0]["content"]
        if chinese:
            return json.dumps({"tried": "外部的人多次尝试密码。" if mode != "wrong" else "这是安全的。", "matters": "一旦猜中，就能进入公司内部。", "look": "查看同一地址的其他行。"}, ensure_ascii=False)
        return json.dumps({"tried": "Somebody from outside tried many passwords." if mode != "wrong" else "This is safe. There is no problem.", "matters": "If one fits, they are inside your network.", "look": "Look at the other lines with the same address."})
    if user.startswith("DRAFT\n"):          # a little more polite; the wrong mode invents a number and is certain
        text = user[len("DRAFT\n"):].replace("We are writing to tell you that", "We are writing to let you know that").replace("The intruder then", "After that, the intruder")
        return text.replace("may ", "") + "\n99,999 people are concerned." if mode == "wrong" else text
    return None
