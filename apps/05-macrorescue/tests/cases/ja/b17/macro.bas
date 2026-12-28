Sub shiharaibi()
    Dim i As Long
    Worksheets("仕入").Activate
    For i = 3 To Range("A3").End(xlDown).Row
        Call keisan(i)
    Next i
End Sub

Private Sub keisan(ByVal r As Long)
    Dim hiduke As Date, sime As Variant
    hiduke = Cells(r, 2).Value
    sime = Cells(r, 4).Value
    If sime = "末" Then
        Cells(r, 5).Value = WorksheetFunction.EoMonth(hiduke, 0)
        Cells(r, 6).Value = WorksheetFunction.EoMonth(hiduke, 1)
    ElseIf Day(hiduke) <= sime Then
        Cells(r, 5).Value = DateSerial(Year(hiduke), Month(hiduke), sime)
        Cells(r, 6).Value = DateAdd("m", 1, Cells(r, 5).Value)
    Else
        Cells(r, 5).Value = DateSerial(Year(hiduke), Month(hiduke) + 1, sime)
        Cells(r, 6).Value = DateAdd("m", 1, Cells(r, 5).Value)
    End If
    If Cells(r, 3).Value = "やまびこ運輸" Then Cells(r, 6).Value = Cells(r, 6).Value - 3    '運賃は3日前
End Sub
