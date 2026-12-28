Option Explicit

Private Const 末 As Integer = 99
Private wsM As Worksheet, wsU As Worksheet, wsS As Worksheet
Private 年 As Integer, 月 As Integer
Private 行 As Long

'---------------------------------------------------------
' 請求締め処理
' 得意先マスタの締日・支払条件にしたがって請求一覧を作る
'---------------------------------------------------------
Sub 請求締め処理()
    Dim i As Long
    On Error GoTo エラー処理

    Set wsM = Worksheets("得意先マスタ")
    Set wsU = Worksheets("売上")
    Set wsS = Worksheets("請求一覧")
    年 = Year(wsS.Range("B1").Value)
    月 = Month(wsS.Range("B1").Value)

    wsS.Range("A4:I40").ClearContents
    wsS.Range("A4:I40").Font.Bold = False
    wsS.Range("I4:I40").Interior.ColorIndex = xlNone
    行 = 4
    For i = 2 To wsM.Cells(wsM.Rows.Count, 1).End(xlUp).Row
        一社処理 i
    Next i

    wsS.Cells(行, 2).Value = "合計"
    wsS.Range(wsS.Cells(行, 4), wsS.Cells(行, 7)).Formula = "=SUM(D4:D" & 行 - 1 & ")"
    wsS.Range("A" & 行 & ":I" & 行).Font.Bold = True
    wsS.Range("D1").Value = "更新日"
    wsS.Range("E1").Value = Date
    Exit Sub

エラー処理:
    wsS.Range("I1").Value = "エラー " & Err.Number & "：" & Err.Description
End Sub

Private Sub 一社処理(ByVal m As Long)
    Dim コード As Long
    Dim 開始 As Date, 締切 As Date, 支払 As Date
    Dim 売上 As Double, 税 As Double, 前残 As Double

    コード = wsM.Cells(m, 1).Value
    締切 = 日付作成(年, 月, wsM.Cells(m, 3).Value)
    開始 = 日付作成(年, 月 - 1, wsM.Cells(m, 3).Value) + 1
    前残 = wsM.Cells(m, 7).Value
    売上 = WorksheetFunction.SumIfs(wsU.Range("D:D"), wsU.Range("B:B"), コード, _
           wsU.Range("A:A"), ">=" & CLng(開始), wsU.Range("A:A"), "<=" & CLng(締切))
    If 売上 = 0 And 前残 = 0 Then Exit Sub    '動きなしは出さない

    Select Case wsM.Cells(m, 6).Value
        Case "四捨五入"
            税 = WorksheetFunction.Round(売上 * 0.1, 0)
        Case "切上"
            税 = WorksheetFunction.RoundUp(売上 * 0.1, 0)
        Case Else
            税 = Fix(売上 * 0.1)
    End Select

    支払 = 日付作成(年, 月 + wsM.Cells(m, 4).Value, wsM.Cells(m, 5).Value)
    'ひなた木工さんだけは前営業日
    If コード = 1008 Then
        支払 = 営業日(支払, -1)
    Else
        支払 = 営業日(支払, 1)
    End If

    With wsS
        .Cells(行, 1).Value = コード
        .Cells(行, 2).Value = wsM.Cells(m, 2).Value
        .Cells(行, 3).Value = 締切
        .Cells(行, 4).Value = wsM.Cells(m, 7).Value
        .Cells(行, 5).Value = 売上
        .Cells(行, 6).Value = 税
        .Cells(行, 7).Formula = "=D" & 行 & "+E" & 行 & "+F" & 行
        .Cells(行, 8).Value = 支払
        If 前残 >= 100000 Then
            .Cells(行, 9).Value = "前月残あり 要確認"
            .Cells(行, 9).Interior.Color = 65535
        End If
    End With
    行 = 行 + 1
End Sub

'99は月末。31日のない月なども月末にする
Private Function 日付作成(ByVal y As Integer, ByVal m As Integer, ByVal d As Integer) As Date
    Dim 月末 As Date
    月末 = DateSerial(y, m + 1, 0)
    If d = 末 Or d > Day(月末) Then
        日付作成 = 月末
    Else
        日付作成 = DateSerial(y, m, d)
    End If
End Function

Private Function 営業日(ByVal d As Date, ByVal 方向 As Integer) As Date
    Do While Weekday(d, vbMonday) >= 6 Or _
             WorksheetFunction.CountIf(Worksheets("休日").Range("A:A"), CLng(d)) > 0
        d = d + 方向
    Loop
    営業日 = d
End Function
