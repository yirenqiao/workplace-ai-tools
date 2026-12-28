Option Explicit

' Holiday allowance for the leave year, pro rata for part timers, starters and leavers
' Full time = 28 days including bank holidays. Rounded UP to the next half day.
' Change the two dates every April!          HR - Alison B.

Const FULL_DAYS = 28
Const YR_START = #4/1/2026#
Const YR_END = #3/31/2027#

Sub HolidayAllowance()
    Dim ws As Worksheet
    Dim r As Long

    Set ws = Worksheets("Staff")
    ws.Range("A2").Value = "Leave year " & Format(YR_START, "d mmm yyyy") & " to " & Format(YR_END, "d mmm yyyy")

    r = 5
    Do Until ws.Cells(r, 2).Value = ""
        With ws.Cells(r, 7)
            .Font.ColorIndex = xlAutomatic
            .Offset(0, 2).Font.ColorIndex = xlAutomatic
            If IsDate(ws.Cells(r, 3).Value) Then
                .Value = ProRataDays(ws.Cells(r, 3).Value, ws.Cells(r, 4).Value, ws.Cells(r, 5).Value)
                .Offset(0, 2).Value = .Value + ws.Cells(r, 6).Value - ws.Cells(r, 8).Value
                If .Offset(0, 2).Value < 0 Then .Offset(0, 2).Font.Color = vbRed
            Else
                .Value = "start date?"
                .Font.Color = vbRed
                .Offset(0, 2).ClearContents
            End If
        End With
        r = r + 1
    Loop
    ws.Range("F5:I" & r - 1).NumberFormat = "0.0"
End Sub

Function ProRataDays(dtStart As Date, vLeave As Variant, dblPerWeek As Double) As Double
    Dim dtFrom As Date, dtTo As Date
    Dim dblDays As Double

    dtFrom = YR_START
    If dtStart > dtFrom Then dtFrom = dtStart
    dtTo = YR_END
    If IsDate(vLeave) Then
        If vLeave < dtTo Then dtTo = vLeave
    End If
    If dtTo < dtFrom Then Exit Function          'left before this year / starts next year

    dblDays = FULL_DAYS * dblPerWeek / 5
    dblDays = dblDays * (dtTo - dtFrom + 1) / (YR_END - YR_START + 1)
    ProRataDays = RoundUpHalf(dblDays)
End Function

Function RoundUpHalf(x As Double) As Double
    RoundUpHalf = -Int(-x * 2) / 2
End Function
