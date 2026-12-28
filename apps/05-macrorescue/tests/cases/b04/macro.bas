Sub BangoFuri()
    Dim n%, tuki%
    Range("B5").Select
    Do While ActiveCell.Value <> ""
        '月が変わったら1から
        If Month(ActiveCell.Value) <> tuki Then
            n = 0
            tuki = Month(ActiveCell.Value)
        End If
        n = n + 1
        ActiveCell.Offset(0, -1).Value = "N" & Format(ActiveCell.Value, "yymm") & "-" & Format(n, "000")
        ActiveCell.Offset(0, 4).Value = Format(n, "000")
        ActiveCell.Offset(1, 0).Activate
    Loop
    Range("A5").Select
End Sub
