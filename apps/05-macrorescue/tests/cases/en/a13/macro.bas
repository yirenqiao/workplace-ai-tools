Option Explicit

' Clean the contacts before a mailshot:
'  1. phone numbers all written the same way
'  2. same e-mail address twice - the second one is moved to the Duplicates sheet
' (collection trick is from a forum: Add fails if the key is already there)

Sub CleanContacts()
    Dim ws As Worksheet, wsDup As Worksheet
    Dim seen As New Collection
    Dim lr As Long, i As Long, d As Long
    Dim em As String
    Dim isDup As Boolean

    Set ws = ThisWorkbook.Sheets("Contacts")
    Set wsDup = ThisWorkbook.Sheets("Duplicates")
    lr = ws.Cells(ws.Rows.Count, "A").End(xlUp).Row

    For i = 2 To lr
        ws.Cells(i, 5).NumberFormat = "@"      ' or Excel eats the first 0
        ws.Cells(i, 5).Value = FixPhone(ws.Cells(i, 5).Value)
        ws.Cells(i, 4).Value = LCase(Trim(ws.Cells(i, 4).Value))
    Next i

    d = wsDup.Cells(wsDup.Rows.Count, "A").End(xlUp).Row + 1
    i = 2
    Do While i <= lr
        em = ws.Cells(i, 4).Value
        isDup = False
        If em <> "" Then
            On Error Resume Next
            seen.Add i, em
            isDup = (Err.Number <> 0)
            On Error GoTo 0
        End If
        If isDup Then
            ws.Rows(i).Copy wsDup.Rows(d)
            wsDup.Cells(d, 7).Value = Date
            d = d + 1
            ws.Rows(i).Delete
            lr = lr - 1
        Else
            i = i + 1
        End If
    Loop

    ws.Range("H1").Value = seen.Count & " addresses"
    ws.Range("H1").Font.Italic = True
End Sub

Function FixPhone(ByVal p As String) As String
    Dim x As String, ch As String
    Dim k As Integer

    For k = 1 To Len(p)
        ch = Mid(p, k, 1)
        If ch Like "[0-9+]" Then x = x & ch
    Next k
    If Left(x, 3) = "+44" Then x = "0" & Mid(x, 4)
    If Left(x, 2) = "00" Then x = Mid(x, 2)             ' was +44 (0)
    If Len(x) = 10 And Left(x, 1) <> "0" Then x = "0" & x

    If Len(x) <> 11 Then
        FixPhone = p                                    ' leave it, somebody has to look
    ElseIf x Like "02*" Then
        FixPhone = Left(x, 3) & " " & Mid(x, 4, 4) & " " & Right(x, 4)
    ElseIf x Like "011*" Or x Like "01#1*" Then
        FixPhone = Left(x, 4) & " " & Mid(x, 5, 3) & " " & Right(x, 4)
    Else
        FixPhone = Left(x, 5) & " " & Right(x, 6)
    End If
End Function
