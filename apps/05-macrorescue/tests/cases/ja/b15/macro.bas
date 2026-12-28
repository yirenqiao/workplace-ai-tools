Sub ABC分析()
'
' ABC分析 Macro
' マクロ記録日 : 2011/3/8  ユーザー名 : 営業管理
'
' 記録したものに後から手を入れた
'
    Dim saigo As Long, i As Long
    Dim goukei As Double, ruikei As Double
    Dim cnt(1 To 3) As Integer

    Sheets("売上明細").Select
    Columns("C:D").Select
    Selection.Copy
    Sheets.Add After:=Sheets(Sheets.Count)
    Range("A1").Select
    ActiveSheet.Paste
    ActiveSheet.Name = "ABC分析"
    Application.CutCopyMode = False

    '商品コードの重複を消す
    saigo = Range("B" & Rows.Count).End(xlUp).Row
    ActiveSheet.Range("$A$1:$B$" & saigo).RemoveDuplicates Columns:=1, Header:=xlYes
    saigo = Range("B" & Rows.Count).End(xlUp).Row
    For i = saigo To 2 Step -1
        If Cells(i, 1).Value = "" Then Rows(i).Delete Shift:=xlUp
    Next i
    saigo = Range("A" & Rows.Count).End(xlUp).Row

    Range("C1:F1").Value = Array("売上金額", "構成比", "累計", "ランク")
    Range("C2:C" & saigo).NumberFormat = "#,##0"
    Range("C2").Select
    ActiveCell.Formula = "=SUMIF(売上明細!$C:$C,A2,売上明細!$F:$F)"
    Selection.Copy
    Range("C2:C" & saigo).Select
    ActiveSheet.Paste
    Selection.Copy
    Selection.PasteSpecial Paste:=xlPasteValues
    Application.CutCopyMode = False

    '売上がゼロ以下の商品は対象外
    For i = saigo To 2 Step -1
        If Cells(i, 3).Value <= 0 Then Rows(i).Delete Shift:=xlUp
    Next i
    saigo = Range("A" & Rows.Count).End(xlUp).Row

    Range("A1:F" & saigo).Sort Key1:=Range("C1"), Order1:=xlDescending, Header:=xlYes
    goukei = WorksheetFunction.Sum(Range("C2:C" & saigo))
    ruikei = 0
    For i = 2 To saigo
        ruikei = ruikei + Cells(i, 3).Value
        Cells(i, 4).Value = Cells(i, 3).Value / goukei
        Cells(i, 5).Value = ruikei / goukei
        Select Case ruikei / goukei
            Case Is <= 0.7
                Cells(i, 6).Value = "A"
                cnt(1) = cnt(1) + 1
                Range(Cells(i, 1), Cells(i, 6)).Interior.ColorIndex = 35
            Case Is <= 0.9
                Cells(i, 6).Value = "B"
                cnt(2) = cnt(2) + 1
            Case Else
                Cells(i, 6).Value = "C"
                cnt(3) = cnt(3) + 1
        End Select
    Next i
    Range("D2:E" & saigo).NumberFormat = "0.0%"

    '見出し
    Range("A1:F1").Select
    With Selection.Interior
        .Pattern = xlSolid
        .PatternColorIndex = xlAutomatic
        .ThemeColor = xlThemeColorDark1
        .TintAndShade = -0.149998474074526
        .PatternTintAndShade = 0
    End With
    Selection.Font.Bold = True
    Range("A1:F1,F2:F" & saigo).HorizontalAlignment = xlCenter
    Range("A1:F" & saigo).Borders.LineStyle = xlContinuous
    Range("A2").Select
    ActiveWindow.FreezePanes = True

    MsgBox "ABC分析が終わりました。" & vbCrLf & "A：" & cnt(1) & "品目" & vbCrLf & _
        "B：" & cnt(2) & "品目" & vbCrLf & "C：" & cnt(3) & "品目"
End Sub
