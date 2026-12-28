Option Explicit

Sub タイムカード集計()
    Dim c As Range
    Dim s As String
    Dim t As Variant
    Dim st As Long, en As Long, jitsu As Long, shinya As Long, zan As Long
    Dim gokei(2) As Long

    For Each c In Range("C4", Range("C4").End(xlDown))
        s = StrConv(Replace(c.Value, "～", "-"), vbNarrow)
        If InStr(s, "-") = 0 Then
            '休み
            c.Offset(0, 1).Resize(1, 3).ClearContents
        Else
            t = Split(s, "-")
            st = fun(t(0))
            en = fun(t(1))
            If en <= st Then en = en + 1440
            jitsu = en - st
            If jitsu >= 480 Then
                jitsu = jitsu - 60
            ElseIf jitsu >= 360 Then
                jitsu = jitsu - 45
            End If
            shinya = kasanari(st, en, 22 * 60, 29 * 60)
            zan = IIf(jitsu > 480, jitsu - 480, 0)
            c.Offset(0, 1).Value = jitsu / 1440
            c.Offset(0, 2).Value = IIf(shinya > 0, shinya / 1440, "")
            c.Offset(0, 3).Value = IIf(zan > 0, zan / 1440, "")
            gokei(0) = gokei(0) + jitsu
            gokei(1) = gokei(1) + shinya
            gokei(2) = gokei(2) + zan
        End If
    Next c
    With Columns(1).Find(What:="合計", LookAt:=xlWhole)
        .Offset(0, 3).Value = gokei(0) / 1440
        .Offset(0, 4).Value = gokei(1) / 1440
        .Offset(0, 5).Value = gokei(2) / 1440
    End With
End Sub

'"9:05" → 545（分）
Function fun(ByVal hhmm As String) As Long
    Dim p As Integer
    hhmm = Trim(hhmm)
    p = InStr(hhmm, ":")
    fun = Val(Left(hhmm, p - 1)) * 60 + Val(Mid(hhmm, p + 1))
End Function

'2つの時間帯の重なり（分）
Function kasanari(a1 As Long, a2 As Long, b1 As Long, b2 As Long) As Long
    Dim x As Long
    x = WorksheetFunction.Min(a2, b2) - WorksheetFunction.Max(a1, b1)
    If x < 0 Then x = 0
    kasanari = x
End Function
