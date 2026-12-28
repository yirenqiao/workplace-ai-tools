Option Explicit

'Overtime calc for the yard timesheets
'  Basic         = first 7.5 hours Mon-Fri
'  Time and half = over 7.5 hours Mon-Fri and all of Saturday
'  Double        = Sunday and bank holidays (list is on the Bank Hols sheet)
'Hours go to the nearest quarter

Type StaffHours
    StaffName As String
    Basic As Double
    TimeHalf As Double
    DoubleTime As Double
End Type

Const STD_DAY As Double = 7.5

Dim Staff() As StaffHours
Dim StaffCount As Integer

Sub CalcOvertime()
    Dim ws As Worksheet
    Dim LastRow As Long, r As Long
    Dim Hrs As Double
    Dim WorkDate As Date
    Dim idx As Integer

    StaffCount = 0
    Erase Staff
    Set ws = Worksheets("Timesheet")
    LastRow = ws.Range("B" & ws.Rows.Count).End(xlUp).Row
    ws.Range("F4:J" & LastRow).ClearContents

    For r = 4 To LastRow
        If ws.Cells(r, 2).Value = "" Then
            'gap between the weeks
        ElseIf ws.Cells(r, 1).Value = "" Or ws.Cells(r, 3).Value = "" Or ws.Cells(r, 4).Value = "" Then
            ws.Cells(r, 6).Value = "?"
        Else
            WorkDate = ws.Cells(r, 1).Value
            Hrs = HoursWorked(ws.Cells(r, 3).Value, ws.Cells(r, 4).Value, ws.Cells(r, 5).Value)
            idx = FindStaff(ws.Cells(r, 2).Value)
            ws.Cells(r, 6).Value = WeekdayName(Weekday(WorkDate, vbMonday), True)
            ws.Cells(r, 7).Value = Hrs

            Select Case True
                Case IsBankHoliday(WorkDate), Weekday(WorkDate) = vbSunday
                    ws.Cells(r, 10).Value = Hrs
                    Staff(idx).DoubleTime = Staff(idx).DoubleTime + Hrs
                Case Weekday(WorkDate) = vbSaturday
                    ws.Cells(r, 9).Value = Hrs
                    Staff(idx).TimeHalf = Staff(idx).TimeHalf + Hrs
                Case Hrs > STD_DAY
                    ws.Cells(r, 8).Value = STD_DAY
                    ws.Cells(r, 9).Value = Hrs - STD_DAY
                    Staff(idx).Basic = Staff(idx).Basic + STD_DAY
                    Staff(idx).TimeHalf = Staff(idx).TimeHalf + Hrs - STD_DAY
                Case Else
                    ws.Cells(r, 8).Value = Hrs
                    Staff(idx).Basic = Staff(idx).Basic + Hrs
            End Select
        End If
    Next r
    ws.Range("G4:J" & LastRow).NumberFormat = "0.00"

    WriteSummary
    MsgBox "Done - " & StaffCount & " people on the summary"
End Sub

Function HoursWorked(ByVal StartT As Date, ByVal EndT As Date, ByVal BreakMins As Variant) As Double
    If EndT < StartT Then EndT = EndT + 1       'night shift
    HoursWorked = (EndT - StartT) * 24 - Val(BreakMins) / 60
    HoursWorked = Int(HoursWorked * 4 + 0.5) / 4
End Function

Function IsBankHoliday(d As Date) As Boolean
    IsBankHoliday = Application.WorksheetFunction.CountIf(Worksheets("Bank Hols").Range("A:A"), CLng(d)) > 0
End Function

Function FindStaff(ByVal NameIn As String) As Integer
    Dim i As Integer
    NameIn = Application.WorksheetFunction.Trim(NameIn)
    For i = 1 To StaffCount
        If LCase(Staff(i).StaffName) = LCase(NameIn) Then
            FindStaff = i
            Exit Function
        End If
    Next i
    StaffCount = StaffCount + 1
    ReDim Preserve Staff(1 To StaffCount)
    Staff(StaffCount).StaffName = NameIn
    FindStaff = StaffCount
End Function

Sub WriteSummary()
    Dim wsSum As Worksheet
    Dim i As Integer
    Dim Rate As Variant

    On Error Resume Next
    Application.DisplayAlerts = False
    Worksheets("Summary").Delete
    Application.DisplayAlerts = True
    On Error GoTo 0

    Set wsSum = Worksheets.Add(Before:=Worksheets(1))
    wsSum.Name = "Summary"
    wsSum.Range("A1") = "Hours for payroll"
    wsSum.Range("A1").Font.Bold = True
    wsSum.Range("A3:F3") = Array("Name", "Basic", "Time and half", "Double", "Rate", "Gross")
    wsSum.Range("A3:F3").Font.Bold = True
    For i = 1 To StaffCount
        With wsSum
            .Cells(i + 3, 1) = Staff(i).StaffName
            .Cells(i + 3, 2) = Staff(i).Basic
            .Cells(i + 3, 3) = Staff(i).TimeHalf
            .Cells(i + 3, 4) = Staff(i).DoubleTime
            Rate = Application.VLookup(Staff(i).StaffName, Worksheets("Rates").Range("A:B"), 2, False)
            If IsError(Rate) Then
                .Cells(i + 3, 5).Interior.Color = RGB(255, 0, 0)    'not on the Rates sheet
            Else
                .Cells(i + 3, 5) = Rate
            End If
            .Cells(i + 3, 6).FormulaR1C1 = "=ROUND((RC2+RC3*1.5+RC4*2)*RC5,2)"
        End With
    Next i
    wsSum.Range("B4:F" & StaffCount + 3).NumberFormat = "0.00"
    wsSum.Columns("A:F").AutoFit
End Sub
