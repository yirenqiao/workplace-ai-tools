Option Explicit
' Invoices   accounts, 04/2015
' copies the template for each customer, saves it as PDF and e-mails it
Const SAVE_TO As String = "\\files01\accounts\Invoices\"
Const PASS As String = "accounts2015"

Sub SendInvoices()
    Dim wsCust As Worksheet, wsTemplate As Worksheet, ws As Worksheet
    Dim i As Long, lngSent As Long
    Dim strFile As String

    If MsgBox("This makes the invoices and e-mails them to the customers. Go ahead?", vbYesNo) = vbNo Then Exit Sub
    Set wsCust = Worksheets("Customers")
    Set wsTemplate = Worksheets("Template")
    Application.DisplayAlerts = False
    On Error Resume Next

    For i = 2 To 100
        If wsCust.Cells(i, 1).Value = "" Then Exit For
        If wsCust.Cells(i, 4).Value = 0 Then GoTo NextOne
        wsTemplate.Copy After:=Worksheets(Worksheets.Count)
        Set ws = ActiveSheet
        ws.Unprotect PASS
        ws.Name = wsCust.Cells(i, 1).Value
        ws.Range("A3").Value = wsCust.Cells(i, 2).Value
        ws.Range("D3").Value = Date
        ws.Range("D10").Value = wsCust.Cells(i, 4).Value
        ws.Range("D11").Value = DueDate(wsCust.Cells(i, 5).Value)
        strFile = SAVE_TO & Format(Date, "yyyy-mm") & " " & wsCust.Cells(i, 1).Value & ".pdf"
        ws.ExportAsFixedFormat Type:=xlTypePDF, Filename:=strFile
        MailInvoice wsCust.Cells(i, 3).Value, strFile
        ws.Delete
        lngSent = lngSent + 1
NextOne:
    Next i
    Application.DisplayAlerts = True
    MsgBox lngSent & " invoices sent."
End Sub

' terms: 0 = 30 days end of month, 1 = 14 days
Private Function DueDate(varTerms As Variant) As Date
    If varTerms = 1 Then
        DueDate = Date + 14
    Else
        DueDate = DateSerial(Year(Date), Month(Date) + 2, 0)
    End If
End Function

Private Sub MailInvoice(strTo As String, strFile As String)
    Dim olApp As Object, m As Object
    Set olApp = CreateObject("Outlook.Application")
    Set m = olApp.CreateItem(0)
    m.To = strTo
    m.BCC = "martin.hale@brackenmoor.example"
    m.Subject = "Your invoice from Brackenmoor Trading"
    m.Attachments.Add strFile
    m.Send
End Sub
