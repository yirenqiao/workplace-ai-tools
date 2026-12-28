Sub MOTcheck()
'Karen Feb 2009  red = run out, orange = due in the next 30 days
Sheets("Vehicles").Select
Range("A2").Select
Do While ActiveCell.Value <> ""
    If ActiveCell.Offset(0, 4).Value = "" Then
        ActiveCell.Offset(0, 5).Value = "NO DATE"
    ElseIf ActiveCell.Offset(0, 4).Value < Date Then
        Range(ActiveCell, ActiveCell.Offset(0, 5)).Interior.ColorIndex = 3
        ActiveCell.Offset(0, 5).Value = "RUN OUT"
    ElseIf ActiveCell.Offset(0, 4).Value <= Date + 30 Then
        Range(ActiveCell, ActiveCell.Offset(0, 5)).Interior.ColorIndex = 45
        ActiveCell.Offset(0, 5).Value = ActiveCell.Offset(0, 4).Value - Date & " days"
    Else
        Range(ActiveCell, ActiveCell.Offset(0, 5)).Interior.ColorIndex = xlNone
        ActiveCell.Offset(0, 5).Value = "ok"
    End If
    ActiveCell.Offset(1, 0).Select
Loop
Range("A1").Select
End Sub
