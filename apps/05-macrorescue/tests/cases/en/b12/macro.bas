Sub SendTicketReminders()
' e-mails the supervisor when somebody's ticket runs out in the next 60 days
' JR 2018 - late binding so it works on the old PC in the yard office too
    Dim olApp As Object, olMail As Object
    Dim ws As Worksheet
    Dim r As Long, lngSent As Long
    Dim dtExp As Date
    Dim strWhat As String

    If MsgBox("Send the reminder e-mails now?", vbYesNo + vbQuestion, "Tickets") <> vbYes Then Exit Sub

    On Error GoTo NoOutlook
    Set olApp = CreateObject("Outlook.Application")
    On Error GoTo 0

    Set ws = Worksheets("Tickets")
    For r = 5 To ws.Cells(ws.Rows.Count, "A").End(xlUp).Row
        If IsDate(ws.Cells(r, "D").Value) And ws.Cells(r, "F").Value = "" Then
            dtExp = ws.Cells(r, "D").Value
            If dtExp <= Date + 60 And InStr(ws.Cells(r, "E").Value, "@") > 0 Then
                If dtExp < Date Then
                    strWhat = "RAN OUT on " & Format(dtExp, "d mmmm yyyy")
                Else
                    strWhat = "runs out on " & Format(dtExp, "d mmmm yyyy") & " (" & dtExp - Date & " days)"
                End If
                Set olMail = olApp.CreateItem(0)
                With olMail
                    .To = Trim(ws.Cells(r, "E").Value)
                    .Subject = ws.Cells(r, "C").Value & " - " & ws.Cells(r, "B").Value
                    .Body = "Hello," & vbCrLf & vbCrLf & ws.Cells(r, "B").Value & "'s " & ws.Cells(r, "C").Value & _
                        " " & strWhat & "." & vbCrLf & "Please let me know which course dates suit." & vbCrLf & vbCrLf & "Training desk"
                    .Send
                End With
                ws.Cells(r, "F").Value = Date
                ws.Cells(r, "F").NumberFormat = "dd/mm/yyyy"
                lngSent = lngSent + 1
            End If
        End If
    Next r
    MsgBox lngSent & " e-mails sent", vbInformation, "Tickets"
    Exit Sub

NoOutlook:
    MsgBox "Outlook would not start: " & Err.Description, vbCritical, "Tickets"
End Sub
