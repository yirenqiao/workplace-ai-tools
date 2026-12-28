Option Explicit

' Splits the till export into one sheet per branch and fills the Index sheet
' Tom H. 2019
' 2022 - index with totals and a check against the export

Public wsData As Worksheet
Public lastRow As Long

Sub SplitByBranch()
    Dim arrB() As String
    Dim i As Integer
    Dim diff As Double

    Set wsData = ThisWorkbook.Sheets("Transactions")
    lastRow = wsData.Range("A" & wsData.Rows.Count).End(xlUp).Row

    If MsgBox("Split " & lastRow - 3 & " lines into branch sheets?", vbYesNo + vbQuestion, "Branch split") = vbNo Then Exit Sub

    Application.ScreenUpdating = False
    Application.DisplayAlerts = False

    Call TidyBranchNames
    arrB = GetBranches()
    ThisWorkbook.Sheets("Index").Range("A4:E60").Clear
    For i = LBound(arrB) To UBound(arrB)
        Call MakeBranchSheet(arrB(i))
        Call AddToIndex(arrB(i), i + 4)
    Next i
    diff = CheckTotals(UBound(arrB) + 5)

    Application.DisplayAlerts = True
    Application.ScreenUpdating = True
    ThisWorkbook.Sheets("Index").Activate
    If diff <> 0 Then
        MsgBox Format(diff, "#,##0.00") & " is not on any branch sheet - look for lines without a branch", vbExclamation, "Branch split"
    End If
End Sub

Sub TidyBranchNames()
    Dim c As Range
    For Each c In wsData.Range("B4:B" & lastRow)
        If c.Value <> "" Then c.Value = Application.Proper(Application.Trim(c.Value))
    Next c
End Sub

Function GetBranches() As String()
    Dim arr() As String
    Dim r As Long, n As Integer

    ' helper list in column K, sorted, blanks end up at the bottom
    wsData.Range("B3:B" & lastRow).Copy Destination:=wsData.Range("K3")
    wsData.Range("K3:K" & lastRow).RemoveDuplicates Columns:=1, Header:=xlYes
    wsData.Range("K3:K" & lastRow).Sort Key1:=wsData.Range("K3"), Order1:=xlAscending, Header:=xlYes
    r = 4
    Do While wsData.Cells(r, "K").Value <> ""
        ReDim Preserve arr(n)
        arr(n) = wsData.Cells(r, "K").Value
        n = n + 1
        r = r + 1
    Loop
    wsData.Columns("K").Delete
    GetBranches = arr
End Function

Sub MakeBranchSheet(br As String)
    Dim wsNew As Worksheet
    Dim t As Long

    On Error Resume Next
    ThisWorkbook.Sheets(br).Delete          ' from last month
    On Error GoTo 0

    Set wsNew = ThisWorkbook.Sheets.Add(After:=ThisWorkbook.Sheets(ThisWorkbook.Sheets.Count))
    wsNew.Name = br
    wsNew.Range("A1").Value = br & " - " & wsData.Range("A1").Value
    wsNew.Range("A1").Font.Bold = True
    wsNew.Range("A1").Font.Size = 12

    wsData.Range("A3:G" & lastRow).AutoFilter Field:=2, Criteria1:=br
    wsData.Range("A3:G" & lastRow).SpecialCells(xlCellTypeVisible).Copy Destination:=wsNew.Range("A3")
    wsData.AutoFilterMode = False

    t = wsNew.Cells(wsNew.Rows.Count, 1).End(xlUp).Row + 1
    wsNew.Cells(t, 4).Value = "Total " & br
    wsNew.Range("E" & t & ":G" & t).FormulaR1C1 = "=SUM(R4C:R[-1]C)"
    With wsNew.Range("A" & t & ":G" & t)
        .Font.Bold = True
        .Interior.Color = RGB(242, 242, 242)
        .Borders(xlEdgeTop).LineStyle = xlContinuous
    End With
    wsNew.Range("E" & t & ":G" & t).NumberFormat = "#,##0.00"
    wsNew.Columns("A:G").AutoFit
End Sub

Sub AddToIndex(br As String, r As Long)
    Dim t As Long
    t = ThisWorkbook.Sheets(br).Cells(Rows.Count, 7).End(xlUp).Row
    With ThisWorkbook.Sheets("Index")
        .Cells(r, 1).Value = br
        .Cells(r, 2).Value = t - 4                      ' number of lines
        .Cells(r, 3).Formula = "='" & br & "'!E" & t
        .Cells(r, 4).Formula = "='" & br & "'!F" & t
        .Cells(r, 5).Formula = "='" & br & "'!G" & t
    End With
End Sub

Function CheckTotals(r As Long) As Double
    With ThisWorkbook.Sheets("Index")
        .Cells(r, 1).Value = "All branches"
        .Range("B" & r & ":E" & r).FormulaR1C1 = "=SUM(R4C:R[-1]C)"
        .Range("A" & r & ":E" & r).Font.Bold = True
        .Cells(r + 1, 1).Value = "Export"
        .Cells(r + 1, 5).Formula = "=SUM(Transactions!G4:G" & lastRow & ")"
        .Cells(r + 2, 1).Value = "Difference"
        .Cells(r + 2, 5).Formula = "=ROUND(E" & r + 1 & "-E" & r & ",2)"
        .Range("C4:E" & r + 2).NumberFormat = "#,##0.00"
        CheckTotals = .Cells(r + 2, 5).Value
        If CheckTotals <> 0 Then .Cells(r + 2, 5).Interior.ColorIndex = 6
    End With
End Function
