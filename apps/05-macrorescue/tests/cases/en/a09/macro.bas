Sub Reorder_List()

'Lists everything that has dropped below the minimum
'and works out how many to order (whole packs)
'
'Stores - G. Whittle

Dim wsStock As Worksheet
Dim wsOrd As Worksheet
Dim r As Long, n As Long
Dim qty As Long, pack As Long, avail As Long

On Error GoTo problem
Application.ScreenUpdating = False

Set wsStock = Sheets("Stock")
Set wsOrd = Sheets("Reorder")
wsOrd.Cells.ClearContents
wsOrd.Cells.Borders.LineStyle = xlNone
wsOrd.Cells.Interior.Pattern = xlNone

wsOrd.Range("A1:G1").Value = Array("Supplier", "Code", "Description", "In stock", "Order qty", "Unit cost", "Value")
n = 1

For r = 2 To wsStock.UsedRange.Rows.Count
    If wsStock.Cells(r, 1).Value = "" Or UCase(wsStock.Cells(r, 11).Value) = "Y" Then GoTo nextline

    avail = Val(wsStock.Cells(r, 5).Value) + Val(wsStock.Cells(r, 6).Value)
    If avail >= wsStock.Cells(r, 7).Value Then GoTo nextline

    pack = Val(wsStock.Cells(r, 9).Value)
    If pack < 1 Then pack = 1
    qty = Application.WorksheetFunction.Ceiling(wsStock.Cells(r, 8).Value - avail, pack)

    n = n + 1
    wsOrd.Cells(n, 1).Value = wsStock.Cells(r, 3).Value
    wsOrd.Cells(n, 2).Value = wsStock.Cells(r, 1).Value
    wsOrd.Cells(n, 3).Value = wsStock.Cells(r, 2).Value
    wsOrd.Cells(n, 4).Value = Val(wsStock.Cells(r, 5).Value)
    wsOrd.Cells(n, 5).Value = qty
    wsOrd.Cells(n, 6).Value = wsStock.Cells(r, 10).Value
    If wsOrd.Cells(n, 4).Value <= 0 Then wsOrd.Range("A" & n & ":G" & n).Interior.Color = RGB(255, 199, 206)
nextline:
Next r

If n = 1 Then
    MsgBox "Nothing to order today"
    Exit Sub
End If

wsOrd.Range("G2:G" & n).FormulaR1C1 = "=RC[-2]*RC[-1]"
wsOrd.Range("A1:G" & n).Sort Key1:=wsOrd.Range("A1"), Order1:=xlAscending, _
    Key2:=wsOrd.Range("B1"), Order2:=xlAscending, Header:=xlYes
wsOrd.Range("A1").CurrentRegion.Borders.LineStyle = xlContinuous
wsOrd.Range("F2:G" & n + 1).NumberFormat = "#,##0.00"
wsOrd.Range("F" & n + 1).Value = "Total"
wsOrd.Range("G" & n + 1).Formula = "=SUM(G2:G" & n & ")"
wsOrd.Activate
MsgBox n - 1 & " items to order"
Exit Sub

problem:
MsgBox "Error " & Err.Number & " in row " & r & ": " & Err.Description
End Sub
