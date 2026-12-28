Option Explicit
Private Const SHEET_MITSUMORI As String = "見積"

Sub 見積計算()
    Dim ws As Worksheet
    Dim i As Long
    Dim rank As String
    Dim ritsu As Double, tanka As Double, suryo As Double
    Dim goukei As Long
    
    Set ws = ThisWorkbook.Worksheets(SHEET_MITSUMORI)
    rank = UCase(Trim(ws.Range("C4").Value))
    For i = 8 To ws.Cells(ws.Rows.Count, "A").End(xlUp).Row
        If ws.Cells(i, "D").Value = "" Then GoTo 次へ
        If Not IsNumeric(ws.Cells(i, "D").Value) Then
            ws.Cells(i, "H").Value = "価格照会中"
            GoTo 次へ
        End If
        ritsu = 掛率(rank, ws.Cells(i, "B").Value)
        '特価品と値引は掛率を使わない
        If ws.Cells(i, "C").Value Like "*特価*" Or ws.Cells(i, "D").Value < 0 Then ritsu = 1
        tanka = Round(ws.Cells(i, "D").Value * ritsu, 0)
        If ws.Cells(i, "E").Value = "式" Then suryo = 1 Else suryo = ws.Cells(i, "E").Value
        ws.Cells(i, "F").Value = ritsu
        ws.Cells(i, "G").Value = tanka
        ws.Cells(i, "H").Value = tanka * suryo
        goukei = goukei + tanka * suryo
次へ:
    Next i
    ws.Range("H5").Value = goukei
    ws.Range("H6").Value = goukei - goukei Mod 1000    '千円未満は切り捨て（社長指示）
End Sub

Private Function 掛率(ByVal rank As String, ByVal bunrui As String) As Double
    Dim k As Double
    Select Case rank
        Case "A": k = 0.6
        Case "B": k = 0.65
        Case "C", "D": k = 0.7
        Case Else: k = 0.8
    End Select
    '消耗品は +5%
    If bunrui = "消耗品" Then k = k + 0.05
    If bunrui = "送料" Then k = 1
    掛率 = k
End Function
