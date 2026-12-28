Option Explicit
Const OUR_SORT = "40-47-59"
Const OUR_ACC = "31926819"
Const OUR_NAME = "HARGREAVE JOINERY"

' supplier run for the bank upload. bank wants fixed width, NO commas, amounts in pence
' if the bank throws the file out look at the sort codes first - excel loses the leading 0
Sub MakeBacsFile()
    Dim ws As Worksheet
    Dim r As Long, n As Long
    Dim f As Integer
    Dim strFile As String, strLine As String
    Dim sc As String, acc As String
    Dim pence As Currency, tot As Currency
    Dim payDate As Date

    Set ws = Worksheets("Pay run")
    payDate = ws.Range("B2").Value
    If Weekday(payDate) = vbSaturday Or Weekday(payDate) = vbSunday Then
        MsgBox "Payment date is a weekend, change B2 first", vbExclamation
        Exit Sub
    End If

    strFile = ActiveWorkbook.Path & "\BACS_" & Format(payDate, "yyyymmdd") & ".txt"
    If Dir(strFile) <> "" Then
        If MsgBox("There is a file for this date already. Overwrite?", vbYesNo + vbQuestion) = vbNo Then Exit Sub
    End If

    f = FreeFile
    Open strFile For Output As #f
    For r = 5 To ws.Cells(ws.Rows.Count, "A").End(xlUp).Row
        ws.Cells(r, 6).ClearContents
        If UCase(ws.Cells(r, 5).Value) = "Y" And ws.Cells(r, 4).Value > 0 Then
            sc = Right("000000" & Replace(Replace(ws.Cells(r, 2).Value, "-", ""), " ", ""), 6)
            acc = Right("00000000" & Trim(ws.Cells(r, 3).Value), 8)
            pence = Round(ws.Cells(r, 4).Value * 100, 0)
            strLine = sc & acc & "099" & Replace(OUR_SORT, "-", "") & OUR_ACC & "    "
            strLine = strLine & Format(pence, "00000000000")
            strLine = strLine & Left(OUR_NAME & Space(18), 18)
            strLine = strLine & Left("HJ" & Format(payDate, "ddmmyy") & Space(18), 18)
            strLine = strLine & Left(UCase(Replace(ws.Cells(r, 1).Value, "&", "AND")) & Space(18), 18)
            Print #f, strLine
            ws.Cells(r, 6).Value = "sent " & Format(Date, "dd mmm")
            tot = tot + pence
            n = n + 1
        End If
    Next r
    Close #f

    ws.Range("B1").Value = tot / 100
    MsgBox n & " payments, total £" & Format(tot / 100, "#,##0.00") & vbCrLf & strFile
End Sub
