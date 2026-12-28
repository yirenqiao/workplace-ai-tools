Sub NewWeek()
    ' copies the Blank rota for the week after the last one in the book
    Dim dtWC As Date
    Dim i As Integer
    dtWC = Worksheets(Worksheets.Count).Range("B2").Value + 7
    If MsgBox("Set up the rota for week commencing " & Format(dtWC, "d mmmm yyyy") & "?", vbYesNo + vbQuestion) = vbNo Then Exit Sub
    Worksheets("Blank").Copy After:=Worksheets(Worksheets.Count)
    With ActiveSheet
        .Name = "WC " & Format(dtWC, "dd-mm-yy")
        .Range("B2").Value = dtWC
        For i = 1 To 7
            .Cells(4, i + 2).Value = WeekdayName(i, True)
            .Cells(5, i + 2).Value = dtWC + i - 1
            If Application.WorksheetFunction.CountIf(.Range("M5:M14"), CLng(dtWC + i - 1)) > 0 Then
                .Cells(4, i + 2).Value = .Cells(4, i + 2).Value & " BH"
                .Range(.Cells(4, i + 2), .Cells(20, i + 2)).Interior.ColorIndex = 40
            End If
        Next i
        .Range("M4:M14").Clear
        .Range("C6").Select
    End With
End Sub
