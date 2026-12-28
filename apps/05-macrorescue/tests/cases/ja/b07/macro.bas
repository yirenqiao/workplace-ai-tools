Option Explicit

Dim cntOK As Integer, cntKouho As Integer, cntNew As Integer
Dim wsM As Worksheet, wsL As Worksheet
Dim lastM As Long

'本社から来た仕入先一覧をマスタと突き合わせる
Sub 仕入先照合()
    Dim r As Long, lastL As Long
    Dim nm As String
    Dim hit As Range

    cntOK = 0: cntKouho = 0: cntNew = 0
    Set wsM = ThisWorkbook.Sheets("仕入先マスタ")
    Set wsL = ThisWorkbook.Sheets("新リスト")
    lastM = wsM.Cells(wsM.Rows.Count, 1).End(xlUp).Row
    lastL = wsL.Cells(wsL.Rows.Count, 1).End(xlUp).Row

    '比較用の名前をマスタのH列に作る（最後に消す）
    For r = 3 To lastM
        wsM.Cells(r, 8).Value = seiki(wsM.Cells(r, 2).Value)
    Next r
    wsL.Range("C3:E" & lastL).Clear

    For r = 3 To lastL
        nm = seiki(wsL.Cells(r, 1).Value)
        If nm <> "" Then
            Set hit = sagasu(nm, xlWhole)
            If Not hit Is Nothing Then
                cntOK = cntOK + 1
                If wsL.Cells(r, 2).Value = wsM.Cells(hit.Row, 3).Value Then
                    wsL.Cells(r, 5).Value = "一致"
                Else
                    wsL.Cells(r, 5).Value = "一致（条件違い）"
                    wsL.Cells(r, 2).Interior.ColorIndex = 36
                End If
            Else
                Set hit = sagasu(nm, xlPart)
                If Not hit Is Nothing Then
                    cntKouho = cntKouho + 1
                    wsL.Cells(r, 5).Value = "候補あり 要確認"
                    wsL.Cells(r, 5).Interior.ColorIndex = 6
                Else
                    Set hit = tsuika(r, nm)
                    wsL.Cells(r, 5).Value = "新規登録"
                    wsL.Cells(r, 5).Interior.ColorIndex = 37
                End If
            End If
            wsL.Cells(r, 3).Value = wsM.Cells(hit.Row, 1).Value
            wsL.Cells(r, 4).Value = wsM.Cells(hit.Row, 2).Value
        End If
    Next r

    '一覧に出てこない仕入先
    For r = 3 To lastM
        If WorksheetFunction.CountIf(wsL.Range("C3:C" & lastL), wsM.Cells(r, 1).Value) = 0 Then
            wsM.Cells(r, 7).Value = "取引なし"
            wsM.Cells(r, 2).Font.Color = RGB(128, 128, 128)
        End If
    Next r
    wsM.Columns(8).ClearContents
    MsgBox "照合が終わりました。" & vbCrLf & "一致 " & cntOK & "件 / 候補 " & cntKouho & "件 / 新規 " & cntNew & "件", vbInformation
End Sub

Private Function sagasu(ByVal nm As String, ByVal hoho As Long) As Range
    Set sagasu = wsM.Range("H3:H" & lastM).Find(What:=nm, After:=wsM.Range("H" & lastM), _
        LookIn:=xlValues, LookAt:=hoho, SearchOrder:=xlByRows, SearchDirection:=xlNext, MatchCase:=False)
End Function

'マスタの最後に1件追加して、そのセルを返す
Private Function tsuika(ByVal r As Long, ByVal nm As String) As Range
    Dim bango As Long
    bango = WorksheetFunction.Max(wsM.Range("A3:A" & lastM)) + 1
    lastM = lastM + 1
    wsM.Cells(lastM, 1).Value = bango
    wsM.Cells(lastM, 2).Value = wsL.Cells(r, 1).Value
    wsM.Cells(lastM, 3).Value = wsL.Cells(r, 2).Value
    wsM.Cells(lastM, 7).Value = Format(Date, "yyyy/mm/dd") & " 追加"
    wsM.Cells(lastM, 8).Value = nm
    cntNew = cntNew + 1
    Set tsuika = wsM.Cells(lastM, 8)
End Function

'会社の種類や空白を取って全角にそろえる
Private Function seiki(ByVal s As String) As String
    Dim w As Variant
    s = StrConv(UCase(s), vbWide)
    For Each w In Array("株式会社", "有限会社", "合同会社", "（株）", "（有）", "㈱", "㈲", "　", "・")
        s = Replace(s, w, "")
    Next w
    seiki = s
End Function
