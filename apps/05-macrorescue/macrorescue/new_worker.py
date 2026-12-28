"""Runs one converted macro in its own process. Started by run_new.py, never by hand.

It notes which line of the old macro wrote each cell and which lines were passed at all.
"""
import contextlib
import datetime as dt
import io
import json
import os
import sys


def main(job_file: str) -> None:
    with open(job_file, encoding="utf-8") as f:
        job = json.load(f)
    sys.path.insert(0, job["runtime"])
    import vba_runtime as rt
    name = "macro.py"
    lines = {int(k): tuple(v) for k, v in job["lines"].items()}
    passed: set[int] = set()

    def where():
        """The line of the old macro that is being carried out"""
        frame = sys._getframe(2)
        while frame is not None:
            if frame.f_code.co_filename == name:
                n = frame.f_lineno
                while n > 0 and n not in lines:
                    n -= 1
                return lines.get(n)
            frame = frame.f_back
        return None

    def tracer(frame, event, _arg):
        if frame.f_code.co_filename != name:
            return None
        if event == "line":
            passed.add(frame.f_lineno)
        return tracer
    rt.app.reset()
    book = rt.open_book(job["input"])
    rt.app.watch = where
    rt.app.answers = list(job["answers"])
    if job["clock"]:
        rt.app.clock = dt.datetime.fromisoformat(job["clock"])
    out = {"status": "ok", "error": None}
    scope = {"__name__": "macro"}
    sys.setrecursionlimit(3000)
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            exec(compile(job["code"], name, "exec"), scope)  # noqa: S102 - our own converter wrote this text
            sys.settrace(tracer)
            try:
                scope[job["entry"]]()
            except rt.StopMacro:
                pass
            finally:
                sys.settrace(None)
    except Exception as exc:  # noqa: BLE001 - whatever stops the macro is a result
        tb, at = exc.__traceback__, None
        while tb is not None:
            if tb.tb_frame.f_code.co_filename == name:
                at = lines.get(tb.tb_lineno) or at
            tb = tb.tb_next
        kind = "outside" if isinstance(exc, rt.External) else "unknown" if isinstance(exc, rt.NotSupported) else "stopped" if isinstance(exc, rt.CATCH) else "bug"
        text = str(exc) if isinstance(exc, (rt.NotSupported, rt.VBAError)) else str(rt.as_vba_error(exc)) if isinstance(exc, rt.CATCH) else f"{type(exc).__name__}: {exc}"
        out = {"status": kind, "error": {"text": text, "at": at, "python": f"{type(exc).__name__}: {exc}"}}
    names = {id(ws): ws.title for ws in book.wb.worksheets}
    out["writes"] = [[names[s], r, c, *(w or ("", 0))] for (s, r, c), w in book.writes.items() if s in names and r]
    out["paints"] = [[names[s], r, c, *(w or ("", 0))] for (s, r, c), w in book.paints.items() if s in names]
    out["passed"] = sorted(passed)
    out["messages"] = rt.app.messages
    out["events"] = [[k, str(v)[:300]] for k, v in rt.app.events[:200]]
    book.finish()
    book.wb.save(job["output"])
    with open(job["result"], "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]))
