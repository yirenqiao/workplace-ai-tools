Sub 内税計算()
    Dim i As Integer
    Dim zeikomi As Long, zei As Long
    For i = 3 To Cells(Rows.Count, "C").End(xlUp).Row
        zeikomi = Val(Cells(i, "C").Value)
        Select Case Left(Cells(i, "B").Value, 1)
            Case "※"        '軽減税率
                zei = WorksheetFunction.RoundDown(zeikomi * 8 / 108, 0)
            Case Else
                zei = WorksheetFunction.RoundDown(zeikomi * 10 / 110, 0)
        End Select
        Cells(i, "D").Value = zeikomi - zei
        Cells(i, "E").Value = zei
    Next i
    'ループの後の i は最終行の次
    Cells(i, "B").Value = "合計"
    Cells(i, "C").Formula = "=SUM(C3:C" & i - 1 & ")"
    Range("C" & i).Font.Bold = True
    Range("C" & i).AutoFill Range("C" & i & ":E" & i)
End Sub
