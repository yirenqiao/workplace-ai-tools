Sub CheckTemps()
Dim c As Range
Dim bad As Integer
For Each c In Range("C5:G" & Range("A65536").End(xlUp).Row)
    c.Interior.ColorIndex = xlNone
    c.Font.Bold = False
    If c.Value = "" Then
        c.Interior.ColorIndex = 36          'nobody took it
    ElseIf Not IsNumeric(c.Value) Then
        'off / defrosting - leave
    ElseIf c.Column <= 5 And c.Value > 8 Then       'fridges, 8 is the legal limit
        c.Interior.ColorIndex = 3
        c.Font.Bold = True
        bad = bad + 1
    ElseIf c.Column >= 6 And c.Value > -18 Then     'freezers
        c.Interior.ColorIndex = 8
        c.Font.Bold = True
        bad = bad + 1
    End If
Next c
Range("J2").Value = bad
Range("J3").Value = Date
End Sub
