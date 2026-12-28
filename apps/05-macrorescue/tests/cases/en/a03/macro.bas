Sub tidy_postcodes()
' sue - puts the gap in the postcodes + capitals, names in proper case
' red = not a proper postcode, look it up
Dim c As Range
Dim pc As String
Dim bad As Integer

For Each c In Range("F2:F" & Cells(Rows.Count, 1).End(xlUp).Row)
    pc = UCase(Replace(c.Value, " ", ""))
    If Len(pc) >= 5 And Len(pc) <= 7 Then
        c.Value = Left(pc, Len(pc) - 3) & " " & Right(pc, 3)
    ElseIf pc <> "" Then
        c.Interior.ColorIndex = 3
        bad = bad + 1
    End If
    c.Offset(0, -4).Value = StrConv(Trim(c.Offset(0, -4).Value), vbProperCase)
Next c
MsgBox bad & " postcodes to check"
End Sub
