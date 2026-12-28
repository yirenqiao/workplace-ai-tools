Sub 重複チェック()
    Dim c As Range
    Dim 範囲 As Range
    Set 範囲 = Range("B2:B" & Cells(Rows.Count, 2).End(xlUp).Row)
    範囲.Interior.ColorIndex = xlNone
    For Each c In 範囲
        If c.Value <> "" Then
            If WorksheetFunction.CountIf(範囲, c.Value) > 1 Then
                c.Interior.Color = RGB(255, 199, 206)
                c.Font.Color = vbRed
            End If
        End If
    Next c
End Sub
