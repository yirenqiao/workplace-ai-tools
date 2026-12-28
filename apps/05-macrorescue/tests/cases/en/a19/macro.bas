Option Explicit
Option Base 1

' FIFO costing of coffee issues: oldest delivery is used up first
' Writes cost + batches next to every issue and what is left next to the deliveries
' Ewan / roastery accounts

Sub FifoCost()
    Dim wsR As Worksheet, wsI As Worksheet
    Dim rec As Variant, iss As Variant
    Dim used() As Double
    Dim i As Long, j As Long, lastR As Long, lastI As Long
    Dim need As Double, take As Double, cost As Double
    Dim txt As String

    Set wsR = Sheets("Deliveries")
    Set wsI = Sheets("Issues")
    lastR = wsR.Cells(wsR.Rows.Count, 1).End(xlUp).Row
    lastI = wsI.Cells(wsI.Rows.Count, 1).End(xlUp).Row

    ' they are not always typed in the right order
    wsR.Range("A3:F" & lastR).Sort Key1:=wsR.Range("A3"), Order1:=xlAscending, Header:=xlYes

    rec = wsR.Range("A4:D" & lastR).Value
    iss = wsI.Range("A4:D" & lastI).Value
    ReDim used(UBound(rec, 1))
    wsI.Range("E4:F" & lastI).ClearContents
    wsI.Range("A4:F" & lastI).Interior.ColorIndex = xlNone

    j = 1
    For i = 1 To UBound(iss, 1)
        need = iss(i, 4)
        cost = 0
        txt = ""
        Do While need > 0 And j <= UBound(rec, 1)
            take = Application.WorksheetFunction.Min(need, rec(j, 3) - used(j))
            If take > 0 Then
                used(j) = used(j) + take
                need = need - take
                cost = cost + take * rec(j, 4)
                If txt <> "" Then txt = txt & " + "
                txt = txt & take & " x " & rec(j, 2)
            End If
            If used(j) >= rec(j, 3) Then j = j + 1
        Loop
        If txt <> "" Then
            wsI.Cells(i + 3, 5).Value = Application.WorksheetFunction.Round(cost, 2)
            wsI.Cells(i + 3, 6).Value = txt
        End If
        If need > 0 Then
            wsI.Cells(i + 3, 6).Value = txt & " SHORT " & need
            wsI.Range("A" & i + 3 & ":F" & i + 3).Interior.ColorIndex = 6
        End If
    Next i

    For i = LBound(used) To UBound(used)
        wsR.Cells(i + 3, 5).Value = rec(i, 3) - used(i)
        wsR.Cells(i + 3, 6).Formula = "=E" & i + 3 & "*D" & i + 3
    Next i
    wsR.Range("H3").Value = "Stock value"
    wsR.Range("H4").Formula = "=SUM(F4:F" & lastR & ")"
    wsR.Range("H4").NumberFormat = "£#,##0.00"
End Sub
