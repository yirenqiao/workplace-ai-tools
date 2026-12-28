Option Explicit

' Gatehouse hours - night allowance, Sundays and overtime
' In and Out may be proper times or typed as 2200, 22.00 or 22:00
' K. Oduya, site services, Jan 2023
'   05/23  Sunday double time taken out of the 40 hours
'   02/24  night allowance now 95p

Private Const NIGHT_FROM As Double = 22
Private Const NIGHT_TO As Double = 6
Private Const STD_WEEK As Double = 40
Private Const NIGHT_RATE As Double = 0.95

Private Function ClockHours(ByVal v As Variant) As Double
    ' clock time in hours (22.5 = half past ten), -1 if it makes no sense
    Dim s As String
    ClockHours = -1
    If IsEmpty(v) Then Exit Function
    If VarType(v) = vbString Then
        s = Replace(Replace(Trim(v), ".", ""), ":", "")
        If Not IsNumeric(s) Then Exit Function
        If Len(s) = 3 Then s = "0" & s
        ClockHours = CInt(Left(s, 2)) + CInt(Right(s, 2)) / 60
    ElseIf v < 1 Then
        ClockHours = v * 24
    Else
        ClockHours = v \ 100 + (v Mod 100) / 60
    End If
End Function

Private Function Quarter(ByVal h As Double) As Double
    Quarter = Int(h * 4 + 0.5) / 4
End Function

Private Function Overlap(ByVal a1 As Double, ByVal a2 As Double, ByVal b1 As Double, ByVal b2 As Double) As Double
    With Application.WorksheetFunction
        Overlap = .Max(0, .Min(a2, b2) - .Max(a1, b1))
    End With
End Function

Sub WorkOutWeek()
    Dim wsC As Worksheet
    Dim r As Long, lLast As Long, nBad As Long
    Dim dIn As Double, dOut As Double, dHrs As Double, dNight As Double

    Set wsC = Worksheets("Clockings")
    lLast = wsC.Cells(wsC.Rows.Count, 1).End(xlUp).Row
    wsC.Range("G5:J" & lLast).ClearContents
    wsC.Range("A5:J" & lLast).Interior.ColorIndex = xlColorIndexNone

    For r = 5 To lLast
        If wsC.Cells(r, 1).Value <> "" Then
            dIn = ClockHours(wsC.Cells(r, 4).Value)
            dOut = ClockHours(wsC.Cells(r, 5).Value)
            If dIn < 0 Or dOut < 0 Then
                wsC.Cells(r, 10).Value = "Clocking missing"
                wsC.Range("A" & r & ":J" & r).Interior.Color = RGB(255, 199, 206)
                nBad = nBad + 1
            Else
                If dOut <= dIn Then dOut = dOut + 24        ' over midnight
                dHrs = Quarter(dOut - dIn - wsC.Cells(r, 6).Value / 60)
                dNight = Overlap(dIn, dOut, 0, NIGHT_TO) + Overlap(dIn, dOut, NIGHT_FROM, 24 + NIGHT_TO)
                wsC.Cells(r, 7).Value = dHrs
                wsC.Cells(r, 8).Value = Quarter(dNight)
                If Weekday(wsC.Cells(r, 3).Value, vbMonday) = 7 Then wsC.Cells(r, 9).Value = dHrs
            End If
        End If
    Next r
    wsC.Range("G5:I" & lLast).NumberFormat = "0.00"

    PaySheet wsC, lLast
    If nBad > 0 Then
        MsgBox nBad & " clocking(s) to sort out before you send this to payroll", vbExclamation
    Else
        MsgBox "All done", vbInformation
    End If
End Sub

Private Sub PaySheet(wsC As Worksheet, ByVal lLast As Long)
    ' one line for everybody on the Pay sheet - names and rates are already there
    Dim rngNo As Range
    Dim r As Long
    Dim dAll As Double, dSun As Double, dNight As Double, dBasic As Double, dOver As Double

    Set rngNo = wsC.Range("A5:A" & lLast)
    With Worksheets("Pay")
        r = 5
        Do Until IsEmpty(.Cells(r, 1).Value)
            dAll = WorksheetFunction.SumIf(rngNo, .Cells(r, 1).Value, rngNo.Offset(0, 6))
            dNight = WorksheetFunction.SumIf(rngNo, .Cells(r, 1).Value, rngNo.Offset(0, 7))
            dSun = WorksheetFunction.SumIf(rngNo, .Cells(r, 1).Value, rngNo.Offset(0, 8))
            dBasic = dAll - dSun
            dOver = 0
            If dBasic > STD_WEEK Then
                dOver = dBasic - STD_WEEK
                dBasic = STD_WEEK
            End If
            .Cells(r, 4).Value = dBasic
            .Cells(r, 5).Value = dOver
            .Cells(r, 6).Value = dSun
            .Cells(r, 7).Value = dNight
            .Cells(r, 8).Value = WorksheetFunction.Round((dBasic + dOver * 1.5 + dSun * 2) * .Cells(r, 3).Value _
                + dNight * NIGHT_RATE, 2)
            r = r + 1
        Loop
        .Range("D5:G" & r - 1).NumberFormat = "0.00;-0.00;-"
        .Range("H5:H" & r - 1).NumberFormat = "£#,##0.00"
        .Range("B2").Value = "Week ending " & Format(WorksheetFunction.Max(wsC.Range("C5:C" & lLast)), "dddd d mmmm yyyy")
    End With
End Sub
