Option Explicit

Sub DepreciationYears()
    ' four years of depreciation beside the asset list, year end 31 March
    ' SL = cost over the years in col G, RB = reducing balance, percentage in col G
    ' columns I to M are overwritten!
    Dim ws As Worksheet
    Dim r As Long, lr As Long
    Dim rngYrs As Range

    Set ws = Sheets("Assets")
    lr = ws.Range("A" & ws.Rows.Count).End(xlUp).Row
    ws.Range("I4:M" & lr + 5).ClearContents

    ws.Range("I4").Value = DateSerial(2023, 3, 31)
    ws.Range("I4").NumberFormat = "mmm yyyy"
    ws.Range("I4").AutoFill Destination:=ws.Range("I4:L4"), Type:=xlFillYears
    ws.Range("M4").Value = "NBV"

    For r = 5 To lr
        Set rngYrs = ws.Range(ws.Cells(r, 9), ws.Cells(r, 12))
        Select Case UCase(Trim(ws.Cells(r, 6).Value))
            Case "SL"
                rngYrs.FormulaR1C1 = "=IF(RC4>R4C,0,ROUND(MIN(RC5/RC7,RC5-SUM(RC8:RC[-1])),2))"
            Case "RB"
                rngYrs.FormulaR1C1 = "=IF(RC4>R4C,0,ROUND((RC5-SUM(RC8:RC[-1]))*RC7,2))"
            Case Else
                If ws.Cells(r, 1).Value <> "" Then rngYrs.Value = 0      'land
        End Select
    Next r
    ws.Range("M5").FormulaR1C1 = "=RC5-SUM(RC8:RC12)"
    ws.Range("M5").AutoFill Destination:=ws.Range("M5:M" & lr)

    'totals
    ws.Cells(lr + 2, 2).Value = "Total"
    ws.Cells(lr + 2, 5).FormulaR1C1 = "=SUM(R5C:R" & lr & "C)"
    ws.Range(ws.Cells(lr + 2, 8), ws.Cells(lr + 2, 13)).FormulaR1C1 = "=SUM(R5C:R" & lr & "C)"
    ws.Range("H5:M" & lr + 2).NumberFormat = "#,##0.00"
    With ws.Range("A" & lr + 2 & ":M" & lr + 2)
        .Font.Bold = True
        .Cells(1, 5).NumberFormat = "#,##0.00"
        .Borders(xlEdgeTop).LineStyle = xlContinuous
        .Borders(xlEdgeBottom).LineStyle = xlDouble
    End With

    'by category for the accountant
    With Sheets("By category").Range("B4:B7")
        .FormulaR1C1 = "=SUMIF(Assets!R5C3:R" & lr & "C3,RC1,Assets!R5C13:R" & lr & "C13)"
        .NumberFormat = "#,##0.00"
    End With
End Sub
