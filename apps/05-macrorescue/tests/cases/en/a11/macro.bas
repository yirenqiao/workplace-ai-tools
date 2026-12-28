Sub NewPrices()
' cost x mark up, then vat. Ask Neil before changing the mark ups
Dim i, cost, sell, m
For i = 5 To Range("A" & Rows.Count).End(xlUp).Row
    cost = Cells(i, 4)
    If IsNumeric(cost) And cost <> "" Then
        Select Case Cells(i, 3)
            Case "Timber", "Sheet": m = 1.25
            Case "Paint": m = 1.4
            Case "Fixings": m = 1.75
            Case Else: m = 1.5
        End Select
        sell = Round(cost * m, 2)
        If Cells(i, 5) <> sell Then Cells(i, 5).Font.Bold = True Else Cells(i, 5).Font.Bold = False
        Cells(i, 5) = sell
        Cells(i, 6) = Round(sell * 1.2, 2)
    End If
Next
Range("F2") = Date
End Sub
