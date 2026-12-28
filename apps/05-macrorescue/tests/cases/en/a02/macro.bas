Option Explicit

'------------------------------------------------------------
' Aged debtors report
' Run at month end before the credit control meeting.
' Put the "as at" date in B2 of the ledger first (blank = today)
'
' M. Okafor, Finance            08/10/2012
' 11/02/2016 MO  invoices with no date are shown in yellow
'------------------------------------------------------------

Private Const LEDGER_SHEET As String = "Sales Ledger"
Private Const REPORT_SHEET As String = "Aged Debtors"
Private Const FIRST_ROW As Long = 5

Private mwsLedger As Worksheet
Private mwsReport As Worksheet
Private mdtAsAt As Date

Public Sub AgedDebtors()
    Dim lngLast As Long
    Dim lngRow As Long
    Dim curOwed As Currency
    Dim intNoDate As Integer
    Dim strMsg As String

    Set mwsLedger = ThisWorkbook.Worksheets(LEDGER_SHEET)
    If IsDate(mwsLedger.Range("B2").Value) Then
        mdtAsAt = mwsLedger.Range("B2").Value
    Else
        mdtAsAt = Date
    End If

    Application.ScreenUpdating = False
    PrepareReport

    lngLast = mwsLedger.Cells(mwsLedger.Rows.Count, "A").End(xlUp).Row
    For lngRow = FIRST_ROW To lngLast
        curOwed = mwsLedger.Cells(lngRow, 5).Value - mwsLedger.Cells(lngRow, 6).Value
        If curOwed <> 0 Then
            If IsDate(mwsLedger.Cells(lngRow, 3).Value) Then
                AddToReport Trim(mwsLedger.Cells(lngRow, 2).Value), DaysOverdue(lngRow), curOwed
            Else
                mwsLedger.Cells(lngRow, 3).Interior.Color = vbYellow
                intNoDate = intNoDate + 1
            End If
        End If
    Next lngRow

    FinishReport
    Application.ScreenUpdating = True

    strMsg = "Aged debtors at " & Format(mdtAsAt, "dd mmm yyyy") & " is ready."
    If intNoDate > 0 Then
        strMsg = strMsg & " " & intNoDate & " invoice(s) left out because there is no date."
    End If
    MsgBox strMsg, vbInformation, "Aged debtors"
End Sub

' Days past the due date (invoice date + terms), negative = not due yet
Private Function DaysOverdue(ByVal lngRow As Long) As Long
    Dim dtDue As Date
    dtDue = DateAdd("d", mwsLedger.Cells(lngRow, 4).Value, mwsLedger.Cells(lngRow, 3).Value)
    DaysOverdue = DateDiff("d", dtDue, mdtAsAt)
End Function

Private Sub PrepareReport()
    Set mwsReport = Nothing
    On Error Resume Next
    Set mwsReport = ThisWorkbook.Worksheets(REPORT_SHEET)
    On Error GoTo 0

    If mwsReport Is Nothing Then
        Set mwsReport = ThisWorkbook.Worksheets.Add(After:=mwsLedger)
        mwsReport.Name = REPORT_SHEET
    Else
        mwsReport.Cells.Clear
    End If

    With mwsReport
        .Range("A1").Value = "Aged debtors as at " & Format(mdtAsAt, "d mmmm yyyy")
        .Range("A1").Font.Size = 14
        .Range("A1").Font.Bold = True
        .Range("A3:G3").Value = Array("Customer", "Not due", "1 to 30 days", "31 to 60 days", _
                                      "61 to 90 days", "Over 90 days", "Total")
        .Range("A3:G3").Font.Bold = True
        .Range("A3:G3").Interior.Color = RGB(217, 225, 242)
    End With
End Sub

Private Sub AddToReport(ByVal strCust As String, ByVal lngDays As Long, ByVal curOwed As Currency)
    Dim rngFound As Range
    Dim lngRow As Long
    Dim intCol As Integer

    Set rngFound = mwsReport.Columns(1).Find(What:=strCust, LookIn:=xlValues, _
                                             LookAt:=xlWhole, MatchCase:=False)
    If rngFound Is Nothing Then
        lngRow = mwsReport.Cells(mwsReport.Rows.Count, 1).End(xlUp).Row + 1
        mwsReport.Cells(lngRow, 1).Value = strCust
    Else
        lngRow = rngFound.Row
    End If

    Select Case lngDays
        Case Is <= 0: intCol = 2
        Case 1 To 30: intCol = 3
        Case 31 To 60: intCol = 4
        Case 61 To 90: intCol = 5
        Case Else: intCol = 6
    End Select
    mwsReport.Cells(lngRow, intCol).Value = mwsReport.Cells(lngRow, intCol).Value + curOwed
End Sub

Private Sub FinishReport()
    Dim lngLast As Long
    Dim lngTot As Long

    With mwsReport
        lngLast = .Cells(.Rows.Count, 1).End(xlUp).Row
        If lngLast < 4 Then Exit Sub
        .Range("A4:F" & lngLast).Sort Key1:=.Range("A4"), Order1:=xlAscending, Header:=xlNo
        .Range("G4:G" & lngLast).Formula = "=SUM(B4:F4)"

        lngTot = lngLast + 1
        .Cells(lngTot, 1).Value = "Total"
        .Range("B" & lngTot & ":G" & lngTot).FormulaR1C1 = "=SUM(R4C:R[-1]C)"
        .Cells(lngTot + 1, 1).Value = "% of total"
        .Range("B" & lngTot + 1 & ":G" & lngTot + 1).Formula = "=B" & lngTot & "/$G$" & lngTot

        .Range("B4:G" & lngTot).NumberFormat = "#,##0.00"
        .Range("B" & lngTot + 1 & ":G" & lngTot + 1).NumberFormat = "0.0%"
        .Range("A" & lngTot & ":G" & lngTot).Font.Bold = True
        .Range("A" & lngTot & ":G" & lngTot).Borders(xlEdgeTop).LineStyle = xlContinuous
        .Range("B3:G3").HorizontalAlignment = xlRight
        .Columns("A:G").AutoFit
    End With
End Sub
