Option Explicit

' Cutting list for box section - works out which pieces come out of which bar
' Longest first, every piece goes in the first bar that has room for it
' M Devlin, fab shop, April 2011

Dim lngCut() As Long        'one entry per piece
Dim strCut() As String
Dim lngCount As Long
Dim lngUsed() As Long       'mm used up in each bar, saw cuts included
Dim strBar() As String
Dim lngBars As Long

Sub CuttingList()
    Dim lngStock As Long, lngSaw As Long
    lngCount = 0
    lngBars = 0
    lngStock = Worksheets("Cut List").Range("B2").Value
    lngSaw = Worksheets("Cut List").Range("B3").Value
    Call ReadPieces(lngStock)
    If lngCount = 0 Then
        MsgBox "Nothing to cut!", vbExclamation
        Exit Sub
    End If
    Call SortPieces
    Call FillBars(lngStock, lngSaw)
    Call WriteBars(lngStock)
    Worksheets("Bars").Select
    Range("A1").Select
    MsgBox lngCount & " pieces out of " & lngBars & " bars", vbInformation, "Cutting list"
End Sub

Sub ReadPieces(lngMax As Long)
    Dim r As Long, i As Long, lngLen As Long
    With Worksheets("Cut List")
        r = 6
        'a single blank line between two jobs is all right, two is the end
        Do While .Cells(r, 1).Value <> "" Or .Cells(r + 1, 1).Value <> ""
            lngLen = Val(.Cells(r, 3).Value)
            .Cells(r, 5).ClearContents
            .Cells(r, 3).Font.ColorIndex = xlAutomatic
            If lngLen > lngMax Then
                .Cells(r, 5).Value = "TOO LONG"
                .Cells(r, 3).Font.Color = vbRed
            ElseIf lngLen > 0 Then
                For i = 1 To Val(.Cells(r, 4).Value)
                    lngCount = lngCount + 1
                    ReDim Preserve lngCut(1 To lngCount)
                    ReDim Preserve strCut(1 To lngCount)
                    lngCut(lngCount) = lngLen
                    strCut(lngCount) = Trim(.Cells(r, 1).Value) & " " & LCase(Trim(.Cells(r, 2).Value))
                Next i
            End If
            r = r + 1
        Loop
    End With
End Sub

Sub SortPieces()
    Dim i As Long, j As Long, lngKeep As Long, strKeep As String
    For i = 2 To lngCount
        lngKeep = lngCut(i)
        strKeep = strCut(i)
        j = i - 1
        Do While j >= 1
            If lngCut(j) >= lngKeep Then Exit Do
            lngCut(j + 1) = lngCut(j)
            strCut(j + 1) = strCut(j)
            j = j - 1
        Loop
        lngCut(j + 1) = lngKeep
        strCut(j + 1) = strKeep
    Next i
End Sub

Sub FillBars(lngStock As Long, lngSaw As Long)
    Dim i As Long, b As Long
    For i = 1 To lngCount
        For b = 1 To lngBars
            If lngUsed(b) + lngCut(i) <= lngStock Then Exit For
        Next b
        If b > lngBars Then         'did not fit anywhere, start another one
            lngBars = b
            ReDim Preserve lngUsed(1 To lngBars)
            ReDim Preserve strBar(1 To lngBars)
            lngUsed(b) = 0
            strBar(b) = ""
        End If
        lngUsed(b) = lngUsed(b) + lngCut(i) + lngSaw
        If strBar(b) <> "" Then strBar(b) = strBar(b) & "  +  "
        strBar(b) = strBar(b) & lngCut(i) & " (" & strCut(i) & ")"
    Next i
End Sub

Sub WriteBars(lngStock As Long)
    Dim b As Long, lngOff As Long
    With Worksheets("Bars")
        .Range("A4:E" & .Rows.Count).Clear
        For b = 1 To lngBars
            lngOff = lngStock - lngUsed(b)
            If lngOff < 0 Then lngOff = 0           'the last saw cut was in thin air
            .Cells(b + 3, 1).Value = b
            .Cells(b + 3, 2).Value = strBar(b)
            .Cells(b + 3, 3).Value = lngStock - lngOff
            .Cells(b + 3, 4).Value = lngOff
            .Cells(b + 3, 5).Value = IIf(lngOff >= 500, "Rack", "Scrap")
        Next b
        .Range("B4:B" & lngBars + 3).WrapText = True
        .Range("A4:E" & lngBars + 3).VerticalAlignment = xlTop
        .Range("C4:D" & lngBars + 3).NumberFormat = "#,##0"
        .Range("A4:E" & lngBars + 3).Borders.LineStyle = xlContinuous
        .Cells(lngBars + 5, 2).Value = "Offcuts in % of the steel"
        .Cells(lngBars + 5, 4).Formula = "=SUM(D4:D" & lngBars + 3 & ")/(" & lngBars & "*" & lngStock & ")"
        .Cells(lngBars + 5, 4).NumberFormat = "0.0%"
    End With
End Sub
