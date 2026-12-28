Sub NewRotaWeek()
'Copies the Blank rota for a new week, puts in the dates and takes over the fixed days off
    Dim wc As Date
    Dim i As Integer

    wc = DateValue(InputBox("Week commencing (dd/mm/yyyy)?", "New rota"))
    If Weekday(wc, vbMonday) <> 1 Then
        MsgBox Format(wc, "d mmmm yyyy") & " is a " & Format(wc, "dddd") & ", it has to be a Monday"
        Exit Sub
    End If

    Sheets("Blank").Copy Before:=Sheets(1)
    With ActiveSheet
        .Name = "WC " & Format(wc, "dd-mm-yy")
        .Range("A1") = "Kitchen rota - week commencing " & Format(wc, "d mmmm yyyy")
        For i = 0 To 6
            .Cells(3, i + 2) = wc + i
            .Cells(3, i + 2).NumberFormat = "ddd dd/mm"
        Next i
        .Range("B4:H15").SpecialCells(xlCellTypeBlanks).Interior.Color = RGB(255, 242, 204)
        .Range("J1") = "Week " & Application.WorksheetFunction.WeekNum(wc, 2)
    End With
End Sub
