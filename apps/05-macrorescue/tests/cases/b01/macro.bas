Option Explicit

'受注残に在庫を割り当てて、足りない分を発注候補に出す
'2011.6 作成  2015.4 優先客を追加  2022.9 発注単位で切り上げ
Const SH_Z = "在庫表"
Const SH_J = "受注残"
Const SH_H = "発注候補"
Const YUSEN = "青嶺機工株式会社"      '優先客

Dim dicGyo As Object        '品番→在庫表の行
Dim dicFusoku As Object     '品番→不足数

Sub Main()
    Application.ScreenUpdating = False
    Application.Calculation = xlCalculationManual
    Set dicGyo = CreateObject("Scripting.Dictionary")
    Set dicFusoku = CreateObject("Scripting.Dictionary")
    ZaikoJunbi
    JuchuNarabe
    Wariate True        '優先客が先
    Wariate False       'それ以外
    HattyuKakidasi
    Application.Calculation = xlCalculationAutomatic
    Application.ScreenUpdating = True
    Sheets(SH_J).Select
End Sub

Sub ZaikoJunbi()
    Dim i As Long, hin As String
    With Sheets(SH_Z)
        For i = 4 To .Cells(.Rows.Count, 1).End(xlUp).Row
            hin = Trim(.Cells(i, 1).Value)
            If hin <> "" And Not dicGyo.Exists(hin) Then
                dicGyo.Add hin, i
                .Cells(i, 5).Value = .Cells(i, 3).Value + .Cells(i, 4).Value
                .Cells(i, 6).Value = 0
            End If
        Next i
    End With
End Sub

Sub JuchuNarabe()
    With Sheets(SH_J)
        .Range("G2:H" & .Rows.Count).ClearContents
        .Range("A1").CurrentRegion.Sort Key1:=.Range("E1"), Order1:=xlAscending, _
            Key2:=.Range("A1"), Order2:=xlAscending, Header:=xlYes
    End With
End Sub

Sub Wariate(ByVal flg As Boolean)
    Dim i As Long, g As Long
    Dim hin As String
    Dim suryo As Double, nokori As Double
    With Sheets(SH_J)
        For i = 2 To .Cells(.Rows.Count, 1).End(xlUp).Row
            If (.Cells(i, 2).Value = YUSEN) <> flg Then GoTo tugi
            hin = Trim(.Cells(i, 3).Value)
            If hin = "" Then GoTo tugi
            If Not dicGyo.Exists(hin) Then
                .Cells(i, 8).Value = "品番なし"
                GoTo tugi
            End If
            suryo = .Cells(i, 4).Value
            g = dicGyo(hin)
            nokori = Sheets(SH_Z).Cells(g, 5).Value - Sheets(SH_Z).Cells(g, 6).Value
            If nokori >= suryo Then
                .Cells(i, 7).Value = suryo
                .Cells(i, 8).Value = "○"
            ElseIf nokori > 0 Then
                .Cells(i, 7).Value = nokori
                .Cells(i, 8).Value = "△"
                dicFusoku(hin) = dicFusoku(hin) + (suryo - nokori)
            Else
                .Cells(i, 7).Value = 0
                .Cells(i, 8).Value = "×"
                dicFusoku(hin) = dicFusoku(hin) + suryo
            End If
            Sheets(SH_Z).Cells(g, 6).Value = Sheets(SH_Z).Cells(g, 6).Value + .Cells(i, 7).Value
            '納期遅れは赤字
            If .Cells(i, 5).Value <> "" Then If .Cells(i, 5).Value < Date Then .Cells(i, 5).Font.ColorIndex = 3
tugi:
        Next i
    End With
End Sub

Sub HattyuKakidasi()
    Dim k As Variant, r As Long, g As Long
    Dim tani As Double, kazu As Double
    With Sheets(SH_H)
        .Cells.Clear
        .Range("A1:G1").Value = Array("品番", "品名", "不足数", "発注単位", "発注数", "単価", "金額")
        .Range("A1:G1").Interior.ColorIndex = 37
        .Columns("F:G").NumberFormat = "#,##0"
        r = 2
        For Each k In dicFusoku.Keys
            g = dicGyo(k)
            tani = Sheets(SH_Z).Cells(g, 7).Value
            If tani <= 0 Then tani = 1
            '不足＋安全在庫を発注単位に切り上げる
            kazu = dicFusoku(k) + Sheets(SH_Z).Cells(g, 8).Value
            kazu = -Int(-kazu / tani) * tani
            .Cells(r, 1).Value = k
            .Cells(r, 2).Value = Sheets(SH_Z).Cells(g, 2).Value
            .Cells(r, 3).Value = dicFusoku(k)
            .Cells(r, 4).Value = tani
            .Cells(r, 5).Value = kazu
            .Cells(r, 6).Value = Sheets(SH_Z).Cells(g, 9).Value
            .Cells(r, 7).Formula = "=E" & r & "*F" & r
            r = r + 1
        Next k
        .Cells(r, 6).Value = "合計"
        .Cells(r, 7).Formula = "=SUM(G2:G" & r - 1 & ")"
        .Range("A1").CurrentRegion.Borders.LineStyle = xlContinuous
        .Range("I1").Value = "作成日"
        .Range("J1").Value = Date
    End With
End Sub
