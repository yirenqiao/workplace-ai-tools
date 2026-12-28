Sub 請求書作成()
    Dim meisai As Worksheet, seikyu As Worksheet
    Dim gyo As Long, saki As Long
    
    Set meisai = Sheets("売上明細")
    Set seikyu = Sheets("請求書")
    
    '前回分を消す
    seikyu.Range("A12:F31").ClearContents
    saki = 12
    For gyo = 2 To meisai.Range("A" & Rows.Count).End(xlUp).Row
        If meisai.Cells(gyo, 2).Value = seikyu.Range("B3").Value Then
            If saki > 31 Then
                '20行を超えたら手で2枚目を作る
                Exit For
            End If
            With seikyu
                .Cells(saki, 1).Value = meisai.Cells(gyo, 1).Value
                .Cells(saki, 2).Value = meisai.Cells(gyo, 4).Value & " " & meisai.Cells(gyo, 5).Value
                .Cells(saki, 3).Value = meisai.Cells(gyo, 3).Value
                .Cells(saki, 4).Value = meisai.Cells(gyo, 6).Value
                .Cells(saki, 5).Value = meisai.Cells(gyo, 7).Value
                .Cells(saki, 6).Formula = "=D" & saki & "*E" & saki
            End With
            saki = saki + 1
        End If
    Next
    
    seikyu.Range("F32").Formula = "=SUM(F12:F31)"
    seikyu.Range("F33").Formula = "=ROUNDDOWN(F32*0.1,0)"
    seikyu.Range("F34").Formula = "=F32+F33"
    seikyu.Range("B5").Value = seikyu.Range("B3").Value & " 御中"
    seikyu.Range("F2").Value = Date
    seikyu.Select
    seikyu.Range("A1").Select
    MsgBox saki - 12 & " 件転記しました。"
End Sub
