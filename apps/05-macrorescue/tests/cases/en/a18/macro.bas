Option Explicit

' One invoice sheet per customer for all jobs that have no invoice number yet
' The Template sheet must stay exactly as it is!  (rows 16-30 are the lines)
' Steve H (contractor), Sept 2014, for Carlow Site Services

Const LINE1 As Integer = 16
Const MAXLINES As Integer = 15

Dim wsJobs As Worksheet
Dim wsCust As Worksheet
Dim lastJob As Long

Sub RaiseInvoices()
    Dim invDate As Date
    Dim answer As String
    Dim r As Long
    Dim nextNo As Long
    Dim waiting As Long
    Dim made As Integer

    Set wsJobs = Worksheets("Jobs")
    Set wsCust = Worksheets("Customers")
    lastJob = wsJobs.Cells(Rows.Count, 1).End(xlUp).Row

    answer = InputBox("Invoice date?", "Raise invoices", Format(Date, "dd/mm/yyyy"))
    If answer = "" Then Exit Sub
    If Not IsDate(answer) Then
        MsgBox answer & " is not a date", vbExclamation
        Exit Sub
    End If
    invDate = CDate(answer)
    nextNo = wsJobs.Range("K2").Value

    For r = 2 To wsCust.Cells(Rows.Count, 1).End(xlUp).Row
        waiting = Application.WorksheetFunction.CountIfs(wsJobs.Range("C2:C" & lastJob), wsCust.Cells(r, 1).Value, _
                                                         wsJobs.Range("H2:H" & lastJob), "")
        If waiting > MAXLINES Then
            MsgBox "Too many jobs for " & wsCust.Cells(r, 2).Value & ", please do this one by hand", vbExclamation
        ElseIf waiting > 0 Then
            MakeInvoice r, nextNo, invDate
            nextNo = nextNo + 1
            made = made + 1
        End If
    Next r

    wsJobs.Range("K2").Value = nextNo
    wsJobs.Activate
    MsgBox made & " invoices made, next number is " & nextNo, vbInformation, "Raise invoices"
End Sub

Private Sub MakeInvoice(ByVal custRow As Long, ByVal invNo As Long, ByVal invDate As Date)
    Dim ws As Worksheet
    Dim r As Long
    Dim n As Integer

    Worksheets("Template").Copy After:=Worksheets(Worksheets.Count)
    Set ws = ActiveSheet
    ws.Name = "Inv " & invNo

    FillAddress ws, custRow
    ws.Range("F7").Value = invNo
    ws.Range("F8").Value = invDate
    ws.Range("F9").Value = DueDate(invDate, wsCust.Cells(custRow, 7).Value)
    ws.Range("F10").Value = wsCust.Cells(custRow, 1).Value

    For r = 2 To lastJob
        If wsJobs.Cells(r, 3).Value = wsCust.Cells(custRow, 1).Value And wsJobs.Cells(r, 8).Value = "" Then
            With ws.Rows(LINE1 + n)
                .Cells(1).Value = wsJobs.Cells(r, 2).Value
                .Cells(2).Value = "Job " & wsJobs.Cells(r, 1).Value & " - " & Trim(wsJobs.Cells(r, 4).Value)
                .Cells(3).Value = wsJobs.Cells(r, 5).Value
                .Cells(4).Value = wsJobs.Cells(r, 6).Value
                .Cells(5).Value = IIf(wsJobs.Cells(r, 7).Value = "Z", "Z", "S")
                .Cells(6).Formula = "=ROUND(C" & LINE1 + n & "*D" & LINE1 + n & ",2)"
            End With
            wsJobs.Cells(r, 8).Value = invNo
            n = n + 1
        End If
    Next r

    ' take out the lines not needed, leave one empty
    If n < MAXLINES - 1 Then
        ws.Rows(LINE1 + n + 1 & ":" & LINE1 + MAXLINES - 1).Delete Shift:=xlUp
    End If
End Sub

' name, two address lines, town, postcode - without gaps
Private Sub FillAddress(ws As Worksheet, ByVal custRow As Long)
    Dim c As Integer, k As Integer
    k = 7
    For c = 2 To 6
        If Trim(wsCust.Cells(custRow, c).Value) <> "" Then
            ws.Cells(k, 1).Value = Trim(wsCust.Cells(custRow, c).Value)
            k = k + 1
        End If
    Next c
End Sub

Private Function DueDate(ByVal invDate As Date, ByVal terms As Variant) As Date
    If UCase(terms) = "EOM" Then
        ' end of the month after the invoice month
        DueDate = DateSerial(Year(invDate), Month(invDate) + 2, 0)
    ElseIf IsNumeric(terms) And terms <> "" Then
        DueDate = DateAdd("d", terms, invDate)
    Else
        DueDate = DateAdd("d", 30, invDate)
    End If
End Function
