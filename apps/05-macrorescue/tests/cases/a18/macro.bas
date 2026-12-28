Sub 担当別集計()
' 担当別集計 Macro
' 自動記録したものを直して使っている
    Dim i As Long, owari As Long, saigo As Long

    Application.DisplayAlerts = False
    On Error Resume Next
    Sheets("担当別").Delete
    On Error GoTo 0
    Application.DisplayAlerts = True

    Sheets("売上日報").Select
    Sheets("売上日報").Copy After:=Sheets("売上日報")
    ActiveSheet.Name = "担当別"

    '並べ替え（担当CD→日付）
    Range("A1").CurrentRegion.Select
    Selection.Sort Key1:=Range("B2"), Order1:=xlAscending, Key2:=Range("A2"), Order2:=xlAscending, _
        Header:=xlYes, OrderCustom:=1, MatchCase:=False, Orientation:=xlTopToBottom

    '小計行を下から入れる
    owari = Range("A65536").End(xlUp).Row
    i = owari
    Do While i >= 2
        If Cells(i, 2).Value <> Cells(i - 1, 2).Value Then
            Rows(owari + 1).Select
            Selection.Insert Shift:=xlDown
            Cells(owari + 1, 4).Value = Cells(i, 3).Value & " 計"
            Cells(owari + 1, 5).Formula = "=SUBTOTAL(9,E" & i & ":E" & owari & ")"
            Cells(owari + 1, 6).Formula = "=SUBTOTAL(9,F" & i & ":F" & owari & ")"
            shoukei_iro owari + 1, 34
            owari = i - 1
        End If
        i = i - 1
    Loop

    '総合計
    saigo = Cells(Rows.Count, 4).End(xlUp).Row + 1
    Cells(saigo, 4).Value = "総合計"
    Cells(saigo, 5).NumberFormat = "#,##0"
    Cells(saigo, 6).NumberFormat = "#,##0"
    Cells(saigo, 5).Formula = "=SUBTOTAL(9,E2:E" & saigo - 1 & ")"
    Cells(saigo, 6).Formula = "=SUBTOTAL(9,F2:F" & saigo - 1 & ")"
    shoukei_iro saigo, 36
    Range(Cells(saigo, 1), Cells(saigo, 7)).Borders(xlEdgeTop).LineStyle = xlDouble

    '粗利率
    Range("G2:G" & saigo).NumberFormat = "0.0%"
    Range("G2").Select
    ActiveCell.FormulaR1C1 = "=IF(RC[-2]=0,0,RC[-1]/RC[-2])"
    Selection.Copy
    Range("G2:G" & saigo).Select
    Selection.PasteSpecial Paste:=xlPasteFormulas
    Application.CutCopyMode = False

    Range("A1").Select
    MsgBox "担当別集計ができました。" & vbCrLf & "合計 " & Format(Cells(saigo, 5).Value, "#,##0") & " 円"
End Sub

Sub shoukei_iro(gyo As Long, iro As Integer)
    With Range(Cells(gyo, 1), Cells(gyo, 7))
        .Font.Bold = True
        .Interior.ColorIndex = iro
    End With
End Sub
