Option Explicit

'==============================================
' 得意先別売上集計
' 売上明細 A:日付 B:コード C:得意先名 G:金額
' 2016/05 Dictionaryに変更（前はSUMIFで遅かった）
'==============================================
Sub 得意先別集計()
    Dim dic As Object, dicName As Object
    Dim ws As Worksheet, wsOut As Worksheet
    Dim i As Long, lastRow As Long
    Dim key As Variant
    Dim tsuki As String
    Dim gokei As Double

    tsuki = InputBox("集計する月を入力してください（1～12）", "売上集計")
    If tsuki = "" Then Exit Sub
    If Not IsNumeric(tsuki) Then Exit Sub

    Set dic = CreateObject("Scripting.Dictionary")
    Set dicName = CreateObject("Scripting.Dictionary")
    Set ws = Worksheets("売上明細")
    Set wsOut = Worksheets("集計")
    lastRow = ws.Cells(ws.Rows.Count, 1).End(xlUp).Row

    For i = 2 To lastRow
        If IsDate(ws.Cells(i, 1).Value) Then
            If Month(ws.Cells(i, 1).Value) = CInt(tsuki) Then
                key = ws.Cells(i, 2).Value
                If Not dic.Exists(key) Then
                    dic.Add key, 0
                    dicName.Add key, ws.Cells(i, 3).Value
                End If
                If IsNumeric(ws.Cells(i, 7).Value) Then dic(key) = dic(key) + ws.Cells(i, 7).Value
            End If
        End If
    Next i

    wsOut.Range("A4:C100").ClearContents
    wsOut.Range("B1").Value = tsuki & "月分"
    i = 4
    For Each key In dic.Keys
        wsOut.Cells(i, 1).Value = key
        wsOut.Cells(i, 2).Value = dicName(key)
        wsOut.Cells(i, 3).Value = dic(key)
        gokei = gokei + dic(key)
        i = i + 1
    Next key
    wsOut.Cells(i, 2).Value = "合計"
    wsOut.Cells(i, 3).Value = gokei
    '金額の大きい順
    If i > 5 Then wsOut.Range("A4:C" & i - 1).Sort Key1:=wsOut.Range("C4"), Order1:=xlDescending, Header:=xlNo
    wsOut.Activate
End Sub
