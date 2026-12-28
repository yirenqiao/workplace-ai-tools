Option Explicit

Sub 請求書発行()
    Dim bango As String
    Dim c As Range
    Dim saisho As String
    Dim ws As Worksheet
    Dim gyo As Long

    bango = InputBox("請求番号を入力してください（例 S-1101）", "請求書発行")
    If Len(bango) = 0 Then Exit Sub

    With Worksheets("台帳").Columns("A")
        Set c = .Find(What:=bango, LookIn:=xlValues, LookAt:=xlWhole, SearchOrder:=xlByRows, MatchCase:=False)
        If c Is Nothing Then Exit Sub

        Worksheets("雛形").Copy After:=Worksheets(Worksheets.Count)
        Set ws = ActiveSheet
        ws.Name = bango
        ws.Range("A5").Value = c.Offset(0, 2).Value & ws.Range("A5").Value
        ws.Range("E3").Value = bango
        ws.Range("E4").Value = Date

        gyo = 14
        saisho = c.Address
        Do
            ws.Cells(gyo, 1).Value = c.Offset(0, 3).Value
            ws.Cells(gyo, 2).Value = c.Offset(0, 4).Value
            ws.Cells(gyo, 3).Value = c.Offset(0, 5).Value
            ws.Cells(gyo, 4).Formula = "=B" & gyo & "*C" & gyo
            ws.Cells(gyo, 5).Value = c.Offset(0, 6).Value
            c.Offset(0, 7).Value = "済"
            gyo = gyo + 1
            Set c = .FindNext(c)
        Loop While Not c Is Nothing And c.Address <> saisho
    End With
End Sub
