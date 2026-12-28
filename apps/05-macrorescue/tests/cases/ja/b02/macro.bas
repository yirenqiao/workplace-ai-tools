Sub 体裁をそろえる()
    Dim sh As Worksheet, r As Range
    Dim c As Integer, m As String
    For Each sh In ActiveWorkbook.Worksheets
        If sh.Name <> "表紙" And sh.Visible = xlSheetVisible Then
            For c = 1 To sh.Cells(1, 256).End(xlToLeft).Column
                m = sh.Cells(1, c).Value
                With sh.Cells(1, c)
                    .Font.Bold = True
                    .Interior.ColorIndex = 15
                    .HorizontalAlignment = xlCenter
                End With
                Set r = sh.Range(sh.Cells(2, c), sh.Cells(sh.UsedRange.Rows.Count, c))
                If InStr(m, "金額") > 0 Or InStr(m, "単価") > 0 Then r.NumberFormat = "#,##0;""▲""#,##0"
                If Right(m, 1) = "日" Then r.NumberFormat = "yyyy/mm/dd"
            Next c
        End If
    Next sh
End Sub
