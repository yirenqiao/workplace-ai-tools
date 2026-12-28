Option Explicit

' 在庫引当処理
' 在庫シートを品番・入庫日の順に並べて古いロットから引き当てる（先入先出）
' 2013/08 新規
' 2019/02 サンプル品（Sで始まるロット）は対象外にした

Dim wsZ As Worksheet      '在庫
Dim wsJ As Worksheet      '受注
Dim zEnd As Long
Dim jEnd As Long

Sub 引当実行()
    Dim i As Long
    Call 初期化
    Call 在庫並べ替え
    For i = 2 To jEnd
        If wsJ.Cells(i, 7).Value = "出荷済" Or wsJ.Cells(i, 3).Value = "" Then
            '何もしない
        ElseIf Not IsNumeric(wsJ.Cells(i, 4).Value) Then
            wsJ.Cells(i, 7).Value = "数量確認"
        Else
            Call 一件引当(i)
        End If
    Next i
    '残数は数式にしておく
    wsZ.Range("G2:G" & zEnd).FormulaR1C1 = "=RC[-2]-RC[-1]"
    Call 状態の色付け
    wsJ.Activate
    wsJ.Range("A2").Select
End Sub

Private Sub 初期化()
    Dim i As Long
    Set wsZ = Worksheets("在庫")
    Set wsJ = Worksheets("受注")
    zEnd = wsZ.Cells(wsZ.Rows.Count, "A").End(xlUp).Row
    jEnd = wsJ.Cells(wsJ.Rows.Count, "A").End(xlUp).Row
    wsZ.Range("F2:G" & zEnd).ClearContents
    For i = 2 To jEnd
        If wsJ.Cells(i, 7).Value <> "出荷済" Then
            wsJ.Range(wsJ.Cells(i, 5), wsJ.Cells(i, 8)).ClearContents
            wsJ.Range(wsJ.Cells(i, 1), wsJ.Cells(i, 8)).Interior.ColorIndex = xlNone
        End If
    Next i
End Sub

Private Sub 在庫並べ替え()
    With wsZ.Sort
        .SortFields.Clear
        .SortFields.Add Key:=wsZ.Range("A2:A" & zEnd), SortOn:=xlSortOnValues, _
            Order:=xlAscending, DataOption:=xlSortNormal
        .SortFields.Add Key:=wsZ.Range("D2:D" & zEnd), SortOn:=xlSortOnValues, _
            Order:=xlAscending, DataOption:=xlSortNormal
        .SetRange wsZ.Range("A1:G" & zEnd)
        .Header = xlYes
        .Apply
    End With
End Sub

Private Sub 一件引当(ByVal gyo As Long)
    Dim j As Long
    Dim nokori As Long, hiki As Long, aki As Long
    Dim lot As String

    nokori = wsJ.Cells(gyo, 4).Value
    lot = ""
    For j = 2 To zEnd
        If nokori <= 0 Then Exit For
        If wsZ.Cells(j, 1).Value = wsJ.Cells(gyo, 3).Value Then
            aki = wsZ.Cells(j, 5).Value - wsZ.Cells(j, 6).Value
            If aki > 0 And Left(wsZ.Cells(j, 3).Value, 1) <> "S" Then
                hiki = WorksheetFunction.Min(aki, nokori)
                wsZ.Cells(j, 6).Value = wsZ.Cells(j, 6).Value + hiki
                nokori = nokori - hiki
                If lot <> "" Then lot = lot & ","
                lot = lot & wsZ.Cells(j, 3).Value & ":" & hiki
            End If
        End If
    Next j

    With wsJ
        .Cells(gyo, 5).Value = .Cells(gyo, 4).Value - nokori
        .Cells(gyo, 6).Value = nokori
        .Cells(gyo, 8).Value = lot
        If nokori = 0 Then
            .Cells(gyo, 7).Value = "引当済"
        ElseIf .Cells(gyo, 5).Value > 0 Then
            .Cells(gyo, 7).Value = "一部引当"
        Else
            .Cells(gyo, 7).Value = "欠品"
        End If
    End With
End Sub

Private Sub 状態の色付け()
    Dim c As Range
    For Each c In wsJ.Range("G2:G" & jEnd)
        Select Case c.Value
            Case "一部引当", "数量確認"
                c.Offset(0, -6).Resize(1, 8).Interior.ColorIndex = 36
            Case "欠品"
                c.Offset(0, -6).Resize(1, 8).Interior.ColorIndex = 38
        End Select
    Next c
End Sub
