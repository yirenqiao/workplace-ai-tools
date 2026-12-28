' Trade Club members - tidy up the list   (written by: ?)
Sub TidyMembers()
    Dim i As Integer
    Dim tel As String
    Range("A1").Select
    lastrow = Cells(Rows.Count, 1).End(xlUp).Row
    For i = 2 To lastrow
        'names with capitals and single spaces
        Cells(i, 2) = StrConv(Application.WorksheetFunction.Trim(Cells(i, 2)), vbProperCase)
        'postcode: capitals, one space before the last three
        pc = UCase(Replace(Cells(i, 3), " ", ""))
        Cells(i, 3) = Left(pc, Len(pc) - 3) & " " & Right(pc, 3)
        'phone: digits only (the label printer needs it that way)
        tel = Replace(Replace(Cells(i, 4), " ", ""), "(", "")
        tel = Replace(Replace(tel, ")", ""), "+44", "0")
        If Len(tel) = 10 And Left(tel, 1) <> "0" Then tel = "0" & tel
        Cells(i, 4).NumberFormat = "@"
        Cells(i, 4) = tel
        'years since joining
        Cells(i, 6) = DateDiff("yyyy", Cells(i, 5), Date)
        If Cells(i, 6) >= 10 Then Cells(i, 7) = "Gold" Else Cells(i, 7) = "Standard"
        Cells(i, 5) = Format(Cells(i, 5), "dd/mm/yyyy")
    Next
    Range("A1:G" & lastrow).Borders.LineStyle = xlContinuous
    Columns("A:G").AutoFit
    MsgBox lastrw - 1 & " members tidied"
End Sub

Private Sub OldVersion()
    'Cells(1, 1) = "Member no."
    'Cells(1, 2) = "Name"
    'Range("A1:G1").Interior.Color = 65535
    Cells(1, 8) = ""
End Sub
