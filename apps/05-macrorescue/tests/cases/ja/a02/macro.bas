Option Explicit

Const ZEI As Double = 0.1    '2019/10 0.08→0.1

Sub 消費税計算()
    Dim r As Long
    r = 2
    Do While Cells(r, 1).Value <> ""
        If IsNumeric(Cells(r, 5).Value) Then
            If Cells(r, 6).Value = "軽" Then
                Cells(r, 7).Value = Int(Cells(r, 5).Value * 0.08)
            Else
                Cells(r, 7).Value = Int(Cells(r, 5).Value * ZEI)
            End If
            Cells(r, 8).Value = Cells(r, 5).Value + Cells(r, 7).Value
        Else
            Cells(r, 8).Value = "要確認"
        End If
        r = r + 1
    Loop
End Sub
