Sub renban()
'連番をふる　2009/4 作成
    Dim i As Integer
    Dim n As Integer
    n = 1
    For i = 4 To Range("C65536").End(xlUp).Row
        If Cells(i, 3) <> "" Then
            If Cells(i, 5) = "取消" Then
                Cells(i, 1) = "-"
            Else
                Cells(i, 1) = n
                n = n + 1
            End If
        Else
            Cells(i, 1) = ""
        End If
    Next
    Range("A4").Select
End Sub
