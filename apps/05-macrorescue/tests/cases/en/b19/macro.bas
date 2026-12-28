Sub Fire_Register()
' everybody who has been on site once each, by company
    Dim i As Integer, lr As Integer
    Sheets("Visitors").Select
    Range("B3:D" & Range("B65536").End(xlUp).Row).Select
    Selection.Copy
    Sheets("Register").Select
    Cells.Clear
    Range("A1").Select
    Selection.PasteSpecial Paste:=xlPasteValues
    Application.CutCopyMode = False
    lr = Range("A65536").End(xlUp).Row
    For i = 2 To lr
        Cells(i, 1).Value = StrConv(Application.Trim(Cells(i, 1).Value), vbProperCase)
        Cells(i, 2).Value = Application.Trim(Cells(i, 2).Value)
        Cells(i, 3).Value = UCase(Replace(Cells(i, 3).Value, " ", ""))
    Next i
    Range("A1:C" & lr).RemoveDuplicates Columns:=Array(1, 2), Header:=xlYes
    Range("A1:C" & lr).Sort Key1:=Range("B1"), Order1:=xlAscending, _
        Key2:=Range("A1"), Order2:=xlAscending, Header:=xlYes
    Range("A1:C1").Font.Bold = True
    Range("A1:C1").Interior.ThemeColor = xlThemeColorDark1
    Range("A1:C1").Interior.TintAndShade = -0.149998474074526
    Columns("A:C").EntireColumn.AutoFit
End Sub
