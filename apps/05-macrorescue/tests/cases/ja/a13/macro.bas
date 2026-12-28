Option Explicit

' 未入金の一覧をメールで営業部に送る（表示まで。送信は手で）
Sub 未入金メール()
    Dim olApp As Object
    Dim olMail As Object
    Dim i As Long, cnt As Long
    Dim honbun As String
    
    honbun = "営業部各位" & vbCrLf & vbCrLf & "以下の請求が未入金です。確認をお願いします。" & vbCrLf & vbCrLf
    With ActiveSheet
        For i = 2 To .Cells(.Rows.Count, 1).End(xlUp).Row
            If .Cells(i, 4).Value - .Cells(i, 5).Value > 0 Then
                honbun = honbun & "・" & .Cells(i, 1).Value & "　" & .Cells(i, 2).Value
                honbun = honbun & "　残 " & Format(.Cells(i, 4).Value - .Cells(i, 5).Value, "#,##0") & "円" & vbCrLf
                .Cells(i, 6).Value = Format(Date, "m/d") & "連絡"
                cnt = cnt + 1
            End If
        Next i
    End With
    If cnt = 0 Then Exit Sub
    
    On Error Resume Next
    Set olApp = GetObject(, "Outlook.Application")
    If olApp Is Nothing Then Set olApp = CreateObject("Outlook.Application")
    On Error GoTo 0
    
    Set olMail = olApp.CreateItem(0)
    With olMail
        .To = "営業部共有"          'アドレス帳の表示名
        .Subject = "【経理】未入金のお知らせ " & Format(Date, "yyyy/mm/dd")
        .Body = honbun
        .Display
        '.Send
    End With
    Set olMail = Nothing
    Set olApp = Nothing
End Sub
