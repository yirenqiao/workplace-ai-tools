Option Explicit

'  Budget monitoring - needs sheets Budget, Ledger (paste the Sage export over it), Template
'  JT 03/05   first version
'  JT 11/08   codes that are not in the budget are listed at the bottom
'  PS 04/16   red if more than 10% over

Const TOLERANCE = 0.1
Dim mintPeriod As Integer        '1 = April
Dim mdicMonth As Object
Dim mdicYTD As Object
Dim mlngRow As Long
Dim mstrTotals As String

Sub BudgetMonitoring()
    Dim strAns As String
    Dim wsRep As Worksheet
    On Error GoTo ErrHandler
AskAgain:
    strAns = InputBox("Period number? (1 = April ... 12 = March)", "Budget monitoring", PeriodOf(DateAdd("m", -1, Date)))
    If strAns = "" Then Exit Sub
    If Not IsNumeric(strAns) Then GoTo AskAgain
    mintPeriod = CInt(strAns)
    If mintPeriod < 1 Or mintPeriod > 12 Then GoTo AskAgain

    Application.StatusBar = "Reading ledger ..."
    ReadLedger
    Application.StatusBar = False
    Set wsRep = NewReport()
    WriteLines wsRep
    MsgBox wsRep.Name & " is ready. Variance to date " & Format(wsRep.Cells(mlngRow, 8).Value, "Currency"), vbInformation, "Budget monitoring"
    WriteUnknown wsRep
    Exit Sub
ErrHandler:
    Application.StatusBar = False
    MsgBox "Stopped: " & Err.Description, vbCritical, "Budget monitoring"
End Sub

Private Function PeriodOf(ByVal dtm As Date) As Integer
    PeriodOf = (Month(dtm) + 8) Mod 12 + 1
End Function

Private Sub ReadLedger()
    Dim varData As Variant
    Dim i As Long, strCode As String, dblAmount As Double
    Set mdicMonth = CreateObject("Scripting.Dictionary")
    Set mdicYTD = CreateObject("Scripting.Dictionary")
    varData = Worksheets("Ledger").Range("A1").CurrentRegion.Value
    For i = 2 To UBound(varData, 1)
        If IsDate(varData(i, 1)) Then                 'skips the b/fwd lines
            If PeriodOf(varData(i, 1)) <= mintPeriod Then
                strCode = Trim(CStr(varData(i, 2)))
                dblAmount = CDbl(varData(i, 5)) - CDbl(varData(i, 6))
                mdicYTD(strCode) = mdicYTD(strCode) + dblAmount
                If PeriodOf(varData(i, 1)) = mintPeriod Then mdicMonth(strCode) = mdicMonth(strCode) + dblAmount
            End If
        End If
    Next i
End Sub

Private Function NewReport() As Worksheet
    Dim ws As Worksheet, strMonth As String, strName As String
    strMonth = MonthName((mintPeriod + 2) Mod 12 + 1)
    strName = "P" & Format(mintPeriod, "00") & " " & Left(strMonth, 3)
    For Each ws In Worksheets
        If ws.Name = strName Then
            Application.DisplayAlerts = False
            ws.Delete
            Application.DisplayAlerts = True
            Exit For
        End If
    Next ws
    Worksheets("Template").Copy After:=Worksheets(Worksheets.Count)
    Set NewReport = ActiveSheet
    NewReport.Name = strName
    NewReport.Range("A2").Value = strMonth & " - " & mintPeriod & " month(s) of 12"
End Function

Private Sub WriteLines(ws As Worksheet)
    Dim wsBud As Worksheet, strGroup As String, strCode As String
    Dim r As Long, lngFirst As Long, n As Long
    Set wsBud = Worksheets("Budget")
    mlngRow = 5
    mstrTotals = ""
    r = 2
    Do Until wsBud.Cells(r, 1).Value = ""
        If wsBud.Cells(r, 3).Value <> strGroup Then
            If strGroup <> "" Then GroupTotal ws, strGroup, lngFirst
            strGroup = wsBud.Cells(r, 3).Value
            ws.Cells(mlngRow, 1).Value = UCase(strGroup)
            ws.Cells(mlngRow, 1).Font.Bold = True
            lngFirst = mlngRow + 1
            mlngRow = lngFirst
        End If
        n = mlngRow
        strCode = Trim(CStr(wsBud.Cells(r, 1).Value))
        ws.Cells(n, 1).Value = wsBud.Cells(r, 1).Value
        ws.Cells(n, 2).Value = wsBud.Cells(r, 2).Value
        ws.Cells(n, 3).Value = wsBud.Cells(r, 3 + mintPeriod).Value
        ws.Cells(n, 4).Value = Round(mdicMonth(strCode), 2)
        ws.Cells(n, 5).Formula = "=C" & n & "-D" & n
        ws.Cells(n, 6).Value = WorksheetFunction.Sum(wsBud.Cells(r, 4).Resize(1, mintPeriod))
        ws.Cells(n, 7).Value = Round(mdicYTD(strCode), 2)
        ws.Cells(n, 8).Formula = "=F" & n & "-G" & n
        ws.Cells(n, 9).Formula = "=IF(F" & n & "=0,0,H" & n & "/ABS(F" & n & "))"
        If ws.Cells(n, 8).Value < -TOLERANCE * Abs(ws.Cells(n, 6).Value) Then ws.Range("A" & n & ":I" & n).Font.Color = vbRed
        mdicYTD.Remove strCode
        mlngRow = mlngRow + 1
        r = r + 1
    Loop
    GroupTotal ws, strGroup, lngFirst
    ws.Cells(mlngRow, 2).Value = "NET TOTAL"
    ws.Range("C" & mlngRow & ":H" & mlngRow).FormulaR1C1 = "=" & Mid(mstrTotals, 2)
    ws.Range("A" & mlngRow & ":I" & mlngRow).Font.Bold = True
    ws.Range("A" & mlngRow & ":I" & mlngRow).Borders(xlEdgeBottom).LineStyle = xlDouble
    ws.Range("C5:H" & mlngRow).NumberFormat = "#,##0;-#,##0;-"
    ws.Range("I5:I" & mlngRow).NumberFormat = "0.0%"
End Sub

Private Sub GroupTotal(ws As Worksheet, strGroup As String, lngFirst As Long)
    ws.Cells(mlngRow, 2).Value = "Total " & LCase(strGroup)
    ws.Range("C" & mlngRow & ":H" & mlngRow).FormulaR1C1 = "=SUM(R" & lngFirst & "C:R[-1]C)"
    ws.Range("B" & mlngRow & ":H" & mlngRow).Font.Bold = True
    ws.Range("C" & mlngRow & ":H" & mlngRow).Borders(xlEdgeTop).LineStyle = xlContinuous
    mstrTotals = mstrTotals & "+R" & mlngRow & "C"
    mlngRow = mlngRow + 2
End Sub

Private Sub WriteUnknown(ws As Worksheet)
    Dim varKey As Variant
    mlngRow = mlngRow + 2
    For Each varKey In mdicYTD.Keys
        ws.Cells(mlngRow, 1).Value = varKey
        ws.Cells(mlngRow, 2).Value = "NOT IN BUDGET"
        ws.Cells(mlngRow, 7).Value = Round(mdicYTD(varKey), 2)
        ws.Cells(mlngRow, 7).NumberFormat = "#,##0.00"
        ws.Range("A" & mlngRow & ":G" & mlngRow).Interior.Color = vbYellow
        mlngRow = mlngRow + 1
    Next varKey
End Sub
