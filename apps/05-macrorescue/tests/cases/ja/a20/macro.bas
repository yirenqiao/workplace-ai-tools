Option Explicit

' 各支店のブックを開いて「全店売上」に集める
' 2018/04/02 松山支店を追加
' 2021/10/01 サーバー変更 \\sv01\eigyo → \\sv02\share\eigyo

Const FOLDER As String = "\\sv02\share\eigyo\uriage\"

Dim wsSet As Worksheet
Dim wsAll As Worksheet

Sub 支店売上取込()
    Dim i As Long
    Dim kensu As Long
    Dim ngList As String

    Set wsSet = ThisWorkbook.Worksheets("取込設定")
    Set wsAll = ThisWorkbook.Worksheets("全店売上")

    Application.ScreenUpdating = False
    Application.EnableEvents = False

    '前回の分を消す
    wsAll.Range("A2:F" & wsAll.Rows.Count).ClearContents

    For i = 2 To wsSet.Cells(wsSet.Rows.Count, 1).End(xlUp).Row
        If wsSet.Cells(i, 2).Value <> "" Then
            If wsSet.Cells(i, 1).Value = "対象月" Then Exit For
            kensu = 一支店取込(wsSet.Cells(i, 1).Value, FOLDER & wsSet.Cells(i, 2).Value)
            If kensu < 0 Then
                ngList = ngList & wsSet.Cells(i, 1).Value & " "
                wsSet.Cells(i, 3).Value = "×"
            Else
                wsSet.Cells(i, 3).Value = kensu
                wsSet.Cells(i, 4).Value = Now
                wsSet.Cells(i, 4).NumberFormat = "yyyy/mm/dd hh:mm"
            End If
        End If
    Next i

    If ngList <> "" Then
        wsSet.Range("A10").Value = "取込できなかった支店：" & ngList
        wsSet.Range("A10").Font.ColorIndex = 3
    Else
        wsSet.Range("A10").ClearContents
    End If

    Application.EnableEvents = True
    Application.ScreenUpdating = True
    wsAll.Activate
    wsAll.Range("A1").Select
End Sub

'戻り値：取り込んだ件数（ファイルがないときは -1）
Function 一支店取込(ByVal siten As String, ByVal path As String) As Long
    Dim wb As Workbook
    Dim ws As Worksheet
    Dim r As Long, saki As Long, n As Long
    Dim tsuki As Date

    If Dir(path) = "" Then
        一支店取込 = -1
        Exit Function
    End If

    tsuki = wsSet.Range("B8").Value
    On Error GoTo NG
    Set wb = Workbooks.Open(Filename:=path, ReadOnly:=True, UpdateLinks:=0)
    Set ws = wb.Worksheets(1)
    saki = wsAll.Cells(wsAll.Rows.Count, 1).End(xlUp).Row + 1

    For r = 2 To ws.Cells(ws.Rows.Count, 1).End(xlUp).Row
        If IsDate(ws.Cells(r, 1).Value) Then
            If Year(ws.Cells(r, 1).Value) = Year(tsuki) And Month(ws.Cells(r, 1).Value) = Month(tsuki) Then
                wsAll.Cells(saki, 1).Value = siten
                wsAll.Range(wsAll.Cells(saki, 2), wsAll.Cells(saki, 6)).Value = ws.Range(ws.Cells(r, 1), ws.Cells(r, 5)).Value
                saki = saki + 1
                n = n + 1
            End If
        End If
    Next r
    wb.Close SaveChanges:=False
    一支店取込 = n
    Exit Function

NG:
    If Not wb Is Nothing Then wb.Close SaveChanges:=False
    一支店取込 = -1
End Function
