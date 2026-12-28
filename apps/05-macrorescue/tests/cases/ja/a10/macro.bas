Const TEIJI As Integer = 480    '所定労働 8時間（分）

Sub kintai_keisan()
    Dim r As Integer
    Dim f As Long, goukei As Long, zan As Long
    r = 6
    Do Until Cells(r, 1).Value = "合計"
        Cells(r, 2).Value = Format(Cells(r, 1).Value, "aaa")
        f = jitsudo(Cells(r, 3).Value, Cells(r, 4).Value, Cells(r, 5).Value)
        If f > 0 Then
            Cells(r, 6).Value = f / 60
            goukei = goukei + f
            If f > TEIJI Then
                Cells(r, 7).Value = (f - TEIJI) / 60
                zan = zan + (f - TEIJI)
            Else
                Cells(r, 7).Value = 0
            End If
        Else
            Range(Cells(r, 6), Cells(r, 7)).ClearContents
        End If
        '日曜は赤字
        If Weekday(Cells(r, 1).Value) = 1 Then Cells(r, 2).Font.ColorIndex = 3
        r = r + 1
    Loop
    Cells(r, 6).Value = goukei / 60
    Cells(r, 7).Value = zan / 60
    If zan / 60 > 45 Then Cells(r, 8).Value = "36協定超過"
End Sub

'実働時間（分）を返す
Function jitsudo(s, e, kyukei) As Long
    Dim m As Long
    jitsudo = 0
    If s = "" Or e = "" Then Exit Function
    m = DateDiff("n", CDate(s), CDate(e))
    If m < 0 Then m = m + 1440      '日またぎ
    m = (m \ 15) * 15               '15分単位切り捨て
    If kyukei = "" Then
        If m > 360 Then m = m - 60  '6時間超は1時間引く
    Else
        m = m - kyukei
    End If
    jitsudo = m
End Function
