Option Explicit

'Statements of account: fills the Statement sheet for one customer after the other,
'saves it as a PDF and prints it if they have no e-mail
'Jo - Feb 2020

Sub MonthEndStatements()
    Dim wsC As Worksheet, wsT As Worksheet, wsS As Worksheet
    Dim c As Long, t As Long, r As Long, n As Integer
    Dim bal As Double
    Dim code As String, folder As String

    Set wsC = Sheets("Customers")
    Set wsT = Sheets("Transactions")
    Set wsS = Sheets("Statement")
    folder = ThisWorkbook.Path & "\Statements " & Format(Date, "mmm yy")
    If Dir(folder, vbDirectory) = "" Then MkDir folder

    For c = 2 To wsC.Cells(wsC.Rows.Count, 1).End(xlUp).Row
        code = wsC.Cells(c, 1).Value
        wsS.Range("A12:E60").ClearContents
        wsS.Range("A5").Value = wsC.Cells(c, 2).Value
        wsS.Range("A6").Value = wsC.Cells(c, 3).Value
        wsS.Range("E5").Value = code
        wsS.Range("E6").Value = Date

        r = 12
        bal = 0
        For t = 2 To wsT.Cells(wsT.Rows.Count, 1).End(xlUp).Row
            If wsT.Cells(t, 2).Value = code Then
                bal = bal + wsT.Cells(t, 5).Value
                wsS.Cells(r, 1).Value = wsT.Cells(t, 1).Value
                wsS.Cells(r, 2).Value = wsT.Cells(t, 3).Value & " " & wsT.Cells(t, 4).Value
                If wsT.Cells(t, 5).Value >= 0 Then
                    wsS.Cells(r, 3).Value = wsT.Cells(t, 5).Value
                Else
                    wsS.Cells(r, 4).Value = -wsT.Cells(t, 5).Value
                End If
                wsS.Cells(r, 5).Value = Round(bal, 2)
                r = r + 1
            End If
        Next t

        If r > 12 And Round(bal, 2) <> 0 Then
            wsS.Range("E9").Value = Round(bal, 2)
            wsS.ExportAsFixedFormat Type:=xlTypePDF, Filename:=folder & "\" & code & ".pdf", OpenAfterPublish:=False
            If wsC.Cells(c, 4).Value = "" Then wsS.PrintOut Copies:=1
            wsC.Cells(c, 5).Value = Date
            n = n + 1
        End If
    Next c
    MsgBox n & " statements are in " & folder
End Sub
