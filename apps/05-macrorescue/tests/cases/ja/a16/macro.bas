Option Explicit

'仕入先請求の突き合わせ
'  買掛帳（当社）と請求データ（先方）を伝票番号で照合する

Sub 仕入先突き合わせ()
    Dim 自社 As Variant, 先方 As Variant
    Dim 結果(1 To 200, 1 To 5) As Variant
    Dim 使用済() As Boolean
    Dim i As Long, j As Long, n As Long, 行 As Long
    Dim 一致 As Long, 相違 As Long, 片方 As Long
    Dim キー As String
    Dim wsR As Worksheet, c As Range

    If MsgBox("突き合わせを開始します。よろしいですか？", vbYesNo + vbQuestion, "仕入先突合") = vbNo Then Exit Sub

    自社 = Worksheets("買掛帳").Range("A1").CurrentRegion.Value
    先方 = Worksheets("請求データ").Range("A1").CurrentRegion.Value
    ReDim 使用済(1 To UBound(先方, 1))

    For i = 2 To UBound(自社, 1)
        キー = 番号整理(自社(i, 3))
        If キー <> "" Then
            行 = 0
            For j = 2 To UBound(先方, 1)
                If Not 使用済(j) Then
                    If 番号整理(先方(j, 3)) = キー Then
                        行 = j
                        使用済(j) = True
                        Exit For
                    End If
                End If
            Next j
            n = n + 1
            結果(n, 1) = 自社(i, 2)
            結果(n, 2) = キー
            結果(n, 3) = 金額(自社(i, 4))
            If 行 = 0 Then
                結果(n, 5) = "請求なし"
                片方 = 片方 + 1
                Worksheets("買掛帳").Cells(i, 5).Value = "×"
            Else
                結果(n, 4) = 金額(先方(行, 4))
                If 結果(n, 3) = 結果(n, 4) Then
                    結果(n, 5) = "一致"
                    一致 = 一致 + 1
                    Worksheets("買掛帳").Cells(i, 5).Value = "○"
                    Worksheets("請求データ").Cells(行, 5).Value = "○"
                Else
                    結果(n, 5) = "金額相違"
                    相違 = 相違 + 1
                    Worksheets("買掛帳").Cells(i, 5).Value = "△"
                    Worksheets("請求データ").Cells(行, 5).Value = "△"
                End If
            End If
        End If
    Next i

    '先方にだけあるもの
    For j = 2 To UBound(先方, 1)
        If Not 使用済(j) Then
            n = n + 1
            結果(n, 1) = 先方(j, 2)
            結果(n, 2) = 番号整理(先方(j, 3))
            結果(n, 4) = 金額(先方(j, 4))
            結果(n, 5) = "計上なし"
            片方 = 片方 + 1
            Worksheets("請求データ").Cells(j, 5).Value = "×"
        End If
    Next j

    Set wsR = Sheets.Add(After:=Sheets(Sheets.Count))
    wsR.Name = "突合結果"
    wsR.Range("A1:E1").Value = Array("仕入先", "伝票番号", "当社", "先方", "結果")
    wsR.Range("A1:E1").Font.Bold = True
    wsR.Columns("B").NumberFormat = "@"
    wsR.Columns("C:D").NumberFormat = "#,##0"
    wsR.Range("A2").Resize(n, 5).Value = 結果
    For Each c In wsR.Range("E2").Resize(n, 1)
        If c.Value = "金額相違" Then c.Interior.ColorIndex = 6
        If c.Value = "請求なし" Then c.Interior.ColorIndex = 40
        If c.Value = "計上なし" Then c.Interior.ColorIndex = 37
    Next c
    MsgBox "突き合わせが終わりました。" & vbCrLf & "一致：" & 一致 & "件" & vbCrLf & _
           "金額相違：" & 相違 & "件" & vbCrLf & "片方のみ：" & 片方 & "件"
End Sub

'全角半角・ハイフン・先頭ゼロの違いをなくす
Private Function 番号整理(ByVal v As Variant) As String
    Dim s As String
    s = StrConv(Trim(CStr(v)), vbNarrow)
    s = UCase(Replace(s, "-", ""))
    Do While Left(s, 1) = "0"
        s = Mid(s, 2)
    Loop
    番号整理 = s
End Function

Private Function 金額(ByVal v As Variant) As Double
    If IsNumeric(v) Then 金額 = CDbl(v) Else 金額 = 0
End Function
