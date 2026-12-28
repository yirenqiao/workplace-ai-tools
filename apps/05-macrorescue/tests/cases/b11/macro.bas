Option Explicit

'シフト表の自動作成（21日～翌月20日）
Private Const PATTERN As String = "早早遅遅休"
Private Const R0 As Integer = 4     '最初の人の行
Private kaishi As Date, owari As Date

Sub シフト表作成()
    Dim wsSet As Worksheet, ws As Worksheet
    Dim i As Integer, n As Integer, shName As String

    Set wsSet = Sheets("設定")
    kaishi = DateSerial(wsSet.Range("B1").Value, wsSet.Range("B2").Value - 1, 21)
    owari = DateAdd("m", 1, kaishi) - 1
    n = owari - kaishi + 1
    shName = Format(owari, "yyyy年m月度")

    '同じ名前のシートがあれば作り直す
    For Each ws In Worksheets
        If ws.Name = shName Then
            Application.DisplayAlerts = False
            ws.Delete
            Application.DisplayAlerts = True
            Exit For
        End If
    Next ws

    Sheets("ひな形").Copy Before:=Sheets(1)
    Set ws = ActiveSheet
    ws.Name = shName
    ws.Range("A1").Value = shName & " シフト表"
    見出し ws, n
    i = 0
    Do While wsSet.Cells(5 + i, 1).Value <> ""
        一人分 ws, R0 + i, n, wsSet.Cells(5 + i, 1).Value, wsSet.Cells(5 + i, 2).Value, wsSet.Cells(5 + i, 3).Value
        i = i + 1
    Loop
    希望休反映 ws, n, i
    人数確認 ws, n, i
    With ws.Range(ws.Cells(2, 1), ws.Cells(R0 + i + 1, n + 3))
        .Borders.LineStyle = xlContinuous
        .Columns("C:" & Split(ws.Cells(1, n + 3).Address, "$")(1)).ColumnWidth = 4
    End With
End Sub

Private Sub 見出し(ws As Worksheet, ByVal n As Integer)
    Dim d As Integer
    For d = 1 To n
        With ws.Cells(2, d + 2)
            .Value = kaishi + d - 1
            .NumberFormat = IIf(d = 1 Or Day(kaishi + d - 1) = 1, "m/d", "d")
            .Offset(1, 0).Value = Format(kaishi + d - 1, "aaa")
            If Weekday(kaishi + d - 1) = vbSunday Then .Offset(1, 0).Font.Color = vbRed
            If Weekday(kaishi + d - 1) = vbSaturday Then .Offset(1, 0).Font.Color = vbBlue
        End With
    Next d
    ws.Cells(2, n + 3).Value = "出勤"
End Sub

Private Sub 一人分(ws As Worksheet, ByVal r As Integer, ByVal n As Integer, ByVal nm As String, ByVal kubun As String, ByVal zurashi As Integer)
    Dim d As Integer, k As String, w As Integer
    ws.Cells(r, 1).Value = nm
    ws.Cells(r, 2).Value = kubun
    For d = 1 To n
        w = Weekday(kaishi + d - 1)
        If w = vbWednesday Then     '定休日
            ws.Cells(r, d + 2).Value = "－"
            ws.Cells(r, d + 2).Interior.ColorIndex = 15
        Else
            k = Mid(PATTERN, (d + zurashi) Mod Len(PATTERN) + 1, 1)
            If kubun = "パート" And k = "遅" Then k = "短"
            '江頭さんは土日休み
            If nm = "江頭 恭平" And (w = 1 Or w = 7) Then k = "休"
            ws.Cells(r, d + 2).Value = k
        End If
    Next d
End Sub

Private Sub 希望休反映(ws As Worksheet, ByVal n As Integer, ByVal ninzu As Integer)
    Dim wsK As Worksheet, i As Long, gyo As Long, retu As Long
    Set wsK = Sheets("希望休")
    For i = 2 To wsK.Cells(wsK.Rows.Count, 1).End(xlUp).Row
        gyo = 0
        On Error Resume Next
        gyo = WorksheetFunction.Match(wsK.Cells(i, 1).Value, ws.Range("A1:A" & R0 + ninzu - 1), 0)
        On Error GoTo 0
        retu = wsK.Cells(i, 2).Value - kaishi + 3
        If gyo = 0 Then
            wsK.Cells(i, 4).Value = "名前なし"
        ElseIf retu < 3 Or retu > n + 2 Then
            wsK.Cells(i, 4).Value = "期間外"
        ElseIf ws.Cells(gyo, retu).Value = "－" Then
            wsK.Cells(i, 4).Value = "定休日"
        Else
            ws.Cells(gyo, retu).Value = "希"
            ws.Cells(gyo, retu).Interior.Color = RGB(255, 204, 153)
            wsK.Cells(i, 4).Value = "済"
        End If
    Next i
End Sub

Private Sub 人数確認(ws As Worksheet, ByVal n As Integer, ByVal ninzu As Integer)
    Dim c As Integer, r As Integer, saigo As Integer, hani As Range
    saigo = R0 + ninzu - 1
    ws.Cells(saigo + 1, 1).Value = "早番"
    ws.Cells(saigo + 2, 1).Value = "遅番"
    For c = 3 To n + 2
        If ws.Cells(R0, c).Value <> "－" Then
            Set hani = ws.Range(ws.Cells(R0, c), ws.Cells(saigo, c))
            If WorksheetFunction.CountIf(hani, "遅") = 0 Then
                '社員の早番を1人だけ遅番に回す
                For r = R0 To saigo
                    If ws.Cells(r, c).Value = "早" And ws.Cells(r, 2).Value = "社員" Then
                        ws.Cells(r, c).Value = "遅"
                        ws.Cells(r, c).Font.Bold = True
                        Exit For
                    End If
                Next r
            End If
            ws.Cells(saigo + 1, c).Value = WorksheetFunction.CountIf(hani, "早")
            ws.Cells(saigo + 2, c).Value = WorksheetFunction.CountIf(hani, "遅")
            If ws.Cells(saigo + 1, c).Value = 0 Then ws.Cells(saigo + 1, c).Interior.Color = vbRed
            If ws.Cells(saigo + 2, c).Value = 0 Then ws.Cells(saigo + 2, c).Interior.Color = vbRed
        End If
    Next c
    For r = R0 To saigo
        Set hani = ws.Range(ws.Cells(r, 3), ws.Cells(r, n + 2))
        ws.Cells(r, n + 3).Value = WorksheetFunction.CountIf(hani, "早") + WorksheetFunction.CountIf(hani, "遅") + WorksheetFunction.CountIf(hani, "短")
    Next r
End Sub
