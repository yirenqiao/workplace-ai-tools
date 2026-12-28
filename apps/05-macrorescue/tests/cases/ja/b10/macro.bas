Option Explicit

'振込データを固定長テキストで書き出す
Sub 振込テキスト出力()
    Dim fNo As Integer
    Dim fName As String
    Dim i As Long, kensu As Long
    Dim goukei As Currency
    Dim rec As String

    On Error GoTo ErrTrap
    fName = Range("H1").Value & "\FURI" & Format(Date, "yymmdd") & ".txt"
    If Dir(fName) <> "" Then Kill fName
    fNo = FreeFile
    Open fName For Output As #fNo

    Print #fNo, "1" & "21" & Format(Range("E2").Value, "mmdd") & Space(20)
    For i = 2 To Cells(Rows.Count, 1).End(xlUp).Row
        If Cells(i, 4).Value > 0 Then
            rec = "2" & Format(Cells(i, 1).Value, "0000")
            rec = rec & Left(Cells(i, 3).Value & Space(30), 30)
            rec = rec & Format(Cells(i, 4).Value, "0000000000")
            Print #fNo, rec
            kensu = kensu + 1
            goukei = goukei + Cells(i, 4).Value
        End If
    Next i
    Print #fNo, "8" & Format(kensu, "000000") & Format(goukei, "000000000000")
    Print #fNo, "9"
    Close #fNo

    Range("H2").Value = Now
    MsgBox kensu & "件 " & Format(goukei, "#,##0") & "円を書き出しました。", vbInformation
    Exit Sub
ErrTrap:
    Close
    MsgBox "エラー：" & Err.Description, vbCritical
End Sub
