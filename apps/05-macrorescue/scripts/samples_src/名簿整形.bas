' 会員名簿の整形　（書いた人：不明）
Sub 名簿整形()
    Dim i As Integer
    Dim tel As String
    Range("A1").Select
    saigo = Cells(Rows.Count, 1).End(xlUp).Row
    For i = 2 To saigo
        '氏名の間は全角スペース1つ
        Cells(i, 2) = Replace(Trim(Cells(i, 2)), " ", "　")
        'フリガナは半角にする（宛名ソフトのため）
        Cells(i, 3) = StrConv(Trim(Cells(i, 3)), vbKatakana + vbNarrow)
        '電話番号のハイフンを取る
        tel = StrConv(Cells(i, 4), vbNarrow)
        tel = Replace(Replace(tel, "-", ""), "(", "")
        tel = Replace(tel, ")", "")
        If Len(tel) = 9 Or Len(tel) = 10 And Left(tel, 1) <> "0" Then tel = "0" & tel
        Cells(i, 4).NumberFormat = "@"
        Cells(i, 4) = tel
        '入会日から年数
        Cells(i, 6) = DateDiff("yyyy", Cells(i, 5), Date)
        If Cells(i, 6) >= 10 Then Cells(i, 7) = "ゴールド" Else Cells(i, 7) = "一般"
    Next
    Range("A1:G" & saigo).Borders.LineStyle = xlContinuous
    Columns("A:G").AutoFit
    MsgBox saigou - 1 & "件を整えました"
End Sub

Private Sub 旧処理()
    'Cells(1, 1) = "会員番号"
    'Cells(1, 2) = "氏名"
    'Range("A1:G1").Interior.Color = 65535
    Cells(1, 8) = ""
End Sub
