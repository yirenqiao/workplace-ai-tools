Sub Tidy_Nominal()
    'nominal activity straight out of the accounts package
    'takes out the total lines + blank lines and puts the code and name on every line
    Dim i As Long, lr As Long
    lr = Cells(Rows.Count, "D").End(xlUp).Row
    For i = lr To 5 Step -1
        If Left(Trim(Cells(i, 4).Value), 5) = "Total" Or Application.CountA(Rows(i)) = 0 Then
            Rows(i).Delete
        End If
    Next i
    lr = Cells(Rows.Count, "D").End(xlUp).Row
    Range("A5:B" & lr).SpecialCells(xlCellTypeBlanks).FormulaR1C1 = "=R[-1]C"
    Range("A5:B" & lr).Value = Range("A5:B" & lr).Value
    Range("A5:A" & lr).NumberFormat = "0000"
    Range("G4").Value = "Net"
    Range("G5:G" & lr).FormulaR1C1 = "=RC[-2]-RC[-1]"
    Range("G5:G" & lr).NumberFormat = "#,##0.00;[Red]-#,##0.00"
    Range("A4:G4").Font.Bold = True
    Range("A4:G4").Interior.Color = RGB(217, 217, 217)
    Range("A4:G" & lr).AutoFilter
End Sub
