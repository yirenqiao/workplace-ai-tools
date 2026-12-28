Sub NumberJobs()
    Dim n
    n = InputBox("What was the last job number used?", "Job numbers")
    If n = "" Then Exit Sub
    Range("B5").Select
    Do While ActiveCell.Value <> ""
        If ActiveCell.Offset(0, -1).Value = "" Then
            n = n + 1
            ActiveCell.Offset(0, -1).Value = "J" & Format(n, "00000")
            ActiveCell.Offset(0, -1).Font.Color = vbBlue
            ActiveCell.Offset(0, 4).Value = Date
        End If
        ActiveCell.Offset(1, 0).Select
    Loop
    Range("A2").Value = "Last number used: J" & Format(n, "00000")
    Range("A2").Select
End Sub
