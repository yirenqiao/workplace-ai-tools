Sub chofuku()
'氏名（スペース無視）＋生年月日で重複を調べる
Dim dic, i, k, nm
Set dic = CreateObject("Scripting.Dictionary")
With Sheets("顧客")
    For i = 2 To .Range("A" & Rows.Count).End(xlUp).Row
        nm = Replace(Replace(.Cells(i, 2).Value, " ", ""), "　", "")
        k = nm & "|" & .Cells(i, 3).Value
        If nm <> "" Then
            If dic.Exists(k) Then
                .Range(.Cells(i, 1), .Cells(i, 5)).Interior.Color = RGB(255, 255, 153)
                .Cells(i, 6).Value = dic(k) & "行目と重複"
            Else
                dic.Add k, i
            End If
        End If
    Next
End With
End Sub
