'VAN SHEETS
'paste the orders in first, then run VanSheets. Old van sheets get deleted!!
'Routes sheet: postcode district (NR12, IP22 etc) / van no / driver / max kg
Dim OrdWs As Worksheet
Dim LastOrd As Long
Dim Overloaded As Integer

Sub VanSheets()
    Dim Vans As New Collection
    Dim VanList() As String
    Dim Temp As String
    Dim i As Integer, j As Integer

    Application.ScreenUpdating = False
    Set OrdWs = Worksheets("Orders")
    LastOrd = OrdWs.Cells(OrdWs.Rows.Count, 1).End(xlUp).Row
    Overloaded = 0
    Call DeleteOldSheets
    Call FindVans

    'unique list of vans - same key twice gives an error, so every van goes in once
    On Error Resume Next
    For i = 2 To LastOrd
        If OrdWs.Cells(i, 8).Value <> "" Then Vans.Add OrdWs.Cells(i, 8).Value, CStr(OrdWs.Cells(i, 8).Value)
    Next i
    On Error GoTo 0

    'put them in an array and sort it
    ReDim VanList(1 To Vans.Count)
    For i = 1 To Vans.Count
        VanList(i) = Vans(i)
    Next i
    For i = 1 To UBound(VanList) - 1
        For j = i + 1 To UBound(VanList)
            If VanList(i) > VanList(j) Then
                Temp = VanList(i): VanList(i) = VanList(j): VanList(j) = Temp
            End If
        Next j
    Next i

    For i = 1 To UBound(VanList)
        Call MakeSheet(VanList(i))
    Next i
    OrdWs.Activate
    Application.ScreenUpdating = True
    MsgBox UBound(VanList) & " sheets made" & IIf(Overloaded > 0, ", " & Overloaded & " OVERLOADED!", ""), , "Van sheets"
End Sub

Sub DeleteOldSheets()
    Dim s As Integer
    Application.DisplayAlerts = False
    For s = Worksheets.Count To 1 Step -1
        If Left(Worksheets(s).Name, 4) = "Van " Or Worksheets(s).Name = "NO ROUTE" Then Worksheets(s).Delete
    Next s
    Application.DisplayAlerts = True
End Sub

Sub FindVans()
    Dim r As Long, k As Long
    Dim District As String
    Dim Routes As Variant
    Routes = Worksheets("Routes").Range("A2:D" & Worksheets("Routes").Cells(Rows.Count, 1).End(xlUp).Row).Value
    For r = 2 To LastOrd
        OrdWs.Cells(r, 8).ClearContents
        If OrdWs.Cells(r, 1).Value <> "" Then
            OrdWs.Cells(r, 8).Value = "NO ROUTE"
            District = PostDistrict(OrdWs.Cells(r, 4).Value)
            For k = 1 To UBound(Routes, 1)
                If Routes(k, 1) = District Then
                    OrdWs.Cells(r, 8).Value = "Van " & Routes(k, 2)
                    Exit For
                End If
            Next k
        End If
    Next r
End Sub

Function PostDistrict(pc As String) As String
    'everything but the last 3 characters
    pc = UCase(Replace(pc, " ", ""))
    If Len(pc) >= 5 Then PostDistrict = Left(pc, Len(pc) - 3)
End Function

Function NextWorkDay(d As Date) As Date
    NextWorkDay = d + 1
    Do While Weekday(NextWorkDay) = 1 Or Weekday(NextWorkDay) = 7
        NextWorkDay = NextWorkDay + 1
    Loop
End Function

Sub MakeSheet(VanName As String)
    Dim ws As Worksheet
    Dim r As Long, n As Long, c As Range
    Dim Kg As Double, MaxKg As Double

    Set ws = Worksheets.Add(After:=Worksheets(Worksheets.Count))
    ws.Name = VanName
    ws.Range("A1").Value = VanName & " - " & Format(NextWorkDay(Date), "dddd dd/mm/yyyy")
    ws.Range("A1").Font.Size = 16
    For Each c In Worksheets("Routes").Range("B2:B50")
        If "Van " & c.Value = VanName Then
            ws.Range("A2").Value = "Driver: " & c.Offset(0, 1).Value
            MaxKg = c.Offset(0, 2).Value
            Exit For
        End If
    Next c

    ws.Range("A4:I4").Value = Array("Drop", "Order", "Customer", "Town", "Postcode", "Cases", "Kg", "Time", "Signature")
    n = 4
    For r = 2 To LastOrd
        If OrdWs.Cells(r, 8).Value = VanName Then
            n = n + 1
            Kg = Val(OrdWs.Cells(r, 6).Value)
            If Kg = 0 Then Kg = OrdWs.Cells(r, 5).Value * 8      'no weight = 8 kg a case
            ws.Cells(n, 2).Resize(1, 4).Value = OrdWs.Cells(r, 1).Resize(1, 4).Value
            ws.Cells(n, 6).Value = OrdWs.Cells(r, 5).Value
            ws.Cells(n, 7).Value = Kg
            ws.Cells(n, 8).Value = OrdWs.Cells(r, 7).Value
        End If
    Next r
    'timed drops first, then by postcode
    ws.Range("B5:H" & n).Sort Key1:=ws.Range("H5"), Order1:=xlAscending, Key2:=ws.Range("E5"), Order2:=xlAscending, Header:=xlNo
    For r = 5 To n
        ws.Cells(r, 1).Value = r - 4
    Next r

    ws.Cells(n + 1, 3).Value = "Total"
    ws.Cells(n + 1, 6).Formula = "=SUM(F5:F" & n & ")"
    ws.Cells(n + 1, 7).Formula = "=SUM(G5:G" & n & ")"
    ws.Range("A4:I" & n).Borders.LineStyle = xlContinuous
    ws.Range("A4:I4").Interior.ColorIndex = 15
    ws.Range("A4:I4,A" & n + 1 & ":I" & n + 1).Font.Bold = True
    Kg = Application.WorksheetFunction.Sum(ws.Range("G5:G" & n))
    If MaxKg > 0 And Kg > MaxKg Then
        ws.Range("E2").Value = "OVERLOADED by " & Kg - MaxKg & " kg"
        ws.Range("E2").Font.Color = vbRed
        Overloaded = Overloaded + 1
    End If
    ws.PageSetup.Orientation = xlLandscape
End Sub
