"""Runs the original macro in the Excel of this PC, on a copy of the workbook. Started by run_old.py."""
import json
import sys


def main(job_file: str) -> None:
    with open(job_file, encoding="utf-8") as f:
        job = json.load(f)
    import win32com.client
    out = {"status": "failed", "error": ""}
    excel = win32com.client.DispatchEx("Excel.Application")        # an Excel of its own; open workbooks of the person stay alone
    try:
        excel.Visible = True
        excel.AutomationSecurity = 1        # this copy may run its macros
        excel.EnableEvents = False
        book = excel.Workbooks.Open(job["input"], 0)
        excel.EnableEvents = True
        name = book.Name.replace("'", "''")
        excel.Run(f"'{name}'!{job['macro']}")
        excel.DisplayAlerts = False
        book.SaveAs(job["output"], 51)
        book.Close(False)
        out = {"status": "ok", "error": "", "messages": []}
    except Exception as exc:  # noqa: BLE001 - told to the person
        out = {"status": "stopped", "error": str(exc)[:500]}
    finally:
        try:
            excel.DisplayAlerts = False
            excel.Quit()
        except Exception:  # noqa: BLE001
            pass
    with open(job["result"], "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)


if __name__ == "__main__":
    main(sys.argv[1])
