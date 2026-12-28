Option Explicit
'=====================================================================
' Rowan House - weekly hours to pay
' v1.0  06/2014  M. Adeyemi
' v1.2  09/2015  sleep-ins are a flat amount, not hours
' v1.3  04/2017  bank holidays at double time
'=====================================================================
Private Const NIGHT_EXTRA As Double = 1.25      '£ per hour, 8pm to 8am
Private Const WEEKEND_EXTRA As Double = 0.75    '£ per hour, by the day the shift starts
Private Const SLEEP_IN As Double = 48.5

Private Type tCarer
    strName As String
    dblRate As Double
    dblHours As Double
    dblNight As Double
    dblWeekend As Double
    dblBankHol As Double
    intSleeps As Integer
End Type

Private arrCarer() As tCarer
Private intCarers As Integer

Public Sub PayrollHours()
    Dim wsShifts As Worksheet
    Dim lngRow As Long, lngLast As Long, intC As Integer
    Dim dtmShift As Date, dtmLatest As Date
    Dim lngStart As Long, lngEnd As Long, dblHrs As Double

    Set wsShifts = ThisWorkbook.Worksheets("Shifts")
    intCarers = 0
    Erase arrCarer
    lngLast = wsShifts.Cells(wsShifts.Rows.Count, 2).End(xlUp).Row
    For lngRow = 4 To lngLast
        If Trim(wsShifts.Cells(lngRow, 2).Value) <> "" Then
            intC = CarerIndex(Trim(wsShifts.Cells(lngRow, 2).Value))
            dtmShift = wsShifts.Cells(lngRow, 1).Value
            If dtmShift > dtmLatest Then dtmLatest = dtmShift

            If UCase(wsShifts.Cells(lngRow, 6).Value) = "S" Then
                arrCarer(intC).intSleeps = arrCarer(intC).intSleeps + 1
            Else
                lngStart = ToMinutes(wsShifts.Cells(lngRow, 3).Value)
                lngEnd = ToMinutes(wsShifts.Cells(lngRow, 4).Value)
                If lngEnd <= lngStart Then lngEnd = lngEnd + 1440   'finished next morning
                dblHrs = (lngEnd - lngStart - Val(wsShifts.Cells(lngRow, 5).Value)) / 60

                With arrCarer(intC)
                    .dblHours = .dblHours + dblHrs
                    .dblNight = .dblNight + NightHours(lngStart, lngEnd)
                    If IsBankHoliday(dtmShift) Then
                        .dblBankHol = .dblBankHol + dblHrs
                    ElseIf Weekday(dtmShift, vbMonday) > 5 Then
                        .dblWeekend = .dblWeekend + dblHrs
                    End If
                End With
            End If
        End If
    Next lngRow

    If intCarers = 0 Then Exit Sub
    WritePaySheet dtmLatest
    MsgBox intCarers & " carers written to the Pay sheet.", vbInformation, "Payroll"
End Sub

Private Function CarerIndex(ByVal strName As String) As Integer
    Dim i As Integer
    For i = 1 To intCarers
        If StrComp(arrCarer(i).strName, strName, vbTextCompare) = 0 Then
            CarerIndex = i
            Exit Function
        End If
    Next i
    intCarers = intCarers + 1
    ReDim Preserve arrCarer(1 To intCarers)
    arrCarer(intCarers).strName = strName
    arrCarer(intCarers).dblRate = Application.WorksheetFunction.VLookup(strName, _
        ThisWorkbook.Worksheets("Staff").Range("A2:C40"), 3, False)
    CarerIndex = intCarers
End Function

Private Function ToMinutes(ByVal varTime As Variant) As Long
    'some of them type the time as text
    ToMinutes = CLng(CDbl(CDate(varTime)) * 1440)
End Function

Private Function NightHours(ByVal lngFrom As Long, ByVal lngTo As Long) As Double
    'counts quarter hours between 20:00 and 08:00
    Dim m As Long, lngQuarters As Long
    For m = lngFrom To lngTo - 15 Step 15
        If (m Mod 1440) >= 1200 Or (m Mod 1440) < 480 Then lngQuarters = lngQuarters + 1
    Next m
    NightHours = lngQuarters / 4
End Function

Private Function IsBankHoliday(ByVal dtmDay As Date) As Boolean
    IsBankHoliday = (Application.WorksheetFunction.CountIf( _
        ThisWorkbook.Worksheets("Staff").Range("F2:F20"), CLng(dtmDay)) > 0)
End Function

Private Sub WritePaySheet(ByVal dtmWeekEnd As Date)
    Dim wsPay As Worksheet
    Dim i As Integer, lngTot As Long

    Set wsPay = ThisWorkbook.Worksheets("Pay")
    wsPay.Cells.Clear
    wsPay.Range("A1").Value = "Pay for week ending " & Format(dtmWeekEnd, "dddd d mmmm yyyy")
    wsPay.Range("A1").Font.Bold = True
    wsPay.Range("A3:H3").Value = Array("Name", "Rate", "Hours", "Night", "Weekend", "Bank hol", "Sleep-ins", "Gross")
    For i = 1 To intCarers
        With arrCarer(i)
            wsPay.Cells(i + 3, 1).Value = .strName
            wsPay.Cells(i + 3, 2).Value = .dblRate
            wsPay.Cells(i + 3, 3).Value = .dblHours
            wsPay.Cells(i + 3, 4).Value = .dblNight
            wsPay.Cells(i + 3, 5).Value = .dblWeekend
            wsPay.Cells(i + 3, 6).Value = .dblBankHol
            wsPay.Cells(i + 3, 7).Value = .intSleeps
            wsPay.Cells(i + 3, 8).Value = Application.WorksheetFunction.Round((.dblHours + .dblBankHol) * .dblRate _
                + .dblNight * NIGHT_EXTRA + .dblWeekend * WEEKEND_EXTRA + .intSleeps * SLEEP_IN, 2)
        End With
    Next i

    wsPay.Range("A3").Resize(intCarers + 1, 8).Sort Key1:=wsPay.Range("A3"), Order1:=xlAscending, Header:=xlYes

    lngTot = intCarers + 4
    wsPay.Cells(lngTot, 1).Value = "Total"
    wsPay.Range(wsPay.Cells(lngTot, 3), wsPay.Cells(lngTot, 8)).Formula = "=SUM(C4:C" & lngTot - 1 & ")"
    wsPay.Range("B4:B" & lngTot).NumberFormat = "#,##0.00"
    wsPay.Range("C4:F" & lngTot).NumberFormat = "0.00"
    wsPay.Range("H4:H" & lngTot).NumberFormat = "£#,##0.00"
    With wsPay.Range("A" & lngTot & ":H" & lngTot)
        .Font.Bold = True
        .Borders(xlEdgeTop).LineStyle = xlContinuous
        .Borders(xlEdgeBottom).LineStyle = xlDouble
    End With
    wsPay.Range("A3:H3").Font.Bold = True
    wsPay.Range("A3:H3").Interior.Color = RGB(221, 235, 247)
    wsPay.Columns("A:H").AutoFit
End Sub
