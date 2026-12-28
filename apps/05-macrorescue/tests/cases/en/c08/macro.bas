Sub Mail_expiring()
'got this off the internet and changed it - Dawn
Dim OutApp As Object
Dim OutMail As Object
Dim cell As Range
Set OutApp = CreateObject("Outlook.Application")
For Each cell In Sheets("Training").Range("E2:E60")
    If IsDate(cell.Value) And cell.Offset(0, 1).Value = "" And cell.Offset(0, 2).Value Like "*@*" Then
        If cell.Value - Date < 42 Then
            Set OutMail = OutApp.CreateItem(0)
            With OutMail
                .To = cell.Offset(0, 2).Value
                .CC = Sheets("Training").Range("J1").Value
                .Subject = cell.Offset(0, -1).Value & " certificate - runs out " & Format(cell.Value, "dd/mm/yyyy")
                .Body = "Hi " & cell.Offset(0, -3).Value & vbNewLine & vbNewLine & "Your certificate needs renewing. Please see me for a date." & vbNewLine & vbNewLine & "Dawn"
                .Send
            End With
            cell.Offset(0, 1).Value = Date
        End If
    End If
Next cell
End Sub
