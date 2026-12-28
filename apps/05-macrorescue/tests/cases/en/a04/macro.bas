Option Explicit

' Monthly commission sheet - Dan, sales office
' April 2019: new bands - first 5,000 at 2%, next 10,000 at 3.5%, rest at 5%
' cancelled orders don't count

Sub CommissionByRep()
    Dim dict As Object
    Dim key As Variant
    Dim wsIn As Worksheet, wsOut As Worksheet
    Dim i As Long, r As Long, lastRow As Long
    Dim rep As String

    Set dict = CreateObject("Scripting.Dictionary")
    dict.CompareMode = vbTextCompare
    Set wsIn = Sheets("Orders")
    Set wsOut = Sheets("Commission")

    lastRow = wsIn.Cells(wsIn.Rows.Count, "B").End(xlUp).Row
    For i = 2 To lastRow
        rep = Trim(wsIn.Cells(i, 4).Value)
        If rep <> "" And UCase(Trim(wsIn.Cells(i, 6).Value)) <> "CANCELLED" Then
            dict(rep) = dict(rep) + CDbl(wsIn.Cells(i, 5).Value)
        End If
    Next i

    ' clear last month
    wsOut.Range("A4:D100").Clear

    r = 4
    For Each key In dict.Keys
        wsOut.Cells(r, 1).Value = key
        wsOut.Cells(r, 2).Value = Round(dict(key), 2)
        wsOut.Cells(r, 3).Value = Commission(dict(key))
        wsOut.Cells(r, 4).Formula = "=IF(B" & r & "=0,0,C" & r & "/B" & r & ")"
        r = r + 1
    Next key

    wsOut.Range("A4:D" & r - 1).Sort Key1:=wsOut.Range("B4"), Order1:=xlDescending, Header:=xlNo

    With wsOut
        .Range("A" & r).Value = "Total"
        .Range("B" & r).Formula = "=SUM(B4:B" & r - 1 & ")"
        .Range("C" & r).Formula = "=SUM(C4:C" & r - 1 & ")"
        .Range("A" & r & ":D" & r).Font.Bold = True
        .Range("B4:C" & r).NumberFormat = "#,##0.00"
        .Range("D4:D" & r).NumberFormat = "0.00%"
        .Range("A2").Value = "Printed " & Format(Date, "dd/mm/yyyy")
        .Activate
    End With
End Sub

Function Commission(ByVal sales As Double) As Double
    Select Case sales
        Case Is <= 0
            Commission = 0
        Case Is <= 5000
            Commission = sales * 0.02
        Case Is <= 15000
            Commission = 100 + (sales - 5000) * 0.035
        Case Else
            Commission = 100 + 350 + (sales - 15000) * 0.05
    End Select
    Commission = Round(Commission, 2)
End Function
