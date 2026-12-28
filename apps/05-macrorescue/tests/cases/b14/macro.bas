Option Explicit

Sub 氏名分割()
    Dim r As Long, p As Long, s As String
    For r = 4 To Cells(Rows.Count, 2).End(xlUp).Row
        s = Trim(Replace(Cells(r, 2).Value, "　", " "))
        p = InStr(s, " ")
        If p > 0 Then
            Cells(r, 3).Value = Left(s, p - 1)
            Cells(r, 4).Value = Trim(Mid(s, p + 1))
        Else
            Cells(r, 3).Value = s
            Cells(r, 4).ClearContents
        End If
        Cells(r, 5).Value = StrConv(Cells(r, 5).Value, vbProperCase)
        '年齢（誕生日前なら True=-1 を足す）
        If Cells(r, 6).Value <> "" Then
            Cells(r, 7).Value = DateDiff("yyyy", Cells(r, 6).Value, Date) + (Format(Date, "mmdd") < Format(Cells(r, 6).Value, "mmdd"))
        End If
    Next r
End Sub
