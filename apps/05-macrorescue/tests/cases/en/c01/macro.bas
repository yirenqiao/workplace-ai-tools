Sub MOTdue()
' Kev 14/2/11 - run every monday first thing
' red = run out   yellow = 4 weeks or less, ring them
Sheets("MOTs").Select
Range("E2").Select
Do Until ActiveCell.Offset(0, -4) = ""
    If ActiveCell = "" Then
        'not had one yet, first is at 3 yrs
        ActiveCell.Offset(0, 1) = DateAdd("yyyy", 3, ActiveCell.Offset(0, -1))
    Else
        ActiveCell.Offset(0, 1) = DateAdd("yyyy", 1, ActiveCell)
    End If
    dleft = ActiveCell.Offset(0, 1) - Date
    ActiveCell.Offset(0, 2) = dleft
    If dleft < 0 Then ActiveCell.Offset(0, 1).Interior.ColorIndex = 3: n = n + 1
    If dleft >= 0 And dleft <= 28 Then ActiveCell.Offset(0, 1).Interior.ColorIndex = 6
    ActiveCell.Offset(1, 0).Select
Loop
Range("A1").Select
MsgBox n & " have run out"
End Sub
