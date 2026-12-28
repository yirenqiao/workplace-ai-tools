Option Explicit

' Bank upload file from the "Due" sheet
' One line per payment: sort code 6, account 8, amount in pence 11, name 18, reference 18
' Every line that goes into the file is stamped with the date in column H, so it cannot go twice
' Changed 09/2019 PB - Barclays wants the total line at the end

Private Const OUR_SORT As String = "089999"
Private Const OUR_ACC As String = "66374958"
Private Const FIRST As Long = 6

Private intFile As Integer

Private Function DigitsOnly(ByVal strIn As String) As String
    Dim i As Integer
    For i = 1 To Len(strIn)
        If Mid(strIn, i, 1) Like "#" Then DigitsOnly = DigitsOnly & Mid(strIn, i, 1)
    Next i
End Function

Private Function PadText(ByVal strIn As String, ByVal n As Integer) As String
    ' the bank only takes capitals, figures, full stop, hyphen, slash and spaces
    Dim i As Integer
    Dim ch As String
    strIn = UCase(Trim(strIn))
    strIn = Replace(strIn, "&", "AND")
    For i = 1 To Len(strIn)
        ch = Mid(strIn, i, 1)
        If Not (ch Like "[A-Z0-9./ -]") Then ch = " "
        PadText = PadText & ch
    Next i
    PadText = Left(PadText & Space(n), n)
End Function

Private Function LineProblem(ws As Worksheet, ByVal r As Long) As String
    If Len(DigitsOnly(ws.Cells(r, 3).Value)) <> 6 Then
        LineProblem = "Sort code?"
    ElseIf Len(DigitsOnly(ws.Cells(r, 4).Value)) < 7 Or Len(DigitsOnly(ws.Cells(r, 4).Value)) > 8 Then
        LineProblem = "Account no?"
    ElseIf Not IsNumeric(ws.Cells(r, 5).Value) Then
        LineProblem = "Amount?"
    ElseIf ws.Cells(r, 5).Value <= 0 Then
        LineProblem = "Nothing to pay"
    End If
End Function

Sub MakeBankFile()
    Dim ws As Worksheet
    Dim strPath As String, strBad As String, strLine As String
    Dim r As Long, lngLast As Long, lngCount As Long
    Dim curTotal As Currency

    Set ws = ThisWorkbook.Worksheets("Due")
    lngLast = ws.Cells(ws.Rows.Count, "B").End(xlUp).Row
    strPath = ThisWorkbook.Path & Application.PathSeparator & "PAY" & Format(Date, "yymmdd") & ".txt"
    If Dir(strPath) <> "" Then
        If MsgBox("There is a file for today already. Overwrite it?", vbYesNo + vbExclamation) = vbNo Then Exit Sub
    End If

    On Error GoTo Failed
    intFile = FreeFile
    Open strPath For Output As #intFile
    For r = FIRST To lngLast
        ws.Cells(r, 9).ClearContents
        If UCase(Trim(ws.Cells(r, 7).Value)) = "Y" And ws.Cells(r, 8).Value = "" Then
            strBad = LineProblem(ws, r)
            If strBad = "" Then
                strLine = DigitsOnly(ws.Cells(r, 3).Value)
                strLine = strLine & Right("00000000" & DigitsOnly(ws.Cells(r, 4).Value), 8)
                strLine = strLine & Format(ws.Cells(r, 5).Value * 100, "00000000000")
                strLine = strLine & PadText(ws.Cells(r, 2).Value, 18) & PadText(ws.Cells(r, 6).Value, 18)
                Print #intFile, strLine
                curTotal = curTotal + ws.Cells(r, 5).Value
                lngCount = lngCount + 1
                ws.Cells(r, 8).Value = Date
            Else
                ws.Cells(r, 9).Value = strBad
                ws.Cells(r, 9).Font.Color = vbRed
            End If
        End If
    Next r
    Print #intFile, OUR_SORT & OUR_ACC & Format(curTotal * 100, "00000000000") & "TOTAL " & Format(lngCount, "0000")
    Close #intFile

    ws.Range("E3").Value = curTotal
    ThisWorkbook.Save
    MsgBox lngCount & " payments, " & Format(curTotal, "Currency") & vbCrLf & strPath, vbInformation, "Bank file"
    Exit Sub

Failed:
    Close #intFile
    MsgBox "The file was NOT finished (row " & r & "): " & Err.Description, vbCritical, "Bank file"
End Sub
