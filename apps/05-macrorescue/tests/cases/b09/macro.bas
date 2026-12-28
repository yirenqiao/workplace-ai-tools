Sub Macro3()
'
' Macro3 Macro
' 掛率表から掛率を引いて単価と金額を入れる
'
    Dim n As Long
    Dim i As Long
    n = Range("A5").End(xlDown).Row

    Range("F6").Select
    ActiveCell.FormulaR1C1 = _
        "=IF(ISNA(VLOOKUP(RC[-4],掛率表!C1:C3,3,FALSE)),1,VLOOKUP(RC[-4],掛率表!C1:C3,3,FALSE))"
    Range("G6").Select
    ActiveCell.FormulaR1C1 = "=ROUNDUP(RC[-3]*RC[-1],-1)"
    Range("H6").Select
    ActiveCell.FormulaR1C1 = "=RC[-3]*RC[-1]"
    Range("F6:H6").Select
    Selection.AutoFill Destination:=Range("F6:H" & n), Type:=xlFillDefault
    '掛率は値にする（掛率表が変わっても見積は変えない）
    Range("F6:F" & n).Select
    Selection.Copy
    Selection.PasteSpecial Paste:=xlPasteValues, Operation:=xlNone, SkipBlanks:=False, Transpose:=False
    Application.CutCopyMode = False
    Selection.Interior.ColorIndex = xlNone
    '掛率表にない区分に色
    For i = 6 To n
        If WorksheetFunction.CountIf(Sheets("掛率表").Range("A:A"), Cells(i, 2).Value & "") = 0 Or Cells(i, 2) = "" Then
            Cells(i, 6).Interior.ColorIndex = 40
        End If
    Next i

    n = n + 1
    i = n
    Cells(n, 7) = "小計"
    Cells(n, 8).FormulaR1C1 = "=SUM(R6C:R[-1]C)"
    If Range("B3").Value = "みみずく屋" Then
        n = n + 1
        Cells(n, 7) = "特別値引"
        Cells(n, 8).FormulaR1C1 = "=-ROUNDDOWN(R[-1]C*0.03,-2)"
    End If
    n = n + 1
    Cells(n, 7) = "合計"
    Cells(n, 8).FormulaR1C1 = "=SUM(R" & i & "C:R[-1]C)"
    Range(Cells(n, 7), Cells(n, 8)).Select
    Selection.Font.Bold = True
    With Selection.Borders(xlEdgeBottom)
        .LineStyle = xlDouble
        .ColorIndex = xlAutomatic
    End With
    Range("A1").Select
End Sub
