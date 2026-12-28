Option Explicit
'=====================================================
' 月次売上集計　作成 2014/06 営業管理課
' 売上明細 → 月次集計（得意先ごと、20日締め）
' 2016/02 数量値引を追加
' 2019/10 消費税10%に対応
'=====================================================
Const 締日 As Integer = 20
Const 開始行 As Long = 5
Dim 対象年 As Integer
Dim 対象月 As Integer

Sub 月次集計()
    Dim ws As Worksheet, out As Worksheet
    Dim dic As Object
    Dim i As Long, r As Long, 最終行 As Long
    Dim コード As String
    Dim 金額 As Currency, 税 As Currency
    Dim 合計 As Currency

    Application.ScreenUpdating = False
    Set ws = Worksheets("売上明細")
    Set out = Worksheets("月次集計")
    対象年 = Year(out.Range("B2").Value)
    対象月 = Month(out.Range("B2").Value)

    out.Range("A5:G200").ClearContents
    out.Range("A5:G200").Interior.ColorIndex = xlNone
    Set dic = CreateObject("Scripting.Dictionary")

    最終行 = ws.Cells(ws.Rows.Count, 1).End(xlUp).Row
    For i = 2 To 最終行
        If 締め対象(ws.Cells(i, 1).Value) Then
            コード = ws.Cells(i, 3).Value
            If Not dic.Exists(コード) Then
                r = 開始行 + dic.Count
                dic.Add コード, r
                out.Cells(r, 1).Value = コード
                out.Cells(r, 2).Value = ws.Cells(i, 4).Value
            End If
            r = dic(コード)
            金額 = ws.Cells(i, 7).Value * ws.Cells(i, 8).Value
            If ws.Cells(i, 6).Value = "返品" Then 金額 = -金額
            out.Cells(r, 3).Value = out.Cells(r, 3).Value + 金額
            out.Cells(r, 4).Value = out.Cells(r, 4).Value + 値引(コード, ws.Cells(i, 6).Value, ws.Cells(i, 7).Value, 金額)
        End If
    Next i

    For r = 開始行 To 開始行 + dic.Count - 1
        金額 = out.Cells(r, 3).Value - out.Cells(r, 4).Value
        税 = Round(金額 * 税率(out.Range("B2").Value), 0)
        out.Cells(r, 5).Value = 税
        out.Cells(r, 6).Value = 金額 + 税
        If 金額 + 税 >= 300000 Then
            out.Cells(r, 7).Value = "部長確認"
            out.Cells(r, 7).Interior.Color = RGB(255, 230, 153)
        End If
        合計 = 合計 + 金額 + 税
    Next r

    out.Range("A5:G" & 開始行 + dic.Count - 1).Sort Key1:=out.Range("A5"), Order1:=xlAscending, Header:=xlNo
    r = 開始行 + dic.Count
    out.Cells(r, 2).Value = "合計"
    out.Cells(r, 6).Value = 合計
    out.Range("C5:F" & r).NumberFormat = "#,##0"
    Application.ScreenUpdating = True
    MsgBox 対象月 & "月分を集計しました。" & dic.Count & "社"
End Sub

' 20日締め：21日からは翌月分
Private Function 締め対象(日付 As Variant) As Boolean
    Dim 初日 As Date, 末日 As Date
    初日 = DateSerial(対象年, 対象月 - 1, 締日 + 1)
    末日 = DateSerial(対象年, 対象月, 締日)
    締め対象 = (日付 >= 初日 And 日付 <= 末日)
End Function

Private Function 値引(コード As String, 商品 As Variant, 数量 As Variant, 金額 As Currency) As Currency
    If 商品 = "送料" Then Exit Function
    If コード = "T015" Then
        値引 = Int(金額 * 0.12)
    ElseIf 数量 >= 100 Then
        値引 = Int(金額 * 0.05)
    End If
End Function

Private Function 税率(基準日 As Date) As Double
    If 基準日 < DateSerial(2019, 10, 1) Then
        税率 = 0.08
    Else
        税率 = 0.1
    End If
End Function
