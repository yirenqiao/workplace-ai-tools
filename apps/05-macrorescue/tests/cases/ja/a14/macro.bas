Option Explicit

Sub 経費仕分け()
    Dim wsK As Worksheet, wsM As Worksheet
    Dim i As Long, j As Long
    Dim tekiyo As String, kamoku As String, biko As String
    Dim code As Long, kingaku As Long, hitori As Double
    Dim tbl As Variant
    
    Set wsK = Worksheets("経費明細")
    Set wsM = Worksheets("科目マスタ")
    tbl = wsM.Range("A2:C" & wsM.Range("A" & Rows.Count).End(xlUp).Row).Value
    
    For i = 2 To wsK.Range("A" & Rows.Count).End(xlUp).Row
        tekiyo = StrConv(wsK.Cells(i, 3).Value, vbWide)     '半角カナ対策
        kingaku = wsK.Cells(i, 4).Value
        kamoku = "": code = 0: biko = ""
        For j = 1 To UBound(tbl, 1)
            If InStr(tekiyo, StrConv(tbl(j, 1), vbWide)) > 0 Then
                kamoku = tbl(j, 2)
                code = tbl(j, 3)
                Exit For
            End If
        Next j
        
        If kamoku = "交際費" Then
            '1人1万円以下は会議費（2024/4 5000円から変更）
            If wsK.Cells(i, 5).Value > 0 Then
                hitori = kingaku / wsK.Cells(i, 5).Value
                If hitori <= 10000 Then
                    kamoku = "会議費": code = 519
                    biko = "1人" & Format(hitori, "#,##0") & "円"
                End If
            Else
                biko = "人数を確認"
            End If
        ElseIf kamoku = "消耗品費" And kingaku >= 100000 Then
            kamoku = "工具器具備品": code = 150
        End If
        
        With wsK
            .Cells(i, 6).Interior.ColorIndex = xlNone
            If kamoku = "" Then
                .Cells(i, 6).Value = "未分類"
                .Cells(i, 7).ClearContents
                .Cells(i, 6).Interior.Color = vbYellow
            Else
                .Cells(i, 6).Value = kamoku
                .Cells(i, 7).Value = code
            End If
            .Cells(i, 8).Value = biko
        End With
    Next i
End Sub
