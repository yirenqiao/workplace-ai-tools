Sub Split_Locations()
'
' Split_Locations Macro
' Macro recorded 14/05/2009 by D Pargeter
'
' Keyboard Shortcut: Ctrl+l
'
    Columns("D:E").Select
    Selection.Insert Shift:=xlToRight
    Range("C5").Select
    Range(Selection, Selection.End(xlDown)).Select
    Selection.TextToColumns Destination:=Range("C5"), DataType:=xlDelimited, _
        TextQualifier:=xlDoubleQuote, ConsecutiveDelimiter:=False, Tab:=False, _
        Semicolon:=False, Comma:=False, Space:=False, Other:=True, OtherChar:= _
        "-", FieldInfo:=Array(Array(1, 1), Array(2, 2), Array(3, 1)), _
        TrailingMinusNumbers:=True
    Range("C4").Select
    ActiveCell.FormulaR1C1 = "Aisle"
    Range("D4").Select
    ActiveCell.FormulaR1C1 = "Bay"
    Range("E4").Select
    ActiveCell.FormulaR1C1 = "Level"
    Range("C4:E4").Select
    With Selection.Interior
        .ColorIndex = 15
        .Pattern = xlSolid
    End With
    Columns("C:E").Select
    Selection.HorizontalAlignment = xlCenter
    Columns("C:E").EntireColumn.AutoFit
    Range("A5").Select
End Sub
