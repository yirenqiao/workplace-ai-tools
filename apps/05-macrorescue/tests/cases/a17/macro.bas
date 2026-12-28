Option Explicit
Option Base 1

Const 見出し行 As Integer = 3
Const 開始行 As Integer = 5
Const 開始列 As Integer = 3      'C列=1日
Dim 終了行 As Integer
Dim 日数 As Integer

' ボタンから実行（シフト表を開いた状態で）
Sub シフト集計()
    Application.ScreenUpdating = False
    終了行 = Cells(開始行, 1).End(xlDown).Row
    日付見出し
    記号統一
    個人別
    日別
    Application.ScreenUpdating = True
End Sub

Sub 日付見出し()
    Dim d As Integer, c As Integer
    Dim hi As Date
    日数 = Day(DateSerial(Range("B1").Value, Range("D1").Value + 1, 0))
    Range(Cells(見出し行, 開始列), Cells(終了行, 開始列 + 30)).Interior.ColorIndex = xlNone
    Range(Cells(見出し行, 開始列), Cells(見出し行 + 1, 開始列 + 30)).ClearContents
    For d = 1 To 日数
        c = 開始列 + d - 1
        hi = DateSerial(Range("B1").Value, Range("D1").Value, d)
        Cells(見出し行, c).Value = hi
        Cells(見出し行, c).NumberFormat = "d"
        Cells(見出し行 + 1, c).Value = Mid("日月火水木金土", Weekday(hi), 1)
        '土曜は水色、日祝はピンク
        If Weekday(hi) = vbSunday Or 祝日か(hi) Then
            Range(Cells(見出し行, c), Cells(終了行, c)).Interior.ColorIndex = 38
        ElseIf Weekday(hi) = vbSaturday Then
            Range(Cells(見出し行, c), Cells(終了行, c)).Interior.ColorIndex = 37
        End If
    Next d
End Sub

Function 祝日か(hi As Date) As Boolean
    祝日か = (WorksheetFunction.CountIf(Worksheets("祝日").Range("A2:A30"), CLng(hi)) > 0)
End Function

Sub 記号統一()
    Dim r As Integer, c As Integer
    Dim v As String
    For r = 開始行 To 終了行
        For c = 開始列 To 開始列 + 日数 - 1
            v = Trim(Cells(r, c).Value)
            Select Case v
                Case "早", "早番", "A": Cells(r, c).Value = "早"
                Case "遅", "遅番", "B": Cells(r, c).Value = "遅"
                Case "夜", "夜勤": Cells(r, c).Value = "夜"
                Case "休", "公休", "休み", "×": Cells(r, c).Value = "休"
                Case "明"
                Case ""
                    '社員の夜勤の翌日は明け
                    If Cells(r, 2).Value = "社員" And c > 開始列 Then
                        If Cells(r, c - 1).Value = "夜" Then Cells(r, c).Value = "明"
                    End If
                Case Else
                    Cells(r, c).Font.Color = RGB(255, 0, 0)
            End Select
        Next c
    Next r
End Sub

Sub 個人別()
    Dim r As Integer, c As Integer, k As Integer
    Dim kigou As Variant
    Dim kaisu(4) As Integer
    Dim jikan As Double
    kigou = Array("早", "遅", "夜", "休")
    For r = 開始行 To 終了行
        Erase kaisu
        jikan = 0
        For c = 開始列 To 開始列 + 日数 - 1
            For k = 1 To 4
                If Cells(r, c).Value = kigou(k) Then kaisu(k) = kaisu(k) + 1
            Next k
        Next c
        If Cells(r, 2).Value = "社員" Then
            jikan = (kaisu(1) + kaisu(2)) * 8
        Else
            jikan = (kaisu(1) + kaisu(2)) * 5.5
        End If
        jikan = jikan + kaisu(3) * 14.5
        For k = 1 To 4
            Cells(r, 33 + k).Value = kaisu(k)
        Next k
        Cells(r, 38).Value = jikan
        Cells(r, 39).ClearContents
        If Cells(r, 2).Value = "社員" And kaisu(4) < 8 Then Cells(r, 39).Value = "休日不足"
    Next r
End Sub

Sub 日別()
    Dim c As Integer
    Dim hani As String
    hani = "C$" & 開始行 & ":C$" & 終了行
    Range("C18").Resize(1, 日数).Formula = "=COUNTIF(" & hani & ",""早"")"
    Range("C19").Resize(1, 日数).Formula = "=COUNTIF(" & hani & ",""遅"")"
    Range("C20").Resize(1, 日数).Formula = "=COUNTIF(" & hani & ",""夜"")"
    '早番は3人以上必要
    For c = 開始列 To 開始列 + 日数 - 1
        If Cells(18, c).Value < 3 Then
            Cells(18, c).Font.ColorIndex = 3
            Cells(18, c).Font.Bold = True
        End If
    Next c
End Sub
