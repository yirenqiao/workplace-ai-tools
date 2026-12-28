'売上帳を月ごとのシートに分ける
Sub 月別振分()
    Dim ws As Worksheet, wsNew As Worksheet
    Dim i As Long, gyo As Long
    Dim nm As String
    
    Application.ScreenUpdating = False
    Set ws = Worksheets("売上帳")
    For i = 2 To ws.Range("A" & Rows.Count).End(xlUp).Row
        If Not IsDate(ws.Cells(i, 1).Value) Then GoTo tsugi
        nm = Month(ws.Cells(i, 1).Value) & "月"
        If Not SheetAru(nm) Then
            Set wsNew = Worksheets.Add(After:=Worksheets(Worksheets.Count))
            wsNew.Name = nm
            ws.Range("A1:F1").Copy wsNew.Range("A1")
            wsNew.Columns("A").ColumnWidth = 12
        End If
        With Worksheets(nm)
            gyo = .Cells(.Rows.Count, 1).End(xlUp).Row + 1
            ws.Range("A" & i & ":F" & i).Copy .Range("A" & gyo)
        End With
tsugi:
    Next i
    Application.CutCopyMode = False
    ws.Activate
    Application.ScreenUpdating = True
End Sub

Function SheetAru(nm As String) As Boolean
    Dim s As Worksheet
    SheetAru = False
    For Each s In Worksheets
        If s.Name = nm Then SheetAru = True: Exit Function
    Next s
End Function
