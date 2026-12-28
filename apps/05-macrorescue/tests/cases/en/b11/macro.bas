Option Explicit

Sub MissingCheques()
' Lists the gaps in the cheque numbers for the auditors
' and marks any number that has been entered twice (orange)
    Dim ws As Worksheet, wsM As Worksheet
    Dim colNos As New Collection
    Dim c As Range
    Dim lngNo As Long, lngFirst As Long, lngLast As Long
    Dim n As Long, lngOut As Long
    Dim vRow As Variant, vWhy As Variant

    Set ws = ActiveSheet
    On Error Resume Next
    Set wsM = Worksheets("Missing")
    On Error GoTo 0
    If wsM Is Nothing Then
        Set wsM = Worksheets.Add(After:=Worksheets(Worksheets.Count))
        wsM.Name = "Missing"
    End If
    wsM.Cells.Clear
    wsM.Range("A1:B1").Value = Array("Cheque no", "Remark")
    wsM.Range("A1:B1").Font.Bold = True

    lngFirst = 999999
    For Each c In ws.Range("B4", ws.Cells(ws.Rows.Count, "B").End(xlUp))
        If IsNumeric(c.Value) And Not IsEmpty(c.Value) Then     'leaves out BACS, DD
            lngNo = CLng(c.Value)
            On Error Resume Next
            colNos.Add c.Row, CStr(lngNo)
            If Err.Number <> 0 Then
                Err.Clear
                c.Interior.ColorIndex = 45
                ws.Cells(colNos(CStr(lngNo)), "B").Interior.ColorIndex = 45
            End If
            On Error GoTo 0
            If lngNo < lngFirst Then lngFirst = lngNo
            If lngNo > lngLast Then lngLast = lngNo
        End If
    Next c

    lngOut = 1
    For n = lngFirst To lngLast
        vRow = 0
        On Error Resume Next
        vRow = colNos(CStr(n))
        On Error GoTo 0
        If vRow = 0 Then
            lngOut = lngOut + 1
            wsM.Cells(lngOut, 1).NumberFormat = "@"
            wsM.Cells(lngOut, 1).Value = Format(n, "000000")
            vWhy = Application.VLookup(n, Worksheets("Spoilt").Range("A2:B30"), 2, False)
            If IsError(vWhy) Then
                wsM.Cells(lngOut, 2).Value = "not accounted for"
                wsM.Cells(lngOut, 2).Font.Color = vbRed
            Else
                wsM.Cells(lngOut, 2).Value = vWhy
            End If
        End If
    Next n
    wsM.Columns("A:B").AutoFit
    MsgBox lngOut - 1 & " missing between " & Format(lngFirst, "000000") & " and " & Format(lngLast, "000000")
End Sub
