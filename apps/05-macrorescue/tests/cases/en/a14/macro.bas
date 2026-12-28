Option Explicit

'==========================================================
' Overdue invoices - reminder e-mails through Outlook
' stage 1: 1-14 days late     friendly reminder
' stage 2: 15-30 days late    second reminder
' stage 3: more than 30 days  statutory interest + fixed compensation
' Late Payment of Commercial Debts (Interest) Act 1998
'
' R. Castellan, credit control     created 06/2015
' 01/2024  base rate now comes from the Settings sheet
'==========================================================

Private Const olMailItem As Long = 0
Private Const FIRST_ROW As Long = 4

Private mobjOutlook As Object
Private mdblRate As Double          'statutory rate per year: base rate + 8%

Public Sub SendReminders()
    Dim wsDue As Worksheet
    Dim lngRow As Long, lngLast As Long
    Dim lngDays As Long
    Dim intStage As Integer
    Dim intSent As Integer, intNoMail As Integer
    Dim curClaim As Currency

    Set wsDue = ThisWorkbook.Worksheets("Overdue")
    mdblRate = ThisWorkbook.Worksheets("Settings").Range("B2").Value + 0.08
    lngLast = wsDue.Cells(wsDue.Rows.Count, "A").End(xlUp).Row

    If MsgBox("Send the reminders for " & Format(Date, "d mmmm yyyy") & " now?", _
              vbYesNo + vbQuestion, "Reminders") <> vbYes Then Exit Sub

    On Error Resume Next
    Set mobjOutlook = GetObject(, "Outlook.Application")
    If mobjOutlook Is Nothing Then Set mobjOutlook = CreateObject("Outlook.Application")
    On Error GoTo 0
    If mobjOutlook Is Nothing Then
        MsgBox "Outlook is not there.", vbCritical, "Reminders"
        Exit Sub
    End If

    For lngRow = FIRST_ROW To lngLast
        If wsDue.Cells(lngRow, 1).Value <> "" And IsDate(wsDue.Cells(lngRow, 4).Value) Then
            lngDays = Date - wsDue.Cells(lngRow, 4).Value
            intStage = StageFor(lngDays)
            If intStage > 0 And wsDue.Cells(lngRow, 9).Value <> "dispute" Then
                curClaim = 0
                If intStage = 3 Then
                    curClaim = LateInterest(wsDue.Cells(lngRow, 5).Value, lngDays) _
                             + Compensation(wsDue.Cells(lngRow, 5).Value)
                End If
                wsDue.Cells(lngRow, 6).Value = lngDays
                wsDue.Cells(lngRow, 7).Value = CDbl(curClaim)

                If InStr(wsDue.Cells(lngRow, 3).Value, "@") > 0 Then
                    MailOne wsDue, lngRow, intStage, lngDays, curClaim
                    wsDue.Cells(lngRow, 8).Value = Date
                    wsDue.Cells(lngRow, 9).Value = "stage " & intStage
                    intSent = intSent + 1
                Else
                    wsDue.Cells(lngRow, 9).Value = "no e-mail - ring them"
                    wsDue.Cells(lngRow, 9).Font.Color = vbRed
                    intNoMail = intNoMail + 1
                End If
            End If
        End If
    Next lngRow

    Set mobjOutlook = Nothing
    MsgBox intSent & " reminders sent, " & intNoMail & " without an address.", vbInformation, "Reminders"
End Sub

Private Function StageFor(ByVal lngDays As Long) As Integer
    Select Case lngDays
        Case Is < 1: StageFor = 0
        Case 1 To 14: StageFor = 1
        Case 15 To 30: StageFor = 2
        Case Else: StageFor = 3
    End Select
End Function

'simple interest per day on the gross amount
Private Function LateInterest(ByVal curAmount As Currency, ByVal lngDays As Long) As Currency
    LateInterest = Application.WorksheetFunction.Round(curAmount * mdblRate / 365 * lngDays, 2)
End Function

Private Function Compensation(ByVal curAmount As Currency) As Currency
    If curAmount < 1000 Then
        Compensation = 40
    ElseIf curAmount < 10000 Then
        Compensation = 70
    Else
        Compensation = 100
    End If
End Function

Private Sub MailOne(wsDue As Worksheet, lngRow As Long, intStage As Integer, lngDays As Long, curClaim As Currency)
    Dim objMail As Object
    Dim strBody As String
    Dim strInv As String

    strInv = wsDue.Cells(lngRow, 1).Value
    strBody = "Dear " & wsDue.Cells(lngRow, 2).Value & "," & vbCrLf & vbCrLf & _
              "Invoice " & strInv & " for " & Format(wsDue.Cells(lngRow, 5).Value, "Currency") & _
              " was due on " & Format(wsDue.Cells(lngRow, 4).Value, "Long Date") & " and is now " & lngDays & " days late." & vbCrLf

    Select Case intStage
        Case 1
            strBody = strBody & "If you have paid it in the last few days, please ignore this message."
        Case 2
            strBody = strBody & "Please pay within 7 days or tell us if there is a problem with it."
        Case 3
            strBody = strBody & "We are now adding interest and compensation of " & Format(curClaim, "Currency") & _
                      " under the late payment legislation, which makes " & _
                      Format(wsDue.Cells(lngRow, 5).Value + curClaim, "Currency") & " in total."
    End Select
    strBody = strBody & vbCrLf & vbCrLf & "Kind regards" & vbCrLf & ThisWorkbook.Worksheets("Settings").Range("B3").Value

    Set objMail = mobjOutlook.CreateItem(olMailItem)
    With objMail
        .To = Trim(wsDue.Cells(lngRow, 3).Value)
        .Subject = Choose(intStage, "Reminder: ", "Second reminder: ", "OVERDUE: ") & "invoice " & strInv
        .Body = strBody
        If intStage = 3 Then .CC = ThisWorkbook.Worksheets("Settings").Range("B4").Value
        .Send
    End With
End Sub
