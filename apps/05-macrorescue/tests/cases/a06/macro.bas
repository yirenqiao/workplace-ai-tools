Sub 支払日()
    Dim i As Long, d As Date
    With Worksheets("請求一覧")
        For i = 5 To .Cells(.Rows.Count, "B").End(xlUp).Row
            If IsDate(.Cells(i, "C").Value) Then
                d = .Cells(i, "C").Value
                '20日締め翌月末払い、21日以降は翌々月末
                If Day(d) <= 20 Then .Cells(i, "E").Value = DateSerial(Year(d), Month(d) + 2, 0) Else .Cells(i, "E").Value = DateSerial(Year(d), Month(d) + 3, 0)
                '土日は前の金曜
                If Weekday(.Cells(i, "E").Value) = vbSaturday Then .Cells(i, "E").Value = .Cells(i, "E").Value - 1
                If Weekday(.Cells(i, "E").Value) = vbSunday Then .Cells(i, "E").Value = .Cells(i, "E").Value - 2
            End If
        Next i
    End With
End Sub
