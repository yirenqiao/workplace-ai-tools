Sub Macro2()
'
' Macro2 Macro
' Macro recorded 14/03/2005 by J Haworth
' puts VAT and gross on the purchase list
'
    Range("F1").Select
    ActiveCell.FormulaR1C1 = "VAT"
    Range("G1").Select
    ActiveCell.FormulaR1C1 = "Gross"
    Range("F2").Select
    ActiveCell.FormulaR1C1 = "=ROUND(RC[-1]*17.5%,2)"
    Range("G2").Select
    ActiveCell.FormulaR1C1 = "=RC[-2]+RC[-1]"
    Range("F2:G2").Select
    Selection.AutoFill Destination:=Range("F2:G" & Range("A65536").End(xlUp).Row)
    Range("F1:G1").Select
    Selection.Font.Bold = True
    Columns("F:G").Select
    Selection.NumberFormat = "#,##0.00"
    Selection.ColumnWidth = 11
    Range("A1").Select
End Sub
