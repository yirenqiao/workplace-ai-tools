Sub Macro3()
' Macro3 Macro
' takings for monday meeting   Ctrl+Shift+T
    Rows("1:2").Select
    Selection.Insert Shift:=xlDown
    Range("A1").Select
    ActiveCell.FormulaR1C1 = "Takings by house"
    Range("F3").Select
    ActiveCell.FormulaR1C1 = "Total"
    Range("F4").Select
    ActiveCell.FormulaR1C1 = "=SUM(RC[-3]:RC[-1])"
    Selection.AutoFill Destination:=Range("F4:F20")
    Range("C21").Select
    ActiveCell.FormulaR1C1 = "=SUM(R[-17]C:R[-1]C)"
    Selection.AutoFill Destination:=Range("C21:F21"), Type:=xlFillDefault
    Range("C4:F21").Select
    Selection.NumberFormat = "#,##0.00"
    Range("A1,A3:F3,A21:F21").Select
    Selection.Font.Bold = True
    Range("A3:F3").Select
    With Selection.Interior
        .Pattern = xlSolid
        .ThemeColor = xlThemeColorAccent3
        .TintAndShade = 0.599993896298105
    End With
End Sub
