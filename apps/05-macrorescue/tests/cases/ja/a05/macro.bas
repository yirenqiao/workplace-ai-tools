Sub meibo_seikei()
    Dim i, saigo
    saigo = Range("A1").CurrentRegion.Rows.Count
    For i = 2 To saigo
        '氏名の全角スペースを半角に統一
        Cells(i, 2) = Trim(Replace(Cells(i, 2), "　", " "))
        'フリガナは全角カタカナ
        Cells(i, 3) = StrConv(Cells(i, 3), vbWide + vbKatakana)
        '郵便番号
        z = StrConv(Cells(i, 4), vbNarrow)
        z = Replace(z, "-", "")
        If Len(z) = 7 Then Cells(i, 4) = Left(z, 3) & "-" & Right(z, 4)
        '敬称
        If Right(Cells(i, 2), 1) <> "様" Then Cells(i, 2) = Cells(i, 2) & " 様"
    Next i
End Sub
