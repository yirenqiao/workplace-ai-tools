Sub keihi()
'経費の科目を自動で入れて部門別に集計
    Dim i As Long, j As Long, saigo As Long
    Dim kin As Double, goukei As Double, uchi As Double
    saigo = Range("B" & Rows.Count).End(xlUp).Row
    For i = 2 To saigo
        kin = 0
        If IsNumeric(Cells(i, 4)) Then kin = Cells(i, 4)
        goukei = goukei + kin
        '手で入れた科目はそのまま
        If Cells(i, 5) = "" Then
            Cells(i, 5) = kamoku(Cells(i, 3).Value, kin)
            If Cells(i, 5) = "要確認" Then Cells(i, 5).Font.Color = RGB(255, 0, 0)
        End If
    Next
    '部門別
    For i = 2 To 9
        For j = 8 To 10
            Cells(i, j) = WorksheetFunction.SumIfs(Range("D2:D" & saigo), Range("E2:E" & saigo), Cells(i, 7), Range("B2:B" & saigo), Cells(1, j))
            uchi = uchi + Cells(i, j)
        Next
    Next
    Range("H10:J10").Formula = "=SUM(H2:H9)"
    Range("G11") = "集計外"
    Range("H11").NumberFormat = "#,##0"
    Range("H11") = goukei - uchi
End Sub

Function kamoku(naiyo As String, kingaku As Double) As String
    Select Case True
        Case naiyo Like "*電車*", naiyo Like "*タクシー*", naiyo Like "*ﾀｸｼｰ*", InStr(naiyo, "駐車") > 0, InStr(naiyo, "高速") > 0
            kamoku = "旅費交通費"
        Case InStr(naiyo, "切手") > 0, InStr(naiyo, "電話") > 0 And InStr(naiyo, "広告") = 0
            kamoku = "通信費"
        Case InStr(naiyo, "会食") > 0
            If kingaku >= 30000 Then kamoku = "交際費" Else kamoku = "会議費"
        Case InStr(naiyo, "茶") > 0
            kamoku = "会議費"
        Case InStr(naiyo, "電気") > 0
            kamoku = "水道光熱費"
        Case kingaku >= 100000
            kamoku = "要確認"
        Case naiyo Like "*軍手*", naiyo Like "*靴*", naiyo Like "*[文名][具刺]*", naiyo Like "*刃"
            kamoku = "消耗品費"
        Case Else
            kamoku = "雑費"
    End Select
End Function
