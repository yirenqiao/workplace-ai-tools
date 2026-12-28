Sub arrears()
Dim r, lastrow
Dim rent, start, n, mthly

Set ws = Sheets("Tenancies")
ws.Activate
lastrow = Range("A65536").End(xlUp).Row

For r = 2 To lastrow
    If Cells(r, 1) <> "" And IsDate(Cells(r, 7)) Then
        rent = Cells(r, 5)
        start = Cells(r, 7)
        If LCase(Trim(Cells(r, 6))) = "pw" Then
            n = Int((Date - start) / 7) + 1
            mthly = rent * 52 / 12
        Else
            n = DateDiff("m", start, Date) + 1
            If Day(Date) < Day(start) Then n = n - 1
            mthly = rent
        End If
        Cells(r, 9) = n * rent - Cells(r, 8)
        Cells(r, 10) = Round(Cells(r, 9) / mthly, 1)
    Else
        Range(Cells(r, 9), Cells(r, 10)).ClearContents
    End If
Next r

'get rid of last months sheet if there is one
Application.DisplayAlerts = False
On Error Resume Next
Sheets("Arrears").Delete
On Error GoTo 0
Application.DisplayAlerts = True

Set ws2 = Sheets.Add(After:=Sheets(Sheets.Count))
ws2.Name = "Arrears"

'only the ones that owe us something
ws.Range("A1:J" & lastrow).AutoFilter Field:=9, Criteria1:=">0"
ws.Range("A1:J" & lastrow).SpecialCells(xlCellTypeVisible).Copy ws2.Range("A1")
ws.AutoFilterMode = False

ws2.Range("A1").CurrentRegion.Sort Key1:=ws2.Range("I1"), Order1:=xlDescending, Header:=xlYes
ws2.Range("K1") = "Action"
ws2.Range("K1").Font.Bold = True
For r = 2 To ws2.Range("A65536").End(xlUp).Row
    Select Case ws2.Cells(r, 10)
        Case Is >= 2
            ws2.Cells(r, 11) = "Section 8 notice"
            ws2.Cells(r, 11).Font.Color = vbRed
        Case Is >= 1
            ws2.Cells(r, 11) = "Letter 2 + ring guarantor"
        Case Is >= 0.5
            ws2.Cells(r, 11) = "Letter 1"
        Case Else
            ws2.Cells(r, 11) = "Phone"
    End Select
Next r
ws2.Columns("A:K").AutoFit
End Sub
