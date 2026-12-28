Option Explicit

' Despatch dates for the order book
' - orders after 2pm, at the weekend or on a bank holiday count from the next working day
' - bank holidays are on the Dates sheet (range name BankHols), needs doing every autumn!!

Const CUTOFF As String = "14:00"

Private Function DespatchDate(ByVal dtIn As Date, ByVal nDays As Integer) As Date
    Dim dtStart As Date
    dtStart = Int(dtIn)
    If dtIn - Int(dtIn) > TimeValue(CUTOFF) Then dtStart = dtStart + 1
    dtStart = WorksheetFunction.WorkDay(dtStart - 1, 1, Range("BankHols"))
    DespatchDate = WorksheetFunction.WorkDay(dtStart, nDays, Range("BankHols"))
End Function

Sub PromiseDates()
    Dim r As Long, lr As Long
    Dim nDays As Integer, nLate As Integer
    Dim dtBy As Date

    On Error GoTo Oops
    With Worksheets("Orders")
        lr = .Range("A" & .Rows.Count).End(xlUp).Row
        For r = 4 To lr
            .Cells(r, 7).ClearContents
            If .Cells(r, 1).Value <> "" Then
                If Not IsDate(.Cells(r, 3).Value) Then
                    .Cells(r, 7).Value = "No order date"
                Else
                    nDays = .Cells(r, 4).Value
                    If IsEmpty(.Cells(r, 4).Value) Then nDays = 5       'standard
                    dtBy = DespatchDate(.Cells(r, 3).Value, nDays)
                    .Cells(r, 5).Value = dtBy
                    .Cells(r, 5).Font.Bold = False
                    If .Cells(r, 6).Value <> "" Then
                        If .Cells(r, 6).Value > dtBy Then .Cells(r, 7).Value = "Went late"
                    ElseIf dtBy < Date Then
                        nLate = WorksheetFunction.NetworkDays(dtBy, Date, Range("BankHols")) - 1
                        .Cells(r, 7).Value = "LATE " & nLate & " day" & IIf(nLate = 1, "", "s")
                        .Cells(r, 5).Font.Bold = True
                    ElseIf dtBy = Date Then
                        .Cells(r, 7).Value = "TODAY"
                    End If
                End If
            End If
        Next r
        .Range("E4:E" & lr).NumberFormat = "ddd dd/mm/yy"
    End With
    Exit Sub
Oops:
    MsgBox "Stuck at row " & r & ": " & Err.Description, vbCritical, "Promise dates"
End Sub
