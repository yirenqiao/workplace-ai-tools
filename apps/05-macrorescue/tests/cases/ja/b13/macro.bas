Sub 月別シート作成()
    Dim wsData As Worksheet, wsNew As Worksheet
    Dim tsuki As Variant, t As Variant
    Dim kensu As Long, saigo As Long, n As Long
    Dim msg As String

    Set wsData = Worksheets("出荷一覧")
    saigo = wsData.Range("A3").End(xlDown).Row
    If wsData.AutoFilterMode Then wsData.AutoFilterMode = False
    Application.ScreenUpdating = False

    For Each t In Array(10, 11, 12, 1, 2, 3)
        wsData.Range("A3:F" & saigo).AutoFilter Field:=2, Criteria1:=t
        kensu = WorksheetFunction.Subtotal(3, wsData.Range("A4:A" & saigo))
        If kensu > 0 Then
            Set wsNew = Worksheets.Add(After:=Worksheets(Worksheets.Count))
            wsNew.Name = t & "月分"
            wsData.Range("A3:F" & saigo).SpecialCells(xlCellTypeVisible).Copy
            wsNew.Range("A1").PasteSpecial Paste:=xlPasteValuesAndNumberFormats
            Application.CutCopyMode = False
            wsNew.Range("A1:F1").Font.Bold = True
            wsNew.Range("A1:F1").Borders(xlEdgeBottom).LineStyle = xlContinuous
            n = wsNew.Cells(Rows.Count, 1).End(xlUp).Row
            wsNew.Cells(n + 1, 5).Value = "計"
            wsNew.Cells(n + 1, 6).NumberFormat = "#,##0"
            wsNew.Cells(n + 1, 6).Formula = "=SUM(F2:F" & n & ")"
        End If
        msg = msg & t & "月：" & kensu & "件" & vbCrLf
    Next t

    wsData.AutoFilterMode = False
    wsData.Activate
    Application.ScreenUpdating = True
    MsgBox "振り分けました。" & vbCrLf & msg
End Sub
