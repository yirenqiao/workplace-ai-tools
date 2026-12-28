Sub PrintRunSheets()
' one sheet per van, 2 copies (driver + gatehouse)
    Dim vRun As Variant
    Dim lr As Long
    Worksheets("Drops").Activate
    lr = Cells(Rows.Count, "B").End(xlUp).Row
    With ActiveSheet.PageSetup
        .PrintTitleRows = "$1:$4"
        .Orientation = xlLandscape
        .CenterFooter = "Page &P of &N"
    End With
    For Each vRun In Array("North", "Moors", "Coast", "City")
        If Application.WorksheetFunction.CountIf(Range("A5:A" & lr), vRun) > 0 Then
            Range("A4:G" & lr).AutoFilter Field:=1, Criteria1:=vRun
            Range("B2").Value = vRun & " run - " & Format(Date + 1, "dddd d mmmm")
            ActiveSheet.PrintOut Copies:=2, Collate:=True
        End If
    Next vRun
    ActiveSheet.AutoFilterMode = False
    Range("B2").ClearContents
End Sub
