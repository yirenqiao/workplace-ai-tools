Option Explicit

Sub 商品別月別集計()
    Dim src As Variant, out() As Variant
    Dim shohin As String
    Dim n As Integer, m As Integer, k As Integer, j As Integer
    Dim i As Long
    Dim ws As Worksheet

    Set ws = Worksheets("月別表")
    src = Worksheets("売上データ").UsedRange.Value
    ReDim out(1 To 50, 1 To 14)

    For i = 2 To UBound(src, 1)
        shohin = Trim(src(i, 3))
        If shohin = "" Then GoTo skip
        If Not IsNumeric(src(i, 5)) Then GoTo skip
        '商品が何番目か探す
        k = 0
        For j = 1 To n
            If out(j, 1) = shohin Then k = j: Exit For
        Next j
        If k = 0 Then
            n = n + 1
            k = n
            out(k, 1) = shohin
        End If
        '4月始まり
        m = Month(src(i, 1))
        m = IIf(m >= 4, m - 3, m + 9)
        out(k, m + 1) = out(k, m + 1) + CDbl(src(i, 5))
        out(k, 14) = out(k, 14) + CDbl(src(i, 5))
skip:
    Next i

    ws.Range("A3:N54").ClearContents
    ws.Range("A3:N54").Font.Bold = False
    If n = 0 Then Exit Sub
    ws.Range("A3").Resize(n, 14).Value = out
    With ws.Cells(n + 3, 1)
        .Value = "合計"
        For j = 1 To 13
            .Offset(0, j).Value = WorksheetFunction.Sum(ws.Range("A3").Offset(0, j).Resize(n, 1))
        Next j
        .Resize(1, 14).Font.Bold = True
    End With
End Sub
