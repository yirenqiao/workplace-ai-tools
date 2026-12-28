"""Runs a macro in LibreOffice. This file is started with the Python that belongs to LibreOffice (it has the module uno)."""
import json
import os
import subprocess
import sys
import time


def main(job_file):
    with open(job_file, encoding="utf-8") as f:
        job = json.load(f)
    import uno
    from com.sun.star.beans import PropertyValue

    def prop(name, value):
        p = PropertyValue()
        p.Name, p.Value = name, value
        return p
    # the regional settings of the PC: Format, CDate and typed dates follow them
    os.makedirs(os.path.join(job["profile"], "user"), exist_ok=True)
    with open(os.path.join(job["profile"], "user", "registrymodifications.xcu"), "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
                '<item oor:path="/org.openoffice.Setup/L10N"><prop oor:name="ooSetupSystemLocale" oor:op="fuse"><value>' + job["locale"] + '</value></prop></item></oor:items>\n')
    pipe = "mr" + str(os.getpid())
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}
    office = subprocess.Popen([job["soffice"], "--headless", "--norestore", "--nologo", "--nodefault", "--nolockcheck", "-env:UserInstallation=" + uno.systemPathToFileUrl(job["profile"]), "--accept=pipe,name=" + pipe + ";urp;"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    out = {"status": "failed", "error": "LibreOffice did not start"}
    desktop = None
    try:
        local = uno.getComponentContext()
        resolver = local.ServiceManager.createInstanceWithContext("com.sun.star.bridge.UnoUrlResolver", local)
        for _ in range(120):
            try:
                ctx = resolver.resolve("uno:pipe,name=" + pipe + ";urp;StarOffice.ComponentContext")
                break
            except Exception:
                if office.poll() is not None:
                    raise
                time.sleep(0.25)
        desktop = ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)
        doc = desktop.loadComponentFromURL(uno.systemPathToFileUrl(job["input"]), "_blank", 0, (prop("MacroExecutionMode", 4),))
        libs = doc.BasicLibraries
        libs.VBACompatibilityMode = True
        lib = libs.getByName("Standard")
        for name, text in job["modules"].items():
            if lib.hasByName(name):
                lib.removeByName(name)
            lib.insertByName(name, text)
        script = doc.getScriptProvider().getScript("vnd.sun.star.script:Standard.MR_Main.MR_Run?language=Basic&location=document")
        answer = script.invoke(("".join(a + "\n" for a in job["answers"]),), (), ())[0]
        parts = str(answer).split(chr(2))
        out = {"status": "ok" if parts[0] == "ok" else "stopped", "messages": [m for m in parts[1].split(chr(1)) if m] if len(parts) > 1 else [], "error": ": ".join(parts[2:])}
        doc.storeToURL(uno.systemPathToFileUrl(job["output"]), (prop("FilterName", "Calc MS Excel 2007 XML"),))
        doc.close(True)
    except Exception as exc:  # noqa: BLE001 - reported to the program that started this
        out = {"status": "failed", "error": str(exc)[:600]}
    finally:
        try:
            if desktop is not None:
                desktop.terminate()
            office.wait(15)
        except Exception:
            office.kill()
    with open(job["result"], "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)


main(sys.argv[1])
