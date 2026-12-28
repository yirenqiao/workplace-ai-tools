Sub Macro1()
'
' Macro1 Macro
' マクロ記録日 : 2008/6/12  ユーザー名 : 業務課
'
    Range("A1:G1").Select
    Selection.Font.Bold = True
    With Selection.Interior
        .ColorIndex = 36
        .Pattern = xlSolid
    End With
    Selection.HorizontalAlignment = xlCenter
    Columns("D:E").Select
    Selection.NumberFormatLocal = "#,##0_ "
    Columns("B:B").Select
    Selection.NumberFormatLocal = "yyyy/mm/dd"
    Range("A1").Select
    Range(Selection, Selection.End(xlDown)).Select
    Range(Selection, Selection.End(xlToRight)).Select
    Selection.Font.Name = "ＭＳ ゴシック"
    Selection.Font.Size = 10
    Selection.Borders.LineStyle = xlContinuous
    Range("A1").Select
End Sub
