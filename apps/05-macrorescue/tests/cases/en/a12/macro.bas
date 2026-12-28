Option Explicit

' Budget v actual, subtotal under each cost centre
' Run ONCE on a fresh export (it puts rows in)
' Month 1 = April

Sub BudgetReport()
    Dim ws As Worksheet
    Dim mth As Variant
    Dim period As Integer
    Dim lastRow As Long, r As Long, topRow As Long

    mth = InputBox("Calendar month to report (1-12)?", "Budget report", Month(Date) - 1)
    If Not IsNumeric(mth) Then Exit Sub
    period = CInt(mth) - 3
    If period < 1 Then period = period + 12

    Set ws = Worksheets("Export")
    lastRow = ws.Cells(ws.Rows.Count, 1).End(xlUp).Row

    ws.Range("A1").Value = "Budget v actual - April to " & MonthName(CInt(mth))
    ws.Range("F3:H3").Value = Array("Budget to date", "Variance", "Var %")
    ws.Range("F4:F" & lastRow).FormulaR1C1 = "=ROUND(RC[-2]*" & period & "/12,0)"
    ws.Range("G4:G" & lastRow).FormulaR1C1 = "=RC[-1]-RC[-2]"

    ' from the bottom up so the row numbers stay right
    topRow = lastRow
    For r = lastRow To 4 Step -1
        If ws.Cells(r, 1).Value <> ws.Cells(r - 1, 1).Value Or r = 4 Then
            ws.Rows(topRow + 1).Insert
            With ws.Rows(topRow + 1)
                .Cells(1).Value = ws.Cells(r, 1).Value & " total"
                .Range("D1:G1").FormulaR1C1 = "=SUBTOTAL(9,R[" & r - topRow - 1 & "]C:R[-1]C)"
                .Range("A1:H1").Font.Bold = True
                .Range("A1:H1").Interior.Color = RGB(221, 235, 247)
            End With
            topRow = r - 1
        End If
    Next r

    lastRow = ws.Cells(ws.Rows.Count, 1).End(xlUp).Row + 1
    ws.Cells(lastRow, 1).Value = "Grand total"
    ws.Range("D" & lastRow & ":G" & lastRow).Formula = "=SUBTOTAL(9,D4:D" & lastRow - 1 & ")"
    ws.Range("A" & lastRow & ":H" & lastRow).Font.Bold = True
    ws.Range("A" & lastRow & ":H" & lastRow).Borders(xlEdgeTop).LineStyle = xlContinuous
    ws.Range("A" & lastRow & ":H" & lastRow).Borders(xlEdgeBottom).LineStyle = xlDouble

    ws.Range("H4:H" & lastRow).FormulaR1C1 = "=IF(RC6=0,"""",RC7/RC6)"
    ws.Range("D4:G" & lastRow).NumberFormat = "#,##0;[Red]-#,##0"
    ws.Range("H4:H" & lastRow).NumberFormat = "0.0%"
    For r = 4 To lastRow
        If ws.Cells(r, 7).Value < -500 Then ws.Cells(r, 7).Interior.ColorIndex = 38
    Next r
End Sub
