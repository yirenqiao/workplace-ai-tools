Sub CIS()
'monthly return - tax comes off LABOUR ONLY never materials!!
Dim x, y, lastr As Integer
Dim subbie, stat As String
Dim mstart, mend As Date

ans = InputBox("Tax month ending? (always the 5th)", "CIS return", Format(DateSerial(Year(Date), Month(Date), 5), "dd/mm/yyyy"))
If ans = "" Then Exit Sub
mend = CDate(ans)
mstart = DateAdd("m", -1, mend) + 1

Sheets("Invoices").Select
x = 2
While Range("B" & x) <> ""
    subbie = Trim(Range("B" & x))
    Range("B" & x) = subbie
    stat = ""
    On Error Resume Next
    stat = Application.WorksheetFunction.VLookup(subbie, Sheets("Subbies").Range("A:C"), 3, False)
    On Error GoTo 0
    Select Case UCase(stat)
        Case "GROSS": pct = 0
        Case "NET": pct = 20
        Case Else: pct = 30: Range("G" & x).Interior.Color = RGB(255, 192, 0)
    End Select
    Range("G" & x).FormulaR1C1 = "=ROUND(RC[-2]*" & pct & "%,2)"
    Range("H" & x).FormulaR1C1 = "=RC[-3]+RC[-2]-RC[-1]"
    x = x + 1
Wend
lastr = x - 1

'now the return, one line each
Sheets("Return").Select
Range("A5:E200").Clear
Range("A2") = "Payments made " & Format(mstart, "d mmmm") & " to " & Format(mend, "d mmmm yyyy")
Sheets("Invoices").Range("B2:B" & lastr).Copy Range("A5")
Range("A5:A" & lastr + 3).RemoveDuplicates Columns:=1, Header:=xlNo
Range("A5:A" & lastr + 3).Sort Key1:=Range("A5"), Order1:=xlAscending, Header:=xlNo
y = 5
Do While Range("A" & y) <> ""
    utr = Application.VLookup(Range("A" & y).Value, Sheets("Subbies").Range("A:C"), 2, False)
    If IsError(utr) Then utr = "NOT VERIFIED"
    Range("B" & y).NumberFormat = "0000000000"
    Range("B" & y) = utr
    crit = ",Invoices!B:B,A" & y & ",Invoices!A:A,"">=" & CLng(mstart) & """,Invoices!A:A,""<=" & CLng(mend) & """)"
    Range("C" & y).Formula = "=SUMIFS(Invoices!E:E" & crit
    Range("D" & y).Formula = "=SUMIFS(Invoices!F:F" & crit
    Range("E" & y).Formula = "=SUMIFS(Invoices!G:G" & crit
    If Range("C" & y) + Range("D" & y) = 0 Then
        Rows(y).Delete          'nothing this month
    Else
        y = y + 1
    End If
Loop
Range("A" & y + 1) = "Total"
Range("C" & y + 1 & ":E" & y + 1).FormulaR1C1 = "=SUM(R5C:R[-1]C)"
Range("C5:E" & y + 1).NumberFormat = "#,##0.00"
Range("A" & y + 1 & ":E" & y + 1).Font.Bold = True
MsgBox "Pay HMRC " & Format(Range("E" & y + 1), "£#,##0.00") & " by the 19th"
End Sub
