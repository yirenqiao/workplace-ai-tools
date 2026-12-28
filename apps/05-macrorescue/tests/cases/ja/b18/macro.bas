Option Explicit

'入金消込
'  請求 A:請求No C:名義カナ D:請求額 E:支払期日 F:入金日 G:入金額 H:状態
'  入金 A:日付 B:名義 C:金額 D:消込先
Private Type 入金情報
    行 As Long
    日付 As Date
    名義 As String
    残高 As Long
    消込先 As String
End Type

Private nyukin() As 入金情報
Private kensu As Long

Sub 入金消込()
    Dim ws As Worksheet
    Dim i As Long, j As Long
    Dim gaku As Long

    nyukinYomikomi
    If kensu = 0 Then Exit Sub

    Set ws = Worksheets("請求")
    For i = 2 To ws.Cells(ws.Rows.Count, 1).End(xlUp).Row
        If ws.Cells(i, 8).Value = "入金済" Then
            '前に消し込んだもの
        ElseIf ws.Cells(i, 4).Value <= 0 Then
            ws.Cells(i, 8).Value = "対象外"
        Else
            ws.Cells(i, 8).Interior.ColorIndex = xlNone
            gaku = ws.Cells(i, 4).Value
            j = sagasu(meigi(ws.Cells(i, 3).Value), gaku)
            If j > 0 Then
                kesikomi ws, i, j, gaku
            Else
                minyukin ws, i
            End If
        End If
    Next i

    '入金側に結果を書く
    For j = 1 To kensu
        With Worksheets("入金").Cells(nyukin(j).行, 4)
            If nyukin(j).消込先 = "" Then
                .Value = "該当なし"
                .Interior.ColorIndex = 6
            ElseIf nyukin(j).残高 > 0 Then
                .Value = nyukin(j).消込先 & "（残 " & Format(nyukin(j).残高, "#,##0") & "）"
            Else
                .Value = nyukin(j).消込先
            End If
        End With
    Next j
End Sub

Private Sub nyukinYomikomi()
    Dim r As Long
    kensu = 0
    With Worksheets("入金")
        For r = 2 To .Cells(.Rows.Count, 1).End(xlUp).Row
            If IsNumeric(.Cells(r, 3).Value) Then
                kensu = kensu + 1
                ReDim Preserve nyukin(1 To kensu)
                nyukin(kensu).行 = r
                nyukin(kensu).日付 = .Cells(r, 1).Value
                nyukin(kensu).名義 = meigi(.Cells(r, 2).Value)
                nyukin(kensu).残高 = .Cells(r, 3).Value
                nyukin(kensu).消込先 = ""
            End If
        Next r
    End With
End Sub

'1:金額一致 2:振込手数料が引かれている 3:まとめて入金 の順に探す
Private Function sagasu(ByVal mei As String, ByVal gaku As Long) As Long
    Dim kai As Integer, j As Long, sa As Long
    For kai = 1 To 3
        For j = 1 To kensu
            If nyukin(j).名義 = mei And nyukin(j).残高 > 0 Then
                sa = gaku - nyukin(j).残高
                If (kai = 1 And sa = 0) Or (kai = 2 And (sa = 220 Or sa = 440 Or sa = 660)) Or (kai = 3 And sa < 0) Then
                    sagasu = j
                    Exit Function
                End If
            End If
        Next j
    Next kai
    sagasu = 0
End Function

Private Sub kesikomi(ws As Worksheet, i As Long, j As Long, gaku As Long)
    Dim tesuryo As Long
    tesuryo = gaku - nyukin(j).残高
    If tesuryo < 0 Then tesuryo = 0
    ws.Cells(i, 6).Value = nyukin(j).日付
    ws.Cells(i, 7).Value = gaku - tesuryo
    ws.Cells(i, 8).Value = IIf(tesuryo = 0, "入金済", "入金済（手数料" & tesuryo & "円）")
    nyukin(j).残高 = nyukin(j).残高 - (gaku - tesuryo)
    If nyukin(j).消込先 <> "" Then nyukin(j).消込先 = nyukin(j).消込先 & "・"
    nyukin(j).消込先 = nyukin(j).消込先 & ws.Cells(i, 1).Value
End Sub

Private Sub minyukin(ws As Worksheet, i As Long)
    Dim nissu As Long
    ws.Range(ws.Cells(i, 6), ws.Cells(i, 7)).ClearContents
    If IsEmpty(ws.Cells(i, 5).Value) Then ws.Cells(i, 8).Value = "期日なし": Exit Sub
    nissu = DateDiff("d", ws.Cells(i, 5).Value, Date)
    With ws.Cells(i, 8)
        If nissu <= 0 Then .Value = "期日前": Exit Sub
        .Value = "延滞 " & nissu & "日"
        Select Case nissu
            Case Is > 60: .Interior.ColorIndex = 38
            Case 31 To 60: .Interior.ColorIndex = 40
            Case Else: .Interior.ColorIndex = 36
        End Select
    End With
End Sub

'銀行の名義（半角カナ）にそろえる
Private Function meigi(ByVal s As String) As String
    Dim w As Variant
    s = StrConv(s, vbNarrow)
    For Each w In Split("ｶ),(ｶ,ﾕ),(ﾕ, ", ",")
        s = Replace(s, w, "")
    Next w
    meigi = s
End Function
